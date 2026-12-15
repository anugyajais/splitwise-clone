"""The import report: every row, every problem, every action, and who decided it (D10)."""

from collections import Counter

from ..models import ImportRow, NameAlias, display_name

ACTIONS = {
    'ACCEPTED_SUGGESTION': 'Suggested fix approved',
    'EDITED': 'Edited and approved',
    'CHOSE_OPTION': 'Option chosen',
    'REJECTED': 'Rejected',
}


def _action(row):
    resolution = row.resolution or {}
    action = resolution.get('_action')
    if row.status in (ImportRow.Status.CLEAN,) or (row.status == ImportRow.Status.COMMITTED and not action):
        autos = [a for a in row.anomalies if a['handling'] == 'AUTO']
        return 'Imported as written' + (' with automatic fixes' if autos else '')
    if row.status == ImportRow.Status.NEEDS_REVIEW:
        return 'Waiting for review'
    text = ACTIONS.get(action, row.get_status_display())
    if resolution.get('_choice'):
        text += f": {resolution['_choice']}"
    if resolution.get('kind') == 'SKIP':
        reason = resolution.get('skip_reason')
        text += f" (skipped{': ' + reason if reason and reason != 'Rejected' else ''})"
    return text


def build_report(batch):
    rows = list(
        batch.rows.select_related('resolved_by__profile')
        .prefetch_related('expenses', 'settlements')
        .order_by('line_number')
    )
    entries, codes = [], Counter()
    for row in rows:
        for anomaly in row.anomalies:
            codes[anomaly['code']] += 1
        entries.append({
            'line': row.line_number,
            'status': row.status,
            'raw': row.raw,
            'anomalies': [
                {key: a.get(key) for key in ('code', 'message', 'handling', 'suggestion', 'resolved')}
                for a in row.anomalies
            ],
            'action': _action(row),
            'decided_by': display_name(row.resolved_by) if row.resolved_by else None,
            'decided_at': row.resolved_at.isoformat() if row.resolved_at else None,
            'final': row.resolution if row.resolution else row.parsed.get('proposal'),
            'expense_ids': [e.pk for e in row.expenses.all()],
            'settlement_ids': [s.pk for s in row.settlements.all()],
        })

    statuses = Counter(row.status for row in rows)
    aliases = NameAlias.objects.filter(group=batch.group).select_related('user__profile', 'created_by__profile')
    return {
        'batch': {
            'id': batch.pk,
            'filename': batch.filename,
            'status': batch.status,
            'uploaded_by': display_name(batch.uploaded_by),
            'created_at': batch.created_at.isoformat(),
            'committed_by': display_name(batch.committed_by) if batch.committed_by else None,
            'committed_at': batch.committed_at.isoformat() if batch.committed_at else None,
        },
        'summary': {
            'rows': len(rows),
            'by_status': dict(statuses),
            'by_code': dict(sorted(codes.items())),
            'automatic_fixes': sum(1 for row in rows for a in row.anomalies if a['handling'] == 'AUTO'),
        },
        'date_runs': [
            {key: run.get(key) for key in (
                'id', 'first_line', 'last_line', 'format', 'inferred_format', 'evidence_lines',
                'needs_approval', 'approved_by_name', 'approved_at')}
            for run in batch.meta.get('date_runs', [])
        ],
        'name_matches': [
            {'raw_name': alias.raw_name, 'member': display_name(alias.user),
             'saved_by': display_name(alias.created_by) if alias.created_by else None,
             'saved_at': alias.created_at.isoformat()}
            for alias in aliases
        ],
        'rows': entries,
    }
