"""Read an uploaded CSV into raw rows. Nothing is cleaned here: every cell is kept
exactly as written, so the report can always show the original."""

import csv
import hashlib
import io

REQUIRED_COLUMNS = [
    'date', 'description', 'paid_by', 'amount', 'currency',
    'split_type', 'split_with', 'split_details', 'notes',
]


class CSVFormatError(ValueError):
    """The upload is not a CSV in the expected format. The message is shown to the user."""


def read_upload(data):
    """Return (sha256 hex, [(line_number, raw dict)]) for the bytes of an upload.

    line_number is the file line where the record starts (the header is line 1).
    Blank lines are skipped. Short rows simply lack the missing columns; extra
    cells are kept under '_extra'.
    """
    digest = hashlib.sha256(data).hexdigest()
    try:
        # utf-8-sig also strips the byte-order mark Excel adds to CSV exports
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise CSVFormatError("The file is not UTF-8 text. Export it from your spreadsheet as CSV (UTF-8).")

    reader = csv.reader(io.StringIO(text, newline=''))
    try:
        header = next(reader)
    except StopIteration:
        raise CSVFormatError("The file is empty.")
    columns = [name.strip().lower() for name in header]
    missing = [name for name in REQUIRED_COLUMNS if name not in columns]
    if missing:
        raise CSVFormatError(f"The CSV is missing these columns: {', '.join(missing)}.")

    rows = []
    previous_end = reader.line_num
    try:
        for cells in reader:
            start = previous_end + 1
            previous_end = reader.line_num
            if not any(cell.strip() for cell in cells):
                continue
            raw = {column: cell for column, cell in zip(columns, cells)}
            if len(cells) > len(columns):
                raw['_extra'] = cells[len(columns):]
            rows.append((start, raw))
    except csv.Error as exc:
        raise CSVFormatError(f"The CSV couldn't be read near line {reader.line_num}: {exc}.")

    if not rows:
        raise CSVFormatError("The file has a header but no rows.")
    return digest, rows
