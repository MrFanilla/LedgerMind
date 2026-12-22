"""Run the agents in order on one import and save what each one did.

Intake -> Data -> Risk -> Skeptic -> Report -> Human Review

Intake and Data have already done their work when an import is saved (see
load.py). Their timeline entries report what the database shows they did.
"""

from __future__ import annotations

from collections import Counter

from ledgermind.ledger import Ledger
from ledgermind.report import summarize
from ledgermind.risk import find_flags
from ledgermind.skeptic import recheck


def run_agents(connection, import_id):
    """Review one import and return the run's ID. Nothing is saved if a step fails."""
    with connection:
        run_id = connection.execute("INSERT INTO agent_runs (import_id) VALUES (?)", (import_id,)).lastrowid
        _describe_intake_and_data(connection, run_id, import_id)

        ledger = Ledger(connection, import_id)
        reviewed = len(ledger.invoices_to_review())
        flags = find_flags(ledger)
        _log(connection, run_id, "Risk", f"Checked {reviewed:,} invoices with six rules and raised {count(len(flags), 'flag')}.")

        results = Counter()
        for flag in flags:
            verdict = recheck(ledger, flag)
            results[verdict.result] += 1
            _save_flag(connection, run_id, flag, verdict)
        _log(
            connection,
            run_id,
            "Skeptic",
            f"Re-checked {count(len(flags), 'flag')}: kept {results['Kept']}, "
            f"lowered {results['Lowered']}, removed {results['Removed']}.",
        )

        summary = summarize(connection, run_id)
        _log(
            connection,
            run_id,
            "Report",
            f"Added up {count(len(summary['by_vendor']), 'vendor')} and drafted the memo.",
        )
        waiting = count(summary["flag_count"], "flag")
        _log(connection, run_id, "Human Review", f"{waiting} for you to decide. Nothing is paid or sent.")
        connection.execute("UPDATE agent_runs SET status = 'Finished' WHERE run_id = ?", (run_id,))
    return run_id


def count(number, noun):
    """Turn (1, "flag") into "1 flag" and (2, "flag") into "2 flags"."""
    return f"{number:,} {noun}" if number == 1 else f"{number:,} {noun}s"


def _describe_intake_and_data(connection, run_id, import_id):
    saved = connection.execute("SELECT COUNT(*) FROM invoices WHERE import_id = ?", (import_id,)).fetchone()[0]
    set_aside = Counter(
        row["agent"]
        for row in connection.execute(
            "SELECT agent FROM rejected_records WHERE import_id = ? AND record_type = 'invoice'", (import_id,)
        )
    )
    accepted = saved + set_aside["Data"]
    received = accepted + set_aside["Intake"]
    _log(
        connection,
        run_id,
        "Intake",
        f"Accepted {accepted:,} of {count(received, 'row')}. Set aside {set_aside['Intake']} invalid.",
    )
    with_po = connection.execute(
        """
        SELECT COUNT(*) FROM invoices
        JOIN purchase_orders USING (po_number, vendor_id)
        WHERE import_id = ?
        """,
        (import_id,),
    ).fetchone()[0]
    _log(
        connection,
        run_id,
        "Data",
        f"Matched {saved:,} to vendors and {with_po:,} to POs. Set aside {set_aside['Data']}.",
    )


def _log(connection, run_id, agent, message):
    connection.execute(
        "INSERT INTO agent_events (run_id, agent, message) VALUES (?, ?, ?)", (run_id, agent, message)
    )


def _save_flag(connection, run_id, flag, verdict):
    connection.execute(
        """
        INSERT INTO exceptions (run_id, invoice_id, rule, evidence, severity, starting_confidence,
                                confidence, recommended_action, skeptic_result, skeptic_reason)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            flag.invoice.invoice_id,
            flag.rule,
            flag.evidence,
            flag.severity,
            flag.confidence,
            verdict.confidence,
            flag.recommended_action,
            verdict.result,
            verdict.reason,
        ),
    )
