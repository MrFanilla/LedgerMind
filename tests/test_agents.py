"""Check each rule and each Skeptic check on small, hand-made examples."""

import pytest

from ledgermind.database import connect
from ledgermind.export_demo import RESULTS_FILE, demo_results_script
from ledgermind.review import review_source
from ledgermind.risk import RULES
from ledgermind.skeptic import CHECKS
from ledgermind.sources.base import DataSource, Invoice, Payment, PurchaseOrder, SourceData, Vendor


class Example(DataSource):
    source_type = "example"
    source_name = "Example"

    def __init__(self, invoices, orders=(), payments=(), name="1"):
        self.data = SourceData(
            fingerprint=name,
            vendors=[Vendor("Demo Co", "Supplies"), Vendor("Other Co", "Supplies")],
            invoices=list(invoices),
            purchase_orders=list(orders),
            payments=list(payments),
        )

    def read(self):
        return self.data


def bill(number, day, dollars, po=None, total=None, vendor="Demo Co"):
    """An invoice with no tax, so the total equals the subtotal unless one is given."""
    cents = round(dollars * 100)
    total_cents = cents if total is None else round(total * 100)
    source_id = f"{vendor}-{number}-{day}-{dollars}"
    return Invoice(source_id, vendor, number, day, "2025-12-31", cents, 0, total_cents, po)


def order(number, dollars, vendor="Demo Co"):
    return PurchaseOrder(number, vendor, dollars * 100, "2025-01-01")


@pytest.fixture
def review(tmp_path):
    """Run the agents and return (type, result, confidence) for every flag, plus the full results."""

    def run(invoices, orders=(), **options):
        results = review_source(Example(invoices, orders, **options), tmp_path / "test.db")
        flags = [
            (e["type"], e["skeptic_result"], e["confidence"]) for e in results["exceptions"] + results["removed"]
        ]
        return flags, results

    return run


def test_every_rule_has_a_skeptic_check():
    assert RULES.keys() == CHECKS.keys()


# Repeated invoice number ---------------------------------------------------


def test_same_number_and_amount_is_kept(review):
    flags, _ = review([bill("INV-1", "2025-01-01", 100), bill("inv 1", "2025-03-01", 100)])
    assert flags == [("Repeated invoice number", "Kept", "High")]


def test_same_number_with_another_amount_is_lowered(review):
    flags, _ = review([bill("INV-1", "2025-01-01", 100), bill("INV-1", "2025-03-01", 250)])
    assert flags == [("Repeated invoice number", "Lowered", "Medium")]


def test_two_vendors_can_use_the_same_number(review):
    flags, _ = review([bill("INV-1", "2025-01-01", 100), bill("INV-1", "2025-01-02", 100, vendor="Other Co")])
    assert flags == []


# Possible duplicate --------------------------------------------------------


@pytest.mark.parametrize("day, expected", [("2025-01-15", 1), ("2025-01-16", 0)])
def test_duplicate_window_is_14_days(review, day, expected):
    flags, _ = review([bill("A", "2025-01-01", 100), bill("B", day, 100)])
    assert flags == [("Possible duplicate", "Kept", "Medium")] * expected


def test_a_regular_bill_is_removed_but_an_extra_one_is_kept(review):
    regular = [bill(f"R{day}", f"2025-01-{day:02d}", 100) for day in (1, 8, 15, 22, 29)]
    extra = bill("X", "2025-01-10", 100)
    _, results = review(regular + [extra])
    assert {e["invoice"] for e in results["removed"]} == {"R8", "R15", "R22", "R29"}
    assert [e["invoice"] for e in results["exceptions"]] == ["X"]


def test_three_matching_bills_are_not_enough_to_be_regular(review):
    flags, _ = review([bill(f"R{day}", f"2025-01-{day:02d}", 100) for day in (1, 8, 15)])
    assert flags == [("Possible duplicate", "Kept", "Medium")] * 2


def test_separate_orders_for_the_same_amount_are_lowered(review):
    flags, _ = review(
        [bill("A", "2025-02-01", 100, "PO-1"), bill("B", "2025-02-03", 100, "PO-2")],
        [order("PO-1", 100), order("PO-2", 100)],
    )
    assert flags == [("Possible duplicate", "Lowered", "Low")]


# Over PO -------------------------------------------------------------------


@pytest.mark.parametrize(
    "billed, expected",
    [
        (5100, []),  # exactly 2% over is allowed
        (5100.01, [("Over PO", "Kept", "High")]),
    ],
)
def test_po_allowance_is_two_percent(review, billed, expected):
    flags, _ = review([bill("A", "2025-02-01", billed, "PO-1")], [order("PO-1", 5000)])
    assert flags == expected


def test_a_small_excess_is_lowered(review):
    flags, _ = review([bill("A", "2025-02-01", 540, "PO-1")], [order("PO-1", 500)])
    assert flags == [("Over PO", "Lowered", "Medium")]


def test_po_billing_adds_up_over_several_invoices(review):
    invoices = [bill("A", "2025-02-01", 600, "PO-1"), bill("B", "2025-03-01", 700, "PO-1")]
    _, results = review(invoices, [order("PO-1", 1000)])
    assert [(e["type"], e["invoice"]) for e in results["exceptions"]] == [("Over PO", "B")]


# No valid PO ---------------------------------------------------------------


@pytest.mark.parametrize("dollars, po, expected", [(999.99, None, 0), (1000, None, 1), (1000, "PO-404", 1), (1000, "PO-2", 1)])
def test_po_is_required_from_1000_dollars(review, dollars, po, expected):
    # PO-2 exists but belongs to another vendor.
    flags, _ = review([bill("A", "2025-02-01", dollars, po)], [order("PO-2", 5000, "Other Co")])
    assert flags == [("No valid PO", "Kept", "High")] * expected


def test_an_open_po_with_the_same_amount_lowers_confidence(review):
    flags, results = review([bill("A", "2025-02-01", 1500)], [order("PO-7", 1500)])
    assert flags == [("No valid PO", "Lowered", "Medium")]
    assert "PO-7" in results["exceptions"][0]["skeptic_reason"]


# Total mismatch ------------------------------------------------------------


@pytest.mark.parametrize("total, result", [(100.05, "Removed"), (99.95, "Removed"), (100.06, "Kept"), (90, "Kept")])
def test_rounding_is_removed_and_larger_differences_are_kept(review, total, result):
    flags, _ = review([bill("A", "2025-02-01", 100, total=total)])
    assert flags == [("Total mismatch", result, "High")]


# Unusual amount ------------------------------------------------------------


def history(count):
    """Bills a month or so apart, each for a slightly different amount near $100."""
    return [bill(f"H{i}", f"2025-{1 + i // 2:02d}-{1 + 14 * (i % 2):02d}", 100 + i / 100) for i in range(count)]


@pytest.mark.parametrize(
    "earlier, dollars, expected",
    [
        (4, 900, []),  # too little history to judge
        (5, 900, [("Unusual amount", "Lowered", "Low")]),
        (10, 900, [("Unusual amount", "Kept", "Medium")]),
        (10, 300, []),  # not more than 3 times the typical amount
    ],
)
def test_unusual_amount_needs_history(review, earlier, dollars, expected):
    flags, _ = review(history(earlier) + [bill("BIG", "2025-12-01", dollars)])
    assert flags == expected


def test_a_large_amount_with_an_approved_po_is_removed(review):
    flags, _ = review(history(10) + [bill("BIG", "2025-12-01", 900, "PO-1")], [order("PO-1", 900)])
    assert flags == [("Unusual amount", "Removed", "Medium")]


# The whole run -------------------------------------------------------------


def test_removed_flags_are_saved_shown_and_left_out_of_the_totals(review, tmp_path):
    _, results = review([bill("A", "2025-02-01", 100, total=100.02), bill("B", "2025-03-01", 200, total=250)])
    assert [e["invoice"] for e in results["removed"]] == ["A"]
    assert results["summary"]["flag_count"] == 1
    assert results["summary"]["flagged_cents"] == 25000
    connection = connect(tmp_path / "test.db")
    assert connection.execute("SELECT COUNT(*) FROM exceptions").fetchone()[0] == 2
    assert connection.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 0  # people decide, not agents
    connection.close()


def test_every_flag_is_complete(review):
    _, results = review([bill("A", "2025-01-01", 1500), bill("A", "2025-01-02", 1500, total=1600)])
    assert len(results["exceptions"]) == 4
    for flag in results["exceptions"]:
        for part in ("evidence", "severity", "confidence", "action", "skeptic_result", "skeptic_reason"):
            assert flag[part]


def test_an_invoice_with_two_flags_counts_once_in_the_flagged_value(review):
    _, results = review([bill("A", "2025-01-01", 1500, total=1600)])
    assert results["summary"]["flag_count"] == 2
    assert results["summary"]["flagged_cents"] == 160000


def test_open_invoices_come_from_payments(review):
    invoices = [bill("A", "2025-01-01", 100), bill("B", "2025-02-01", 200), bill("C", "2025-03-01", 300)]
    payments = [Payment("1", invoices[0].source_id, "2025-01-20", 10000), Payment("2", invoices[1].source_id, "2025-02-20", 500)]
    _, results = review(invoices, payments=payments)
    assert (results["summary"]["open_count"], results["summary"]["open_cents"]) == (2, 50000)


def test_a_source_without_payments_does_not_guess_what_is_open(review):
    _, results = review([bill("A", "2025-01-01", 100)])
    assert results["summary"]["open_count"] is None


def test_a_later_import_is_checked_against_earlier_ones(review):
    review([bill("A", "2025-01-01", 100)], name="first")
    _, results = review([bill("A", "2025-02-01", 100)], name="second")
    assert [(e["type"], e["invoice"]) for e in results["exceptions"]] == [("Repeated invoice number", "A")]
    assert results["summary"]["invoice_count"] == 1


def test_the_timeline_has_one_real_note_per_agent(review, tmp_path):
    _, results = review([bill("A", "2025-01-01", 100, total=100.01)])
    assert len(results["handoffs"]) == 6
    assert results["handoffs"][3] == "Re-checked 1 flag: kept 0, lowered 0, removed 1."
    connection = connect(tmp_path / "test.db")
    agents = [row["agent"] for row in connection.execute("SELECT agent FROM agent_events ORDER BY event_id")]
    connection.close()
    assert agents == ["Intake", "Data", "Risk", "Skeptic", "Report", "Human Review"]


def test_the_saved_demo_results_match_the_code():
    saved = RESULTS_FILE.read_text(encoding="utf-8")
    assert saved == demo_results_script(), "Run: python3 -m ledgermind.export_demo"
