"""Save the records from any data source to the database.

    python -m ledgermind.load demo
    python -m ledgermind.load csv path/to/invoices.csv
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

from ledgermind.database import DATABASE_FILE, connect, create_database
from ledgermind.sources.base import RejectedRecord, SourceError
from ledgermind.sources.csv_source import CsvSource
from ledgermind.sources.demo_source import DemoSource


class LoadError(Exception):
    """The data was read, but it cannot be saved. Nothing is changed."""


class AlreadyLoaded(LoadError):
    """The same data is in the database already, saved as this import."""

    def __init__(self, import_id, imported_at):
        super().__init__(f"This data was already loaded at {imported_at} UTC.")
        self.import_id = import_id


@dataclass
class LoadSummary:
    import_id: int
    invoices: int
    payments: int
    rejected: list[RejectedRecord]


def load_source(source, database_file=DATABASE_FILE):
    """Read a data source and save it. Either everything is saved or nothing is."""
    data = source.read()
    create_database(database_file)
    connection = connect(database_file)
    try:
        # "with connection" saves at the end, or undoes everything after an error.
        with connection:
            return _save(connection, source, data)
    finally:
        connection.close()


def _save(connection, source, data):
    already_loaded = connection.execute(
        "SELECT import_id, imported_at FROM imports WHERE fingerprint = ?", (data.fingerprint,)
    ).fetchone()
    if already_loaded:
        raise AlreadyLoaded(already_loaded["import_id"], already_loaded["imported_at"])

    import_id = connection.execute(
        "INSERT INTO imports (source_type, source_name, fingerprint) VALUES (?, ?, ?)",
        (source.source_type, source.source_name, data.fingerprint),
    ).lastrowid

    for vendor in data.vendors:
        connection.execute(
            "INSERT INTO vendors (name, category) VALUES (?, ?) ON CONFLICT (name) DO NOTHING",
            (vendor.name, vendor.category),
        )
    for order in data.purchase_orders:
        _save_purchase_order(connection, order)

    rejected = list(data.rejected)
    invoice_ids = {}  # source_id -> invoice_id, used to match payments to invoices
    for invoice in data.invoices:
        vendor_id = _find_vendor(connection, invoice.vendor_name)
        if vendor_id is None:
            reason = f"Vendor '{invoice.vendor_name}' is not on the vendor list"
            rejected.append(RejectedRecord("invoice", invoice.source_id, str(invoice), reason, "Data"))
            continue
        invoice_ids[invoice.source_id] = connection.execute(
            """
            INSERT INTO invoices (import_id, source_id, vendor_id, invoice_number, invoice_date,
                                  due_date, subtotal_cents, tax_cents, total_cents, po_number)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                import_id,
                invoice.source_id,
                vendor_id,
                invoice.invoice_number,
                invoice.invoice_date,
                invoice.due_date,
                invoice.subtotal_cents,
                invoice.tax_cents,
                invoice.total_cents,
                invoice.po_number,
            ),
        ).lastrowid

    if not invoice_ids:
        # Stopping here undoes the import, so the same file can be tried again.
        first_reason = f" First problem: {rejected[0].reason}" if rejected else ""
        raise LoadError(f"No usable invoices were found.{first_reason}")

    payments_saved = 0
    for payment in data.payments:
        invoice_id = invoice_ids.get(payment.invoice_source_id)
        if invoice_id is None:
            reason = f"Invoice '{payment.invoice_source_id}' was not loaded"
            rejected.append(RejectedRecord("payment", payment.source_id, str(payment), reason, "Data"))
            continue
        connection.execute(
            """
            INSERT INTO payments (import_id, source_id, invoice_id, payment_date, amount_cents)
            VALUES (?, ?, ?, ?, ?)
            """,
            (import_id, payment.source_id, invoice_id, payment.payment_date, payment.amount_cents),
        )
        payments_saved += 1

    for record in rejected:
        connection.execute(
            """
            INSERT INTO rejected_records (import_id, agent, record_type, source_id, raw_text, reason)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (import_id, record.agent, record.record_type, record.source_id, record.raw_text, record.reason),
        )
    return LoadSummary(import_id, len(invoice_ids), payments_saved, rejected)


def _find_vendor(connection, name):
    row = connection.execute("SELECT vendor_id FROM vendors WHERE name = ?", (name,)).fetchone()
    return row["vendor_id"] if row else None


def _save_purchase_order(connection, order):
    vendor_id = _find_vendor(connection, order.vendor_name)
    if vendor_id is None:
        raise LoadError(f"Purchase order {order.po_number} has an unknown vendor: {order.vendor_name}")
    new_values = (vendor_id, order.amount_cents, order.order_date)

    saved = connection.execute(
        "SELECT vendor_id, amount_cents, order_date FROM purchase_orders WHERE po_number = ?",
        (order.po_number,),
    ).fetchone()
    if saved is None:
        connection.execute(
            "INSERT INTO purchase_orders (po_number, vendor_id, amount_cents, order_date) VALUES (?, ?, ?, ?)",
            (order.po_number, *new_values),
        )
    elif tuple(saved) != new_values:
        # Replacing an approved order without asking would hide a real difference.
        raise LoadError(f"Purchase order {order.po_number} is already saved with different details.")


def main():
    parser = argparse.ArgumentParser(description="Load synthetic invoices into LedgerMind.")
    choices = parser.add_subparsers(dest="source", required=True)
    choices.add_parser("demo", help="load the synthetic demo dataset")
    csv_parser = choices.add_parser("csv", help="load one CSV file of synthetic invoices")
    csv_parser.add_argument("path")
    arguments = parser.parse_args()

    try:
        source = DemoSource() if arguments.source == "demo" else CsvSource.from_file(arguments.path)
        summary = load_source(source)
    except (SourceError, LoadError, OSError) as problem:
        raise SystemExit(f"Nothing new was loaded. {problem}")

    print(f"Loaded: {source.source_name}")
    print(f"  Invoices saved:    {summary.invoices:,}")
    print(f"  Payments saved:    {summary.payments:,}")
    print(f"  Records set aside: {len(summary.rejected):,}")
    for record in summary.rejected[:10]:
        print(f"    {record.source_id}: {record.reason}")
    if len(summary.rejected) > 10:
        print("    The rest are in the rejected_records table.")
    print(f"Database: {DATABASE_FILE}")


if __name__ == "__main__":
    main()
