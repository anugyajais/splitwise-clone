"""Date parsing and date-run inference (anomalies 13-15 in docs/import-anomalies.md).

A date like 2/3/2026 is 3 Feb when written month-first (MDY) and 2 Mar when
written day-first (DMY). Spreadsheets edited by several people switch between
the two, so no single format can be assumed. Instead:

1. Dates with a part above 12 (2/14, 15/03) can only be read one way. They are
   the evidence.
2. Between two pieces of evidence that agree, every date uses that format.
3. Between two that disagree, the switch point is placed where the dates run in
   order: fewest backward steps, then fewest days stepped backward.
4. The rows that share a format form a run. Each run is approved once (D10).
   An unclear date right at the switch between runs is confirmed on its own.
"""

import datetime
import re
from dataclasses import dataclass

MDY, DMY = 'MDY', 'DMY'
OTHER = {MDY: DMY, DMY: MDY}
DEFAULT_FORMAT = DMY  # the usual Indian order, used only when a file gives no evidence

MONTHS = {
    name: number
    for number, names in enumerate(
        [('jan', 'january'), ('feb', 'february'), ('mar', 'march'), ('apr', 'april'),
         ('may',), ('jun', 'june'), ('jul', 'july'), ('aug', 'august'),
         ('sep', 'sept', 'september'), ('oct', 'october'), ('nov', 'november'), ('dec', 'december')],
        start=1,
    )
    for name in names
}

NUMERIC = re.compile(r'^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})$')
ISO = re.compile(r'^(\d{4})-(\d{1,2})-(\d{1,2})$')
DAY_MONTH = re.compile(r'^(\d{1,2})[\s\-/]([A-Za-z]{3,9})\.?(?:[\s\-/,]+(\d{4}))?$')
MONTH_DAY = re.compile(r'^([A-Za-z]{3,9})\.?[\s\-/](\d{1,2})(?:[\s\-/,]+(\d{4}))?$')


def _date(year, month, day):
    try:
        return datetime.date(year, month, day)
    except (TypeError, ValueError):
        return None


@dataclass
class Reading:
    raw: str
    kind: str                  # NUMERIC, FULL, NO_YEAR, INVALID or EMPTY
    a: int | None = None       # NUMERIC: the first and second numbers
    b: int | None = None
    year: int | None = None
    month: int | None = None   # FULL and NO_YEAR
    day: int | None = None
    hint: str | None = None    # NUMERIC: MDY or DMY if only one reading is valid, SAME if both agree

    def as_date(self, fmt=None, year=None):
        if self.kind == 'NUMERIC':
            month, day = (self.a, self.b) if fmt == MDY else (self.b, self.a)
            return _date(self.year, month, day)
        if self.kind == 'FULL':
            return _date(self.year, self.month, self.day)
        if self.kind == 'NO_YEAR' and year:
            return _date(year, self.month, self.day)
        return None


def read(raw):
    text = (raw or '').strip()
    if not text:
        return Reading(raw=raw or '', kind='EMPTY')

    match = NUMERIC.match(text)
    if match:
        a, b, year = int(match[1]), int(match[2]), int(match[3])
        year += 2000 if year < 100 else 0
        mdy, dmy = _date(year, a, b), _date(year, b, a)
        if mdy and dmy:
            hint = 'SAME' if mdy == dmy else None
        elif mdy:
            hint = MDY
        elif dmy:
            hint = DMY
        else:
            return Reading(raw=raw, kind='INVALID')
        return Reading(raw=raw, kind='NUMERIC', a=a, b=b, year=year, hint=hint)

    match = ISO.match(text)
    if match:
        year, month, day = int(match[1]), int(match[2]), int(match[3])
        kind = 'FULL' if _date(year, month, day) else 'INVALID'
        return Reading(raw=raw, kind=kind, year=year, month=month, day=day)

    for pattern, day_group, month_group in ((DAY_MONTH, 1, 2), (MONTH_DAY, 2, 1)):
        match = pattern.match(text)
        if match and match[month_group].lower() in MONTHS:
            day, month = int(match[day_group]), MONTHS[match[month_group].lower()]
            year = int(match[3]) if match[3] else None
            if year:
                kind = 'FULL' if _date(year, month, day) else 'INVALID'
            else:
                kind = 'NO_YEAR' if _date(2000, month, day) else 'INVALID'  # 2000 allows 29 Feb
            return Reading(raw=raw, kind=kind, year=year, month=month, day=day)

    return Reading(raw=raw, kind='INVALID')


def _disorder(dates):
    """(backward steps, days stepped backward) for a sequence of dates."""
    steps = days = 0
    for earlier, later in zip(dates, dates[1:]):
        if earlier and later and later < earlier:
            steps += 1
            days += (earlier - later).days
    return steps, days


def infer_runs(entries):
    """Group the numeric dates of a file into runs of one format.

    `entries` is [(line_number, Reading)] in file order. Returns a list of run
    dicts: id, first_line, last_line, format, evidence_lines, boundary_lines,
    needs_approval (plus approval fields filled in later by review).
    """
    numeric = [(line, r) for line, r in entries if r.kind == 'NUMERIC']
    if not numeric:
        return []

    formats = [None] * len(numeric)
    definite = [k for k, (_, r) in enumerate(numeric) if r.hint in (MDY, DMY)]
    if not definite:
        formats = [DEFAULT_FORMAT] * len(numeric)
    else:
        first, last = definite[0], definite[-1]
        for k in range(first + 1):
            formats[k] = numeric[first][1].hint
        for k in range(last, len(numeric)):
            formats[k] = numeric[last][1].hint
        for left, right in zip(definite, definite[1:]):
            h1, h2 = numeric[left][1].hint, numeric[right][1].hint
            if h1 == h2:
                for k in range(left, right + 1):
                    formats[k] = h1
                continue
            best = None
            for split in range(left + 1, right + 1):
                trial = [h1 if k < split else h2 for k in range(left, right + 1)]
                dates = [numeric[k][1].as_date(fmt) for k, fmt in zip(range(left, right + 1), trial)]
                score = (*_disorder(dates), split)
                if best is None or score < best[0]:
                    best = (score, split)
            for k in range(left, right + 1):
                formats[k] = h1 if k < best[1] else h2

    runs = []
    for k, (line, reading) in enumerate(numeric):
        if runs and runs[-1]['format'] == formats[k]:
            run = runs[-1]
            run['last_line'] = line
        else:
            run = {
                'id': len(runs), 'first_line': line, 'last_line': line, 'format': formats[k],
                'evidence_lines': [], 'boundary_lines': [], '_members': [],
            }
            runs.append(run)
        run['_members'].append(k)
        if reading.hint in (MDY, DMY):
            run['evidence_lines'].append(line)

    # An unclear date at the switch between two runs is confirmed row by row.
    for left, right in zip(runs, runs[1:]):
        for run, k in ((left, left['_members'][-1]), (right, right['_members'][0])):
            if numeric[k][1].hint is None:
                run['boundary_lines'].append(numeric[k][0])

    needs_approval = len(runs) > 1 or not definite
    for run in runs:
        del run['_members']
        run['needs_approval'] = needs_approval
        run['inferred_format'] = run['format']
        run['approved_by'] = None
        run['approved_at'] = None
    return runs


def run_for(runs, line):
    for run in runs:
        if run['first_line'] <= line <= run['last_line']:
            return run
    return None


def resolve(entries, runs):
    """The date each line gets under the current runs.

    Returns {line: {date, alternative, format, run_id, state}} where state is:
    CLEAR (only one reading), RUN (decided by an approvable run), BOUNDARY
    (confirm on its own), NO_YEAR (year taken from neighbours), INVALID or EMPTY.
    """
    resolved = {}
    for line, reading in entries:
        info = {'date': None, 'alternative': None, 'format': None, 'run_id': None, 'state': reading.kind}
        if reading.kind == 'NUMERIC':
            run = run_for(runs, line)
            fmt = run['format'] if run else DEFAULT_FORMAT
            info.update(format=fmt, run_id=run['id'] if run else None, date=reading.as_date(fmt))
            if reading.hint in (MDY, DMY, 'SAME'):
                info['state'] = 'CLEAR'
                info['date'] = reading.as_date(reading.hint if reading.hint != 'SAME' else fmt)
            else:
                info['alternative'] = reading.as_date(OTHER[fmt])
                if run and line in run['boundary_lines']:
                    info['state'] = 'BOUNDARY'
                elif run and run['needs_approval']:
                    info['state'] = 'RUN'
                else:
                    info['state'] = 'CLEAR'
        elif reading.kind == 'FULL':
            info.update(date=reading.as_date(), state='CLEAR')
        resolved[line] = info

    # A date without a year takes the year of the nearest row before it (or after).
    lines = [line for line, _ in entries]
    readings = dict(entries)
    for index, line in enumerate(lines):
        if readings[line].kind != 'NO_YEAR':
            continue
        neighbours = [resolved[other]['date'] for other in reversed(lines[:index])]
        neighbours += [resolved[other]['date'] for other in lines[index + 1:]]
        year = next((d.year for d in neighbours if d), None)
        resolved[line]['date'] = readings[line].as_date(year=year)

    for info in resolved.values():
        for key in ('date', 'alternative'):
            info[key] = info[key].isoformat() if info[key] else None
    return resolved


def months_mentioned(text):
    """Month numbers named in free text, e.g. 'March rent' -> {3}."""
    words = re.findall(r'[a-z]+', (text or '').lower())
    return {MONTHS[word] for word in words if word in MONTHS and word != 'may'}
