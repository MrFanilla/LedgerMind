"""Keep the published accuracy figures honest.

These tests do not demand a good score. They check that the README shows exactly
what a fresh measurement gives, including the misses.
"""

from ledgermind.database import PROJECT_FOLDER
from tests.accuracy import Score, score_table


def test_readme_shows_the_measured_figures(accuracy_tables):
    readme = (PROJECT_FOLDER / "README.md").read_text(encoding="utf-8")
    for title, table in accuracy_tables.items():
        assert table in readme, f"README table '{title}' is out of date. Run: python -m tests.accuracy"


def test_the_report_shows_misses_and_false_alarms():
    row = score_table({"over_po": Score(planted=10, raised=8, caught=7, false_before=5, false_after=2)})
    assert "| Over PO | 10 | 7 | 3 | 5 | 2 |" in row


def test_the_app_never_reads_the_answer_key():
    # demo_source.py names the file only in a warning not to read it.
    allowed = {"generate_demo.py", "demo_source.py"}
    for path in (PROJECT_FOLDER / "ledgermind").rglob("*.py"):
        if path.name not in allowed:
            assert "answer_key" not in path.read_text(encoding="utf-8"), path.name
    assert "planted" not in (PROJECT_FOLDER / "demo-results.js").read_text(encoding="utf-8")
