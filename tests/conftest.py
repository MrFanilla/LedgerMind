"""Print the accuracy report after every test run."""

import pytest

from tests.accuracy import accuracy_report

REPORT = {}


@pytest.fixture(scope="session")
def accuracy_tables():
    REPORT.update(accuracy_report())
    return REPORT


def pytest_terminal_summary(terminalreporter):
    if REPORT:
        terminalreporter.section("What the agents catch, miss and wrongly flag")
        for title, table in REPORT.items():
            terminalreporter.write_line(f"\n{title}\n\n{table}")
