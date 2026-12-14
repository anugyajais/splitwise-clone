import csv
import re
from decimal import Decimal, InvalidOperation

from django.db import transaction

from .models import StagedExpense

REQUIRED_COLUMNS = {
    'date', 'description', 'paid_by', 'amount', 'currency',
    'split_type', 'split_with', 'split_details', 'notes',
}


class CSVFormatError(ValueError):
    """The upload is not a CSV in the expected format. The message is shown to the user."""


def cell(row, column):
    """A cell's text. Short rows give None for missing cells, so treat those as empty."""
    return row.get(column) or ''

def clean_amount(raw_amount):
    """Strips commas and spaces, attempts to cast to Decimal."""
    if not raw_amount:
        return None
    cleaned = str(raw_amount).replace(',', '').strip()
    try:
        return Decimal(cleaned).quantize(Decimal('0.01'))
    except InvalidOperation:
        return None


@transaction.atomic
def process_csv_import(file_obj, user):
    """Stage every row of the upload for `user`, replacing only that user's earlier staged rows.

    Runs in one transaction, so a failure part-way leaves the previous staging intact.
    """
    try:
        # utf-8-sig also strips the byte-order mark Excel adds to CSV exports
        decoded_file = file_obj.read().decode('utf-8-sig').splitlines()
    except UnicodeDecodeError:
        raise CSVFormatError("The file is not UTF-8 text. Export it from your spreadsheet as CSV (UTF-8).")

    reader = csv.DictReader(decoded_file)
    missing = REQUIRED_COLUMNS - {name.strip() for name in (reader.fieldnames or [])}
    if missing:
        raise CSVFormatError(f"The CSV is missing these columns: {', '.join(sorted(missing))}.")

    StagedExpense.objects.filter(uploaded_by=user).delete()

    report = {
        "total_rows": 0,
        "staged": 0,
        "anomalies_detected": 0,
        "actions_taken": []
    }

    seen_signatures = set() # For duplicate detection within the file

    for row_num, row in enumerate(reader, start=2): # Start at 2 to account for headers
        report["total_rows"] += 1
        anomalies = []
        action_log = []

        # 1. Extract Raw Data safely
        raw_date = cell(row, 'date').strip()
        desc = cell(row, 'description').strip()
        payer = cell(row, 'paid_by').strip()
        amount_str = cell(row, 'amount').strip()
        currency = cell(row, 'currency').strip()
        split_type = cell(row, 'split_type').strip().upper()
        split_with = cell(row, 'split_with').strip()
        
        # 2. Amount Validation & Cleaning
        amount = clean_amount(amount_str)
        if amount is None:
            anomalies.append("INVALID_AMOUNT_FORMAT")
        elif amount == 0:
            anomalies.append("ZERO_AMOUNT_DISCARDED")
            report["actions_taken"].append(f"Row {row_num}: Discarded '{desc}' because amount is 0.")
            continue # Skip saving entirely
        elif amount < 0:
            anomalies.append("NEGATIVE_AMOUNT_REFUND")
            action_log.append("Flagged as potential refund requiring reverse-split logic.")

        # 3. Missing Payer
        if not payer:
            anomalies.append("MISSING_PAYER")
            action_log.append("Suspended: Requires user to assign a payer.")

        # 4. Currency Fallback
        if not currency:
            currency = 'INR'
            anomalies.append("ASSUMED_CURRENCY")
            action_log.append("Currency missing. Defaulted to INR.")

        # 5. Settlement Detection
        if not split_type and amount and amount > 0 and ';' not in split_with:
            anomalies.append("POSSIBLE_SETTLEMENT")
            action_log.append("Flagged as a settlement (not a standard expense).")

        # 6. Duplicate Detection
        # Signature based on date, lowercase description, and amount
        signature = f"{raw_date}|{desc.lower()}|{amount_str}"
        if signature in seen_signatures:
            anomalies.append("DUPLICATE_DETECTED")
            action_log.append("Exact duplicate found. Flagged for review.")
        seen_signatures.add(signature)

        # 7. Percentage Math Validation
        if split_type == 'PERCENTAGE':
            details = cell(row, 'split_details')
            try:
                # Extract all numbers from the string (e.g., "Aisha 30%; Rohan 30%")
                pcts = re.findall(r'(\d+(?:\.\d+)?)%', details)
                total_pct = sum(Decimal(p) for p in pcts)
                if total_pct != Decimal('100'):
                    anomalies.append("MATH_ERROR_PERCENTAGE")
                    action_log.append(f"Percentages add up to {total_pct}%, not 100%.")
            except Exception:
                anomalies.append("INVALID_SPLIT_DETAILS")

        # Compile anomalies for tracking
        if anomalies:
            report["anomalies_detected"] += 1
            report["actions_taken"].append(f"Row {row_num} ('{desc}'): " + " | ".join(action_log))

        # 8. Save to Quarantine (StagedExpense)
        StagedExpense.objects.create(
            uploaded_by=user,
            raw_date=raw_date,
            raw_description=desc,
            raw_paid_by=payer,
            raw_amount=amount_str,
            raw_currency=currency,
            raw_split_type=split_type,
            raw_split_with=split_with,
            raw_split_details=cell(row, 'split_details'),
            raw_notes=cell(row, 'notes'),
            status='PENDING' if anomalies else 'RESOLVED',
            anomalies={"errors": anomalies}
        )
        report["staged"] += 1

    return report