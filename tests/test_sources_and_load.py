"""Check the data-source boundary and saving to the database."""

import pytest

from ledgermind.database import connect
from ledgermind.generate_demo import PLANTED_ERRORS, DemoDataset
from ledgermind.load import LoadError, load_source
from ledgermind.sources.base import DataSource, Invoice, Payment, PurchaseOrder, SourceData, SourceError, Vendor
from ledgermind.sources.csv_source import CsvSource, parse_cents
from ledgermind.sources.demo_source import DemoSource

HEADINGS = "vendor_name,invoice_number,invoice_date,due_date,subtotal,tax,total,po_number\n"
GOOD_ROW = "Demo Paper Co,A-1,2025-03-01,2025-03-31,100.00,8.00,108.00,PO-1\n"


class FakeApiSource(DataSource):
    """Stands in for a future API connection. Only this class would be new."""

    source_type = "fake_api"
    source_name = "Fake API"

    def __init__(self, order_cents=10800, fingerprint="fake-1"):
        self.order_cents = order_cents
        self.fingerprint = fingerprint

    def read(self):
        return SourceData(
            fingerprint=self.fingerprint,
            vendors=[Vendor("Demo Paper Co", "Office supplies")],
            purchase_orders=[PurchaseOrder("PO-1", "Demo Paper Co", self.order_cents, "2025-02-01")],
            invoices=[Invoice("77", "Demo Paper Co", "A-1", "2025-03-01", "2025-03-31", 10000, 800, 10800, "PO-1")],
            payments=[Payment("88", "77", "2025-03-30", 10800)],
        )


@pytest.fixture
def database_file(tmp_path):
    return tmp_path / "test.db"


def query(database_file, sql):
    connection = connect(database_file)
    rows = [dict(row) for row in connection.execute(sql)]
    connection.close()
    return rows


def csv_source(text, name="test.csv"):
    return CsvSource(name, text.encode("utf-8"))


def test_csv_and_api_sources_give_the_same_internal_invoice():
    from_csv = csv_source(HEADINGS + GOOD_ROW).read().invoices[0]
    from_api = FakeApiSource().read().invoices[0]
    from_csv.source_id = from_api.source_id  # each source has its own IDs
    assert from_csv == from_api


def test_a_new_kind_of_source_loads_without_changing_the_loader(database_file):
    load_source(FakeApiSource(), database_file)
    rows = query(
        database_file,
        """
        SELECT vendors.name, invoices.total_cents, payments.amount_cents
        FROM invoices
        JOIN vendors ON vendors.vendor_id = invoices.vendor_id
        JOIN payments ON payments.invoice_id = invoices.invoice_id
        """,
    )
    assert rows == [{"name": "Demo Paper Co", "total_cents": 10800, "amount_cents": 10800}]


def test_demo_dataset_loads_with_the_right_totals(tmp_path, database_file):
    dataset = DemoDataset().build()
    dataset.write(tmp_path / "demo")
    # The app must work without the answer key.
    (tmp_path / "demo" / "answer_key.csv").unlink()

    summary = load_source(DemoSource(tmp_path / "demo"), database_file)

    readable = [i for i in dataset.invoices if i.record_id not in dataset.unreadable]
    saved = query(database_file, "SELECT COUNT(*) AS count, SUM(total_cents) AS total FROM invoices")[0]
    assert saved == {"count": len(readable), "total": sum(i.total for i in readable)}
    assert summary.invoices == len(readable) >= 1000
    assert summary.payments == len(dataset.payments)
    assert len(summary.rejected) == PLANTED_ERRORS["unreadable_row"]
    reasons = query(database_file, "SELECT reason FROM rejected_records")
    assert len(reasons) == PLANTED_ERRORS["unreadable_row"]
    assert all(row["reason"] for row in reasons)


def test_missing_demo_files_explain_what_to_run(tmp_path):
    with pytest.raises(SourceError, match="ledgermind.generate_demo"):
        DemoSource(tmp_path).read()


def test_bad_csv_rows_are_set_aside_and_good_rows_are_kept(database_file):
    load_source(FakeApiSource(), database_file)
    text = HEADINGS + GOOD_ROW + GOOD_ROW.replace("108.00", "lots") + GOOD_ROW.replace("Demo Paper Co", "Mystery Co")

    summary = load_source(csv_source(text), database_file)

    assert summary.invoices == 1
    assert [record.reason for record in summary.rejected] == [
        "Line 3: total must be a plain amount such as 125.50, but was 'lots'",
        "Vendor 'Mystery Co' is not on the vendor list",
    ]


def test_the_same_data_cannot_load_twice(database_file):
    load_source(FakeApiSource(), database_file)
    with pytest.raises(LoadError, match="already loaded"):
        load_source(FakeApiSource(), database_file)
    assert len(query(database_file, "SELECT * FROM invoices")) == 1


def test_a_file_with_no_usable_invoices_can_be_tried_again(database_file):
    source = csv_source(HEADINGS + GOOD_ROW)
    with pytest.raises(LoadError, match="not on the vendor list"):
        load_source(source, database_file)
    load_source(FakeApiSource(), database_file)  # adds the vendor
    assert load_source(source, database_file).invoices == 1


def test_a_failed_load_changes_nothing(database_file):
    load_source(FakeApiSource(), database_file)
    with pytest.raises(LoadError, match="different details"):
        load_source(FakeApiSource(order_cents=999, fingerprint="fake-2"), database_file)
    assert len(query(database_file, "SELECT * FROM imports")) == 1


def test_missing_columns_are_named():
    with pytest.raises(SourceError, match="missing these columns: tax, po_number"):
        csv_source("vendor_name,invoice_number,invoice_date,due_date,subtotal,total\n").read()


def test_excel_csv_and_older_encodings():
    excel_file = CsvSource("excel.csv", (HEADINGS + GOOD_ROW).encode("utf-8-sig"))
    assert len(excel_file.read().invoices) == 1
    with pytest.raises(SourceError, match="CSV UTF-8"):
        CsvSource("old.csv", (HEADINGS + GOOD_ROW.replace("Paper", "Café")).encode("latin-1")).read()


@pytest.mark.parametrize("text, cents", [("125.50", 12550), ("125.5", 12550), ("125", 12500), ("0.07", 7)])
def test_amounts_become_whole_cents(text, cents):
    assert parse_cents(text, "total") == cents


@pytest.mark.parametrize("text", ["", "abc", "-5.00", "1,200.00", "$5", "1.234", "nan", "1e3"])
def test_unclear_amounts_are_refused(text):
    with pytest.raises(ValueError, match="total must be a plain amount"):
        parse_cents(text, "total")
