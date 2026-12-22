-- LedgerMind database tables. Synthetic data only.
--
-- Money is stored as whole cents: $125.50 is 12550.
-- Dates are stored as text in YYYY-MM-DD order, so they sort correctly.
-- STRICT makes SQLite reject the wrong type, such as text in a cents column.

-- A made-up vendor.
-- NOCASE treats "Demo Paper Co" and "demo paper co" as the same name.
CREATE TABLE IF NOT EXISTS vendors (
    vendor_id INTEGER PRIMARY KEY,
    name      TEXT NOT NULL COLLATE NOCASE UNIQUE,
    category  TEXT NOT NULL
) STRICT;

-- An approved order that invoices are checked against.
CREATE TABLE IF NOT EXISTS purchase_orders (
    po_number    TEXT PRIMARY KEY NOT NULL,
    vendor_id    INTEGER NOT NULL REFERENCES vendors (vendor_id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    order_date   TEXT NOT NULL
) STRICT;

-- One load of data from one source, such as the demo dataset or a CSV file.
-- The unique fingerprint is made from the contents, so the same data cannot
-- load twice.
CREATE TABLE IF NOT EXISTS imports (
    import_id   INTEGER PRIMARY KEY,
    source_type TEXT NOT NULL,
    source_name TEXT NOT NULL,
    fingerprint TEXT NOT NULL UNIQUE,
    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

-- An accepted invoice. Three problems are allowed in on purpose, because the
-- Risk agent must be able to find them:
--   * the same invoice number used twice
--   * a PO number that is missing or does not exist
--   * a subtotal and tax that do not add up to the total
-- source_id is the invoice's ID in the place it came from.
CREATE TABLE IF NOT EXISTS invoices (
    invoice_id     INTEGER PRIMARY KEY,
    import_id      INTEGER NOT NULL REFERENCES imports (import_id),
    source_id      TEXT NOT NULL,
    vendor_id      INTEGER NOT NULL REFERENCES vendors (vendor_id),
    invoice_number TEXT NOT NULL,
    invoice_date   TEXT NOT NULL,
    due_date       TEXT NOT NULL,
    subtotal_cents INTEGER NOT NULL,
    tax_cents      INTEGER NOT NULL,
    total_cents    INTEGER NOT NULL,
    po_number      TEXT,
    UNIQUE (import_id, source_id)
) STRICT;

-- A past payment, kept for reporting. LedgerMind never makes a payment.
CREATE TABLE IF NOT EXISTS payments (
    payment_id   INTEGER PRIMARY KEY,
    import_id    INTEGER NOT NULL REFERENCES imports (import_id),
    source_id    TEXT NOT NULL,
    invoice_id   INTEGER NOT NULL REFERENCES invoices (invoice_id),
    payment_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    UNIQUE (import_id, source_id)
) STRICT;

-- An invoice or payment that was set aside, with the reason.
CREATE TABLE IF NOT EXISTS rejected_records (
    rejected_id INTEGER PRIMARY KEY,
    import_id   INTEGER NOT NULL REFERENCES imports (import_id),
    agent       TEXT NOT NULL CHECK (agent IN ('Intake', 'Data')),
    record_type TEXT NOT NULL,
    source_id   TEXT NOT NULL,
    raw_text    TEXT NOT NULL,
    reason      TEXT NOT NULL
) STRICT;

-- One pass through the agent workflow.
CREATE TABLE IF NOT EXISTS agent_runs (
    run_id     INTEGER PRIMARY KEY,
    import_id  INTEGER NOT NULL REFERENCES imports (import_id),
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status     TEXT NOT NULL DEFAULT 'Running'
               CHECK (status IN ('Running', 'Finished', 'Failed'))
) STRICT;

-- One entry on the agent timeline.
CREATE TABLE IF NOT EXISTS agent_events (
    event_id   INTEGER PRIMARY KEY,
    run_id     INTEGER NOT NULL REFERENCES agent_runs (run_id),
    agent      TEXT NOT NULL
               CHECK (agent IN ('Intake', 'Data', 'Risk', 'Skeptic', 'Report', 'Human Review')),
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

-- One flag on one invoice. Evidence, severity, confidence and a recommended
-- action are all required, and so is the Skeptic's result and reason.
-- A flag the Skeptic removes stays in this table, so a person can check it.
CREATE TABLE IF NOT EXISTS exceptions (
    exception_id        INTEGER PRIMARY KEY,
    run_id              INTEGER NOT NULL REFERENCES agent_runs (run_id),
    invoice_id          INTEGER NOT NULL REFERENCES invoices (invoice_id),
    rule                TEXT NOT NULL,
    evidence            TEXT NOT NULL CHECK (trim(evidence) <> ''),
    severity            TEXT NOT NULL CHECK (severity IN ('High', 'Medium', 'Low')),
    starting_confidence TEXT NOT NULL CHECK (starting_confidence IN ('High', 'Medium', 'Low')),
    confidence          TEXT NOT NULL CHECK (confidence IN ('High', 'Medium', 'Low')),
    recommended_action  TEXT NOT NULL CHECK (trim(recommended_action) <> ''),
    skeptic_result      TEXT NOT NULL CHECK (skeptic_result IN ('Kept', 'Lowered', 'Removed')),
    skeptic_reason      TEXT NOT NULL CHECK (trim(skeptic_reason) <> '')
) STRICT;

-- One human decision on a flag. A flag with no review is still pending.
--   Approved = the person agrees with the recommended action.
--   Rejected = the person dismisses the flag.
--   Edited   = the person writes their own action, which is stored in note.
-- No decision approves a payment.
CREATE TABLE IF NOT EXISTS reviews (
    review_id    INTEGER PRIMARY KEY,
    exception_id INTEGER NOT NULL REFERENCES exceptions (exception_id),
    decision     TEXT NOT NULL CHECK (decision IN ('Approved', 'Rejected', 'Edited')),
    reviewer     TEXT NOT NULL CHECK (trim(reviewer) <> ''),
    note         TEXT NOT NULL DEFAULT '',
    decided_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (decision <> 'Edited' OR trim(note) <> '')
) STRICT;

-- Reviews are an audit trail, so the database refuses to change or delete one.
-- A changed decision is added as a new review.
CREATE TRIGGER IF NOT EXISTS reviews_cannot_be_changed
BEFORE UPDATE ON reviews
BEGIN
    SELECT RAISE(ABORT, 'Reviews cannot be changed. Add a new review instead.');
END;

CREATE TRIGGER IF NOT EXISTS reviews_cannot_be_deleted
BEFORE DELETE ON reviews
BEGIN
    SELECT RAISE(ABORT, 'Reviews cannot be deleted.');
END;
