"""Report Agent: adds up the results in SQL and prepares them for the page."""

from __future__ import annotations

from ledgermind.risk import RULES


def summarize(connection, run_id):
    """The figures at the top of the page. All money is in cents."""
    import_id = connection.execute("SELECT import_id FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone()[0]

    def one(sql, value):
        return connection.execute(sql, (value,)).fetchone()

    totals = one("SELECT COUNT(*) AS count, SUM(total_cents) AS cents FROM invoices WHERE import_id = ?", import_id)
    # An invoice is open until its payments add up to its total.
    open_invoices = one(
        """
        SELECT COUNT(*) AS count, COALESCE(SUM(total_cents), 0) AS cents
        FROM invoices
        WHERE import_id = ? AND total_cents > (
            SELECT COALESCE(SUM(amount_cents), 0) FROM payments WHERE payments.invoice_id = invoices.invoice_id
        )
        """,
        import_id,
    )
    has_payments = one("SELECT COUNT(*) AS count FROM payments WHERE import_id = ?", import_id)["count"] > 0
    flags = one(
        """
        SELECT COUNT(*) AS count, COALESCE(SUM(severity = 'High'), 0) AS high
        FROM exceptions WHERE run_id = ? AND skeptic_result <> 'Removed'
        """,
        run_id,
    )
    # An invoice with two flags is counted once, so the value is not overstated.
    flagged_cents = one(
        """
        SELECT COALESCE(SUM(total_cents), 0) AS cents
        FROM invoices
        WHERE invoice_id IN (SELECT invoice_id FROM exceptions WHERE run_id = ? AND skeptic_result <> 'Removed')
        """,
        run_id,
    )["cents"]
    by_vendor = connection.execute(
        """
        SELECT name, SUM(total_cents) AS cents
        FROM invoices JOIN vendors USING (vendor_id)
        WHERE import_id = ? GROUP BY vendor_id ORDER BY cents DESC, name
        """,
        (import_id,),
    )
    by_month = connection.execute(
        """
        SELECT substr(invoice_date, 1, 7) AS month, SUM(total_cents) AS cents
        FROM invoices WHERE import_id = ? GROUP BY month ORDER BY month
        """,
        (import_id,),
    )
    return {
        "invoice_count": totals["count"],
        "total_cents": totals["cents"],
        # Without payment data, nobody can say which invoices are open.
        "open_count": open_invoices["count"] if has_payments else None,
        "open_cents": open_invoices["cents"] if has_payments else None,
        "flag_count": flags["count"],
        "high_count": flags["high"],
        "flagged_cents": flagged_cents,
        "by_vendor": [[row["name"], row["cents"]] for row in by_vendor],
        "by_month": [[row["month"], row["cents"]] for row in by_month],
    }


def _latest_decision(connection, flag):
    """The newest decision on this flag, including one made in an earlier run.

    Every run saves its flags again, so a decision is matched by invoice, rule and
    evidence. If a rule change alters the evidence, the flag needs a new decision.
    """
    row = connection.execute(
        """
        SELECT decision, note, decided_at
        FROM reviews JOIN exceptions USING (exception_id)
        WHERE invoice_id = ? AND rule = ? AND evidence = ?
        ORDER BY review_id DESC LIMIT 1
        """,
        (flag["invoice_id"], flag["rule"], flag["evidence"]),
    ).fetchone()
    return dict(row) if row else None


def page_results(connection, run_id):
    """Everything the page needs to show one run."""
    source = connection.execute(
        "SELECT import_id, source_name FROM agent_runs JOIN imports USING (import_id) WHERE run_id = ?", (run_id,)
    ).fetchone()
    exceptions = [
        {
            "id": row["exception_id"],
            "severity": row["severity"],
            "type": RULES[row["rule"]][1],
            "invoice": row["invoice_number"],
            "vendor": row["name"],
            "cents": row["total_cents"],
            "evidence": row["evidence"],
            "action": row["recommended_action"],
            "confidence": row["confidence"],
            "skeptic_result": row["skeptic_result"],
            "skeptic_reason": row["skeptic_reason"],
            "decision": _latest_decision(connection, row),
        }
        for row in connection.execute(
            """
            SELECT exceptions.*, invoice_number, total_cents, name
            FROM exceptions JOIN invoices USING (invoice_id) JOIN vendors USING (vendor_id)
            WHERE run_id = ?
            ORDER BY CASE severity WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,
                     total_cents DESC, exception_id
            """,
            (run_id,),
        ).fetchall()
    ]
    return {
        "source": source["source_name"],
        "summary": summarize(connection, run_id),
        "handoffs": [
            row["message"]
            for row in connection.execute(
                "SELECT message FROM agent_events WHERE run_id = ? ORDER BY event_id", (run_id,)
            )
        ],
        "exceptions": [e for e in exceptions if e["skeptic_result"] != "Removed"],
        "removed": [e for e in exceptions if e["skeptic_result"] == "Removed"],
        "set_aside": [
            row["reason"]
            for row in connection.execute(
                "SELECT reason FROM rejected_records WHERE import_id = ? ORDER BY rejected_id", (source["import_id"],)
            )
        ],
    }
