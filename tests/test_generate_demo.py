"""Prove that the generator plants the errors it says it plants.

These tests work from the CSV files, the way an outsider would. They check each
error by looking at the invoice itself, not by trusting the answer key.
"""

import csv
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from statistics import median

import pytest

from ledgermind.generate_demo import DEMO_SEED, PLANTED_ERRORS, DemoDataset
from ledgermind.sources.demo_source import DEMO_FOLDER, DemoSource

FILES = ["vendors.csv", "purchase_orders.csv", "invoices.csv", "payments.csv", "answer_key.csv"]


class Demo:
    """The generated files, read back in and ready to check."""

    def __init__(self, seed, folder):
        self.folder = folder
        DemoDataset(seed).build().write(folder)
        self.answers = self.read("answer_key.csv")
        self.all_invoices = self.read("invoices.csv")
        unreadable = self.keyed("unreadable_row")
        self.invoices = [row for row in self.all_invoices if row["record_id"] not in unreadable]
        for row in self.invoices:
            row["day"] = date.fromisoformat(row["invoice_date"])
            for column in ("subtotal", "tax", "total"):
                row[column] = Decimal(row[column])
        self.order_amounts = {
            row["po_number"]: Decimal(row["amount"]) for row in self.read("purchase_orders.csv")
        }

    def read(self, file_name):
        with open(self.folder / file_name, newline="", encoding="utf-8") as file:
            return list(csv.DictReader(file))

    def keyed(self, error_type, kind="planted_error"):
        """The record IDs the answer key lists for one error type."""
        return {a["record_id"] for a in self.answers if a["type"] == error_type and a["kind"] == kind}


# Two seeds show that the checks do not only pass by luck on the demo data.
@pytest.fixture(scope="module", params=[DEMO_SEED, 7])
def demo(request, tmp_path_factory):
    return Demo(request.param, tmp_path_factory.mktemp("demo"))


def test_there_are_at_least_1000_invoices(demo):
    assert len(demo.all_invoices) >= 1000
    assert len({row["record_id"] for row in demo.all_invoices}) == len(demo.all_invoices)


def test_answer_key_has_the_expected_number_of_each_error(demo):
    counts = Counter(a["type"] for a in demo.answers if a["kind"] == "planted_error")
    expected = dict(PLANTED_ERRORS)
    # Half of the copied invoices are on a PO, so they also take it over its amount.
    expected["over_po"] += (PLANTED_ERRORS["repeated_invoice_number"] + PLANTED_ERRORS["possible_duplicate"]) // 2
    assert counts == expected


def test_repeated_invoice_numbers(demo):
    seen = set()
    found = set()
    for row in demo.invoices:
        key = (row["vendor_name"], row["invoice_number"])
        if key in seen:
            found.add(row["record_id"])
        seen.add(key)
    assert found == demo.keyed("repeated_invoice_number")


def test_possible_duplicates_and_regular_bills(demo):
    earlier = defaultdict(list)
    found = set()
    for row in demo.invoices:
        key = (row["vendor_name"], row["total"])
        for other in earlier[key]:
            close_together = (row["day"] - other["day"]).days <= 14
            if close_together and row["invoice_number"] != other["invoice_number"]:
                found.add(row["record_id"])
        earlier[key].append(row)
    look_alikes = demo.keyed("possible_duplicate", "look_alike")
    assert len(look_alikes) > 0
    assert found == demo.keyed("possible_duplicate") | look_alikes


def test_over_po(demo):
    billed = Counter()
    over_two_percent = set()
    slightly_over = set()
    for row in demo.invoices:
        po_number = row["po_number"]
        if po_number not in demo.order_amounts:
            continue
        billed[po_number] += row["total"]
        amount = demo.order_amounts[po_number]
        if billed[po_number] > amount * Decimal("1.02"):
            over_two_percent.add(row["record_id"])
        elif billed[po_number] > amount:
            slightly_over.add(row["record_id"])
    assert over_two_percent == demo.keyed("over_po")
    assert slightly_over == demo.keyed("over_po", "look_alike")


def test_no_valid_po(demo):
    found = {
        row["record_id"]
        for row in demo.invoices
        if row["total"] >= 1000 and row["po_number"] not in demo.order_amounts
    }
    assert found == demo.keyed("no_valid_po")


def test_total_mismatch(demo):
    found = {row["record_id"] for row in demo.invoices if row["subtotal"] + row["tax"] != row["total"]}
    assert found == demo.keyed("total_mismatch")


def test_unusual_amounts(demo):
    earlier = defaultdict(list)
    found = set()
    for row in demo.invoices:
        history = earlier[row["vendor_name"]]
        if len(history) >= 5 and row["total"] > 3 * median(history):
            found.add(row["record_id"])
        history.append(row["total"])
    look_alikes = demo.keyed("unusual_amount", "look_alike")
    assert found == demo.keyed("unusual_amount") | look_alikes

    # What makes the look-alikes innocent: a real PO supports them.
    has_po = {row["record_id"] for row in demo.invoices if row["po_number"] in demo.order_amounts}
    assert look_alikes <= has_po
    assert not demo.keyed("unusual_amount") & has_po


def test_unreadable_rows_are_set_aside_or_have_an_unknown_vendor(demo):
    data = DemoSource(demo.folder).read()
    known_vendors = {vendor.name for vendor in data.vendors}
    found = {record.source_id for record in data.rejected}
    found |= {invoice.source_id for invoice in data.invoices if invoice.vendor_name not in known_vendors}
    assert found == demo.keyed("unreadable_row")


def test_the_same_seed_makes_the_same_files(tmp_path):
    DemoDataset(seed=1).build().write(tmp_path / "first")
    DemoDataset(seed=1).build().write(tmp_path / "again")
    DemoDataset(seed=2).build().write(tmp_path / "other")
    for name in FILES:
        assert (tmp_path / "first" / name).read_bytes() == (tmp_path / "again" / name).read_bytes()
    assert (tmp_path / "first" / "invoices.csv").read_bytes() != (tmp_path / "other" / "invoices.csv").read_bytes()


def test_the_saved_demo_files_match_the_generator(tmp_path):
    DemoDataset().build().write(tmp_path)
    for name in FILES:
        saved = (DEMO_FOLDER / name).read_text(encoding="utf-8")
        assert saved == (tmp_path / name).read_text(encoding="utf-8"), "Run: python -m ledgermind.generate_demo"
