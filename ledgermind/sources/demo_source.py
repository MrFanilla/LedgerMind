"""Read the synthetic demo dataset made by ledgermind/generate_demo.py."""

import hashlib
from pathlib import Path

from ledgermind.database import PROJECT_FOLDER
from ledgermind.sources.base import DataSource, Payment, PurchaseOrder, SourceData, SourceError, Vendor
from ledgermind.sources.csv_source import parse_cents, parse_date, parse_invoices, read_rows

DEMO_FOLDER = PROJECT_FOLDER / "data" / "demo"


class DemoSource(DataSource):
    """Four CSV files: vendors, purchase orders, invoices and past payments.

    The folder also holds answer_key.csv. This class must never read it, because
    the app has to find the planted errors without being told where they are.
    """

    source_type = "demo"
    source_name = "Demo dataset"

    def __init__(self, folder=DEMO_FOLDER):
        self.folder = Path(folder)

    def read(self):
        vendors_csv = self._read_file("vendors.csv")
        orders_csv = self._read_file("purchase_orders.csv")
        invoices_csv = self._read_file("invoices.csv")
        payments_csv = self._read_file("payments.csv")

        vendors = [
            Vendor(row["name"], row["category"])
            for _, row in read_rows(vendors_csv, ["name", "category"], "vendors.csv")
        ]
        purchase_orders = [
            PurchaseOrder(
                po_number=row["po_number"],
                vendor_name=row["vendor_name"],
                amount_cents=parse_cents(row["amount"], "amount"),
                order_date=parse_date(row["order_date"], "order_date"),
            )
            for _, row in read_rows(
                orders_csv, ["po_number", "vendor_name", "amount", "order_date"], "purchase_orders.csv"
            )
        ]
        payments = [
            Payment(
                source_id=row["payment_id"],
                invoice_source_id=row["record_id"],
                payment_date=parse_date(row["payment_date"], "payment_date"),
                amount_cents=parse_cents(row["amount"], "amount"),
            )
            for _, row in read_rows(
                payments_csv, ["payment_id", "record_id", "payment_date", "amount"], "payments.csv"
            )
        ]
        invoices, rejected = parse_invoices(invoices_csv, "invoices.csv")

        all_content = vendors_csv + orders_csv + invoices_csv + payments_csv
        return SourceData(
            fingerprint=hashlib.sha256(all_content).hexdigest(),
            invoices=invoices,
            vendors=vendors,
            purchase_orders=purchase_orders,
            payments=payments,
            rejected=rejected,
        )

    def _read_file(self, file_name):
        path = self.folder / file_name
        if not path.exists():
            raise SourceError(f"{path} was not found. Run: python -m ledgermind.generate_demo")
        return path.read_bytes()
