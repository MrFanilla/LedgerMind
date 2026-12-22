"""Measure what the agents catch, miss and wrongly flag.

This compares the agents' flags with the answer key. It only measures. It never
changes a rule, and only tests may read an answer key.

Three groups are scored:
- Demo dataset: the data shown on the page.
- Five new datasets: the same kinds of errors in different random invoices.
- Hard cases: errors made to sit outside the rules' limits, to show blind spots.
"""

import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from ledgermind.database import connect
from ledgermind.generate_demo import DEMO_SEED, LAST_DAY, DemoDataset, calculate_tax
from ledgermind.review import review_source
from ledgermind.risk import RULES
from ledgermind.sources.demo_source import DemoSource

NEW_SEEDS = [101, 102, 103, 104, 105]
HARD_SEED = 200
CASES_PER_HARD_TYPE = 6

HARD_ERRORS = {
    "late_duplicate": "Same amount, new number, 20 to 40 days later",
    "changed_duplicate": "Copy with a new number and an amount changed by up to $5",
    "moderately_unusual": "2 to 2.8 times the vendor's typical amount, no PO",
    "just_under_limit": "No PO, billed at $950 to $999 to stay under $1,000",
}
HARD_LOOK_ALIKES = {
    "separate_orders": "Two real orders for the same amount, each with its own PO",
    "reused_number": "A vendor reuses an old number on a different, valid bill",
}


@dataclass
class Score:
    """Counts for one rule. A flag counts only if the invoice and the rule both match."""

    planted: int = 0
    raised: int = 0  # planted errors the rule flagged
    caught: int = 0  # planted errors still flagged after the Skeptic
    false_before: int = 0
    false_after: int = 0

    def add(self, other):
        for name in vars(self):
            setattr(self, name, getattr(self, name) + getattr(other, name))


@dataclass
class HardResult:
    cases: int = 0
    flagged: int = 0  # flagged by any rule, after the Skeptic
    confidence: Counter = field(default_factory=Counter)


def run_dataset(dataset):
    """Run the real app on a dataset and return (record ID, rule, result, confidence) rows."""
    with tempfile.TemporaryDirectory() as folder:
        dataset.write(Path(folder) / "demo")
        # Prove that the app does not need the answers.
        (Path(folder) / "demo" / "answer_key.csv").unlink()
        database_file = Path(folder) / "test.db"
        review_source(DemoSource(Path(folder) / "demo"), database_file)
        connection = connect(database_file)
        flags = connection.execute(
            """
            SELECT source_id, rule, skeptic_result, confidence
            FROM exceptions JOIN invoices USING (invoice_id)
            """
        ).fetchall()
        connection.close()
    return [tuple(flag) for flag in flags]


def score_dataset(seed):
    dataset = DemoDataset(seed).build()
    planted = {(a.invoice.record_id, a.type) for a in dataset.answers if a.kind == "planted_error"}
    scores = {rule: Score() for rule in RULES}
    for _, rule in planted:
        if rule in scores:  # unreadable rows are Intake's job, not a rule
            scores[rule].planted += 1
    for record_id, rule, result, _ in run_dataset(dataset):
        still_flagged = result != "Removed"
        if (record_id, rule) in planted:
            scores[rule].raised += 1
            scores[rule].caught += still_flagged
        else:
            scores[rule].false_before += 1
            scores[rule].false_after += still_flagged
    return scores


def score_new_datasets():
    totals = {rule: Score() for rule in RULES}
    for seed in NEW_SEEDS:
        for rule, score in score_dataset(seed).items():
            totals[rule].add(score)
    return totals


class HardDataset(DemoDataset):
    """Clean invoices plus the hard cases, with none of the usual planted errors."""

    def build(self):
        self._add_clean_invoices()
        self.hard_cases = {}  # case type -> invoices
        early = LAST_DAY - timedelta(days=45)
        n = CASES_PER_HARD_TYPE

        self.hard_cases["late_duplicate"] = [
            self._add_copy(i, f"{i.number}-B", self.random.randint(20, 40))
            for i in self._pick(n, lambda i: i.group == "small" and i.day <= early)
        ]
        changed = [
            self._add_copy(i, f"{i.number}-B", self.random.randint(1, 10))
            for i in self._pick(n, lambda i: i.group == "small" and i.day <= early)
        ]
        for invoice in changed:
            self._set_subtotal(invoice, invoice.subtotal + self.random.randint(50, 450))
        self.hard_cases["changed_duplicate"] = changed

        unusual = self._pick(n, self._is_low_cost_with_history)
        for invoice in unusual:
            self._multiply_amount(invoice, self.random.uniform(2, 2.8))
        self.hard_cases["moderately_unusual"] = unusual

        under = self._pick(n, self._is_last_on_po)
        for invoice in under:
            invoice.po = ""
            self._set_subtotal(invoice, self.random.randint(88000, 92400))
        self.hard_cases["just_under_limit"] = under

        separate = []
        for original in self._pick(n, lambda i: self._is_last_on_po(i) and i.day <= early):
            second = self._add_copy(original, f"{original.number}-2", self.random.randint(1, 10))
            self._add_order([second])
            separate.append(second)
        self.hard_cases["separate_orders"] = separate

        reused = self._pick(n, lambda i: i.group == "small" and int(i.number.split("-")[1]) > 1030)
        for invoice in reused:
            initials, position = invoice.number.split("-")
            invoice.number = f"{initials}-{int(position) - 30}"
        self.hard_cases["reused_number"] = reused

        self._number_records()
        return self

    def _set_subtotal(self, invoice, subtotal):
        invoice.subtotal = subtotal
        invoice.tax = calculate_tax(subtotal)
        invoice.total = subtotal + invoice.tax


def score_hard_cases():
    dataset = HardDataset(HARD_SEED).build()
    confidence = {record_id: c for record_id, _, result, c in run_dataset(dataset) if result != "Removed"}
    results = {}
    for case_type, invoices in dataset.hard_cases.items():
        found = [confidence[i.record_id] for i in invoices if i.record_id in confidence]
        results[case_type] = HardResult(len(invoices), len(found), Counter(found))
    return results


def score_table(scores):
    lines = [
        "| Rule | Planted | Caught | Missed | False alarms from rules | False alarms after Skeptic |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    total = Score()
    for rule, score in scores.items():
        total.add(score)
        lines.append(_score_row(RULES[rule][1], score))
    lines.append(_score_row("**Total**", total))
    return "\n".join(lines)


def _score_row(name, s):
    return f"| {name} | {s.planted} | {s.caught} | {s.planted - s.caught} | {s.false_before} | {s.false_after} |"


def hard_table(results):
    lines = ["| Hard case | Should it be flagged? | Cases | Flagged |", "| --- | --- | --- | --- |"]
    for names, answer in ((HARD_ERRORS, "Yes"), (HARD_LOOK_ALIKES, "No")):
        for case_type, description in names.items():
            r = results[case_type]
            detail = ", ".join(f"{count} {level}" for level, count in r.confidence.items())
            lines.append(f"| {description} | {answer} | {r.cases} | {r.flagged}{f' ({detail} confidence)' if detail else ''} |")
    return "\n".join(lines)


def accuracy_report():
    """The tables shown after every test run and copied into the README."""
    return {
        "Demo dataset": score_table(score_dataset(DEMO_SEED)),
        "Five new datasets, added together": score_table(score_new_datasets()),
        "Hard cases": hard_table(score_hard_cases()),
    }


if __name__ == "__main__":
    for title, table in accuracy_report().items():
        print(f"\n{title}\n\n{table}")
