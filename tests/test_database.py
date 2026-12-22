"""Check that the database is created and enforces the project rules."""

import sqlite3

import pytest

from ledgermind.database import connect, create_database

EXPECTED_TABLES = {
    "vendors",
    "purchase_orders",
    "imports",
    "invoices",
    "payments",
    "rejected_records",
    "agent_runs",
    "agent_events",
    "exceptions",
    "reviews",
}

ADD_IMPORT = "INSERT INTO imports (source_type, source_name, fingerprint) VALUES ('csv', ?, 'abc')"

ADD_INVOICE = """
    INSERT INTO invoices (import_id, source_id, vendor_id, invoice_number, invoice_date,
                          due_date, subtotal_cents, tax_cents, total_cents, po_number)
    VALUES (1, ?, ?, 'INV-001', '2026-01-05', '2026-02-04', 10000, 800, ?, ?)
"""

ADD_EXCEPTION = """
    INSERT INTO exceptions (run_id, invoice_id, rule, evidence, severity, confidence,
                            recommended_action, starting_confidence, skeptic_result, skeptic_reason)
    VALUES (1, 1, 'total_mismatch', ?, ?, ?, ?, 'High', 'Kept', 'Too large to be rounding')
"""

ADD_REVIEW = "INSERT INTO reviews (exception_id, decision, reviewer) VALUES (1, ?, ?)"


@pytest.fixture
def database(tmp_path):
    """A temporary database with one vendor, import, invoice, run and flag."""
    database_file = tmp_path / "test.db"
    create_database(database_file)
    connection = connect(database_file)
    connection.execute("INSERT INTO vendors (name, category) VALUES ('Demo Paper Co', 'Office')")
    connection.execute(ADD_IMPORT, ("demo.csv",))
    connection.execute(ADD_INVOICE, ("row-2", 1, 10800, None))
    connection.execute("INSERT INTO agent_runs (import_id) VALUES (1)")
    connection.execute(ADD_EXCEPTION, ("Total is off by $1.00", "Medium", "High", "Request a corrected invoice"))
    connection.commit()
    yield connection
    connection.close()


def test_all_tables_are_created(database):
    rows = database.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    assert {row["name"] for row in rows} == EXPECTED_TABLES


def test_creating_the_database_again_keeps_the_data(tmp_path):
    database_file = tmp_path / "test.db"
    create_database(database_file)
    connection = connect(database_file)
    connection.execute("INSERT INTO vendors (name, category) VALUES ('Demo Paper Co', 'Office')")
    connection.commit()
    connection.close()

    create_database(database_file)

    connection = connect(database_file)
    count = connection.execute("SELECT COUNT(*) FROM vendors").fetchone()[0]
    connection.close()
    assert count == 1


def test_invoice_needs_a_known_vendor(database):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute(ADD_INVOICE, ("row-3", 999, 10800, None))


def test_money_must_be_whole_cents(database):
    with pytest.raises(sqlite3.IntegrityError, match="cannot store REAL"):
        database.execute(ADD_INVOICE, ("row-3", 1, 108.5, None))


def test_problem_invoices_are_stored_so_risk_can_flag_them(database):
    # Same invoice number as the first, an unknown PO, and a total that is off by $1.00.
    database.execute(ADD_INVOICE, ("row-3", 1, 10900, "PO-UNKNOWN"))
    count = database.execute("SELECT COUNT(*) FROM invoices WHERE invoice_number = 'INV-001'").fetchone()[0]
    assert count == 2


def test_the_same_data_cannot_load_twice(database):
    with pytest.raises(sqlite3.IntegrityError, match="imports.fingerprint"):
        database.execute(ADD_IMPORT, ("renamed.csv",))


@pytest.mark.parametrize(
    "values",
    [
        ("", "High", "High", "Hold"),
        (None, "High", "High", "Hold"),
        ("Evidence", None, "High", "Hold"),
        ("Evidence", "Urgent", "High", "Hold"),
        ("Evidence", "High", None, "Hold"),
        ("Evidence", "High", "95%", "Hold"),
        ("Evidence", "High", "High", ""),
        ("Evidence", "High", "High", None),
    ],
)
def test_incomplete_flags_are_refused(database, values):
    with pytest.raises(sqlite3.IntegrityError):
        database.execute(ADD_EXCEPTION, values)


def test_new_flags_have_no_decision(database):
    assert database.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 0


@pytest.mark.parametrize("decision, reviewer", [("Paid", "Reviewer"), ("Approved", "")])
def test_review_needs_a_valid_decision_and_a_reviewer(database, decision, reviewer):
    with pytest.raises(sqlite3.IntegrityError):
        database.execute(ADD_REVIEW, (decision, reviewer))


def test_a_changed_decision_is_added_and_the_old_one_stays(database):
    database.execute(ADD_REVIEW, ("Approved", "Reviewer"))
    database.execute(ADD_REVIEW, ("Rejected", "Reviewer"))

    with pytest.raises(sqlite3.IntegrityError, match="cannot be changed"):
        database.execute("UPDATE reviews SET decision = 'Approved'")
    with pytest.raises(sqlite3.IntegrityError, match="cannot be deleted"):
        database.execute("DELETE FROM reviews")

    rows = database.execute("SELECT decision FROM reviews ORDER BY review_id")
    assert [row["decision"] for row in rows] == ["Approved", "Rejected"]
