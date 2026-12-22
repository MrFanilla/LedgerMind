"""Save what a person decides about a flag.

    Approved = the person agrees with the recommended action.
    Rejected = the person dismisses the flag.
    Edited   = the person replaces the recommended action with their own words.

None of these pays, sends or changes an invoice. Changing your mind adds a new
row and keeps the old one, so the database holds the full history.
"""

from __future__ import annotations

import sqlite3

from ledgermind.database import DATABASE_FILE, connect

REVIEWER = "Local user"  # LedgerMind has no logins, so it cannot tell people apart


class DecisionError(Exception):
    """The decision was not saved, with a reason a person can act on."""


def save_decision(exception_id, decision, note="", database_file=DATABASE_FILE):
    """Save one decision and return it as the page shows it."""
    if not isinstance(exception_id, int) or not isinstance(note, str):
        raise DecisionError("The decision was not in the expected format.")
    if decision == "Edited" and not note.strip():
        raise DecisionError("An edit needs your own recommended action.")

    connection = connect(database_file)
    try:
        with connection:
            review_id = connection.execute(
                "INSERT INTO reviews (exception_id, decision, reviewer, note) VALUES (?, ?, ?, ?)",
                (exception_id, decision, REVIEWER, note.strip()),
            ).lastrowid
        return dict(
            connection.execute(
                "SELECT decision, note, decided_at FROM reviews WHERE review_id = ?", (review_id,)
            ).fetchone()
        )
    except sqlite3.IntegrityError as problem:
        # The database refuses unknown decisions and flags that do not exist.
        raise DecisionError("That flag or decision does not exist. Run the batch again.") from problem
    finally:
        connection.close()
