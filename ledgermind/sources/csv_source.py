"""Read invoices from a CSV file, such as one a person uploads."""

import csv
import hashlib
import io
import re
from datetime import datetime
from pathlib import Path

from ledgermind.sources.base import DataSource, Invoice, RejectedRecord, SourceData, SourceError

INVOICE_COLUMNS = [
    "vendor_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "subtotal",
    "tax",
    "total",
    "po_number",
]


def read_rows(content, required_columns, file_name):
    """Return (line number, row) pairs, with extra spaces removed from each value."""
    try:
        # "utf-8-sig" also handles the hidden marker Excel adds to CSV files.
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SourceError(f"{file_name} is not a UTF-8 CSV file. In Excel, save it as 'CSV UTF-8'.") from None

    reader = csv.DictReader(io.StringIO(text, newline=""))
    missing = [column for column in required_columns if column not in (reader.fieldnames or [])]
    if missing:
        raise SourceError(f"{file_name} is missing these columns: {', '.join(missing)}")

    rows = []
    for row in reader:
        # Values past the last heading are stored under None, so they are skipped here.
        cleaned = {column: (value or "").strip() for column, value in row.items() if column is not None}
        rows.append((reader.line_num, cleaned))
    return rows


def parse_cents(text, column):
    """Turn "125.50" into 12550. Working on the text avoids decimal rounding errors."""
    match = re.fullmatch(r"([0-9]+)(?:\.([0-9]{1,2}))?", text)
    if not match:
        raise ValueError(f"{column} must be a plain amount such as 125.50, but was '{text}'")
    dollars, cents = match.groups()
    return int(dollars) * 100 + int((cents or "").ljust(2, "0"))


def parse_date(text, column):
    """Check a date and return it as YYYY-MM-DD."""
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError(f"{column} must be a date such as 2025-03-31, but was '{text}'") from None


def parse_text(text, column):
    """Check that a required value is not blank."""
    if not text:
        raise ValueError(f"{column} is blank")
    return text


def parse_invoices(content, file_name):
    """Return the usable invoices and the rejected rows from an invoice CSV."""
    invoices = []
    rejected = []
    ids_seen = set()
    for line_number, row in read_rows(content, INVOICE_COLUMNS, file_name):
        # record_id is optional. Without it, the line number identifies the row.
        source_id = row.get("record_id") or f"line-{line_number}"
        try:
            if source_id in ids_seen:
                raise ValueError(f"record_id '{source_id}' is used more than once")
            invoice = Invoice(
                source_id=source_id,
                vendor_name=parse_text(row["vendor_name"], "vendor_name"),
                invoice_number=parse_text(row["invoice_number"], "invoice_number"),
                invoice_date=parse_date(row["invoice_date"], "invoice_date"),
                due_date=parse_date(row["due_date"], "due_date"),
                subtotal_cents=parse_cents(row["subtotal"], "subtotal"),
                tax_cents=parse_cents(row["tax"], "tax"),
                total_cents=parse_cents(row["total"], "total"),
                po_number=row["po_number"] or None,
            )
        except ValueError as problem:
            reason = f"Line {line_number}: {problem}"
            rejected.append(RejectedRecord("invoice", source_id, str(row), reason))
        else:
            ids_seen.add(source_id)
            invoices.append(invoice)
    return invoices, rejected


class CsvSource(DataSource):
    """One invoice CSV. It has no vendor list, purchase orders or payments."""

    source_type = "csv"

    def __init__(self, file_name, content):
        self.source_name = file_name
        self.content = content  # bytes, which is also what an upload screen provides

    @classmethod
    def from_file(cls, path):
        """Create a source from a file on this computer."""
        path = Path(path)
        return cls(path.name, path.read_bytes())

    def read(self):
        invoices, rejected = parse_invoices(self.content, self.source_name)
        fingerprint = hashlib.sha256(self.content).hexdigest()
        return SourceData(fingerprint=fingerprint, invoices=invoices, rejected=rejected)
