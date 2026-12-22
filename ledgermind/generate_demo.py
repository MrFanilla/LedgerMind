"""Create the synthetic demo dataset, with errors planted on purpose.

    python -m ledgermind.generate_demo

How it works:
1. Make a year of clean invoices, purchase orders (POs) and vendors.
2. Plant a known number of each error type in randomly chosen invoices.
3. Add innocent look-alikes that seem suspicious but are fine.
4. Write the CSV files, plus an answer key that lists what was planted.

The same seed always makes the same data. Every vendor and invoice is made up.
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from ledgermind.sources.demo_source import DEMO_FOLDER

DEMO_SEED = 2025
FIRST_DAY = date(2025, 1, 1)
LAST_DAY = date(2025, 12, 31)
TAX_PERCENT = 8

# How many of each error to plant.
PLANTED_ERRORS = {
    "repeated_invoice_number": 12,
    "possible_duplicate": 12,
    "over_po": 12,
    "no_valid_po": 12,
    "total_mismatch": 12,
    "unusual_amount": 12,
    "unreadable_row": 6,
}
LARGE_BUT_VALID = 5
SLIGHTLY_OVER_PO = 5

# Name, category, typical subtotal in dollars. Invoices vary around this amount.
# Vendors under $1,000 bill without a PO. The larger ones always have a PO.
SMALL_VENDORS = [
    ("Paperwhistle Office Supply", "Office supplies", 90),
    ("Bluefern Coffee Service", "Office supplies", 110),
    ("Quickacorn Couriers", "Shipping", 120),
    ("Lanternfish Print Shop", "Marketing", 140),
    ("Mosskettle Catering", "Meals", 160),
    ("Tinwhistle Plant Care", "Facilities", 250),
    ("Copperleaf Uniforms", "Facilities", 350),
    ("Driftpine Tool Rental", "Maintenance", 450),
    ("Marblefox Training", "Training", 550),
    ("Saltmeadow Repairs", "Maintenance", 650),
]
LARGE_VENDORS = [
    ("Gingerstone Packaging", "Materials", 1500),
    ("Hollowbrook Freight", "Shipping", 1900),
    ("Ironpetal Hardware", "Materials", 2400),
    ("Juniper Gate Staffing", "Contract labor", 3200),
    ("Kestrelwood Furniture", "Equipment", 4000),
    ("Oakthimble Electrical", "Maintenance", 5200),
    ("Pebblewick Machinery", "Equipment", 7500),
    ("Ravenbloom Marketing", "Marketing", 8800),
    ("Thistledown Software", "Software", 12000),
]
# Name, category, fixed subtotal, days between bills.
REGULAR_VENDORS = [
    ("Willowspark Cleaning", "Facilities", 450, 14),
    ("Umberfield Internet", "Utilities", 320, 30),
    ("Velvet Harbor Insurance", "Insurance", 780, 30),
    ("Yarrowgate Properties", "Rent", 6500, 30),
]
SMALL_INVOICES_PER_VENDOR = 52
LARGE_INVOICES_PER_VENDOR = 60

ORDER_COLUMNS = ["po_number", "vendor_name", "amount", "order_date"]
INVOICE_COLUMNS = [
    "record_id",
    "vendor_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "subtotal",
    "tax",
    "total",
    "po_number",
]
PAYMENT_COLUMNS = ["payment_id", "record_id", "payment_date", "amount"]
ANSWER_COLUMNS = ["record_id", "kind", "type", "related_record_id", "explanation"]


@dataclass(eq=False)
class DemoInvoice:
    vendor: str
    number: str
    day: date
    due: date
    subtotal: int  # cents
    tax: int
    total: int
    group: str  # "small", "large" or "regular"
    po: str = ""
    record_id: str = ""


@dataclass(eq=False)
class DemoOrder:
    number: str
    vendor: str
    amount: int  # cents
    day: date


@dataclass(eq=False)
class Answer:
    invoice: DemoInvoice
    kind: str  # "planted_error" or "look_alike"
    type: str
    explanation: str
    related: DemoInvoice | None = None


class DemoDataset:
    """Builds the dataset one stage at a time. Call build() to run every stage."""

    def __init__(self, seed=DEMO_SEED):
        self.random = random.Random(seed)
        self.invoices = []
        self.orders = {}  # PO number -> DemoOrder
        self.answers = []
        self.payments = []
        self.unreadable = {}  # record_id -> the column to break and its bad value
        self._used = set()  # invoices and POs that already have something planted

    def build(self):
        self._add_clean_invoices()

        self._plant_repeated_invoice_numbers()
        self._plant_possible_duplicates()
        self._plant_over_po()
        self._plant_no_valid_po()
        self._plant_total_mismatches()
        self._plant_unusual_amounts()

        self._add_large_but_valid_invoices()
        self._add_invoices_slightly_over_po()
        self._note_regular_bills()

        self._number_records()
        self._plant_unreadable_rows()
        self._add_payments()
        return self

    # Stage 1: clean data ---------------------------------------------------

    def _add_clean_invoices(self):
        for name, _, dollars in SMALL_VENDORS:
            self._add_varied_invoices(name, dollars, SMALL_INVOICES_PER_VENDOR, "small")
        for name, _, dollars in LARGE_VENDORS:
            invoices = self._add_varied_invoices(name, dollars, LARGE_INVOICES_PER_VENDOR, "large")
            # Each PO covers the vendor's next one, two or three invoices.
            while invoices:
                size = self.random.randint(1, 3)
                self._add_order(invoices[:size])
                invoices = invoices[size:]
        for name, _, dollars, days_apart in REGULAR_VENDORS:
            invoices = []
            day = FIRST_DAY
            while day <= LAST_DAY:
                invoices.append(self._add_invoice(name, len(invoices) + 1, day, dollars * 100, "regular"))
                day += timedelta(days=days_apart)
            if dollars >= 1000:
                self._add_order(invoices)

    def _add_varied_invoices(self, vendor, dollars, count, group):
        days_in_year = (LAST_DAY - FIRST_DAY).days
        days = sorted(self.random.randint(0, days_in_year) for _ in range(count))
        # sample() never repeats a value, so clean invoices never share an amount.
        subtotals = self.random.sample(range(dollars * 70, dollars * 130), count)
        return [
            self._add_invoice(vendor, position, FIRST_DAY + timedelta(days=day), subtotal, group)
            for position, (day, subtotal) in enumerate(zip(days, subtotals), start=1)
        ]

    def _add_invoice(self, vendor, position, day, subtotal, group):
        initials = "".join(word[0] for word in vendor.split())
        tax = calculate_tax(subtotal)
        invoice = DemoInvoice(
            vendor=vendor,
            number=f"{initials}-{1000 + position}",
            day=day,
            due=day + timedelta(days=30),
            subtotal=subtotal,
            tax=tax,
            total=subtotal + tax,
            group=group,
        )
        self.invoices.append(invoice)
        return invoice

    def _add_order(self, invoices):
        """Add a PO for exactly the amount these invoices bill."""
        order = DemoOrder(
            number=f"PO-{10001 + len(self.orders)}",
            vendor=invoices[0].vendor,
            amount=sum(invoice.total for invoice in invoices),
            day=invoices[0].day - timedelta(days=self.random.randint(5, 20)),
        )
        self.orders[order.number] = order
        for invoice in invoices:
            invoice.po = order.number

    # Stage 2: planted errors -----------------------------------------------

    def _pick(self, count, is_suitable):
        """Pick random invoices that have nothing planted on them or their PO."""
        choices = [
            invoice
            for invoice in self.invoices
            if invoice not in self._used and invoice.po not in self._used and is_suitable(invoice)
        ]
        picked = []
        while len(picked) < count:
            invoice = choices.pop(self.random.randrange(len(choices)))
            if invoice.po and invoice.po in self._used:
                continue  # an invoice picked a moment ago shares this PO
            self._used.add(invoice)
            if invoice.po:
                self._used.add(invoice.po)
            picked.append(invoice)
        return picked

    def _is_last_on_po(self, invoice):
        """True for the newest invoice on a PO. Earlier ones stay within the PO."""
        same_po = [other for other in self.invoices if other.po == invoice.po]
        return invoice.group == "large" and same_po[-1] is invoice

    def _pick_for_copying(self, count):
        """Pick half without a PO and half with one, leaving time for a later copy."""
        early_enough = LAST_DAY - timedelta(days=45)
        without_po = self._pick(count // 2, lambda i: i.group == "small" and i.day <= early_enough)
        with_po = self._pick(count - count // 2, lambda i: self._is_last_on_po(i) and i.day <= early_enough)
        return without_po + with_po

    def _add_copy(self, original, number, days_later):
        copy = DemoInvoice(
            vendor=original.vendor,
            number=number,
            day=original.day + timedelta(days=days_later),
            due=original.due + timedelta(days=days_later),
            subtotal=original.subtotal,
            tax=original.tax,
            total=original.total,
            group=original.group,
            po=original.po,
        )
        self.invoices.append(copy)
        self._used.add(copy)
        return copy

    def _answer(self, invoice, type, explanation, related=None, kind="planted_error"):
        self.answers.append(Answer(invoice, kind, type, explanation, related))

    def _note_copy_is_over_po(self, copy, original):
        """Billing twice on one PO also takes that PO over its amount."""
        if copy.po:
            self._answer(copy, "over_po", "The repeated bill takes the PO over its amount", original)

    def _plant_repeated_invoice_numbers(self):
        for original in self._pick_for_copying(PLANTED_ERRORS["repeated_invoice_number"]):
            copy = self._add_copy(original, original.number, self.random.randint(5, 40))
            self._answer(copy, "repeated_invoice_number", "Same vendor and invoice number as an earlier bill", original)
            self._note_copy_is_over_po(copy, original)

    def _plant_possible_duplicates(self):
        for original in self._pick_for_copying(PLANTED_ERRORS["possible_duplicate"]):
            copy = self._add_copy(original, f"{original.number}-B", self.random.randint(1, 10))
            self._answer(
                copy, "possible_duplicate", "Same vendor and amount within 14 days, with a different number", original
            )
            self._note_copy_is_over_po(copy, original)

    def _plant_over_po(self):
        for invoice in self._pick(PLANTED_ERRORS["over_po"], self._is_last_on_po):
            order = self.orders[invoice.po]
            percent_over = self.random.randint(5, 20)
            order.amount = order.amount * 100 // (100 + percent_over)
            self._answer(invoice, "over_po", f"The total billed is about {percent_over}% over the PO")

    def _plant_no_valid_po(self):
        picked = self._pick(PLANTED_ERRORS["no_valid_po"], self._is_last_on_po)
        for position, invoice in enumerate(picked):
            if position % 2 == 0:
                invoice.po = ""
                self._answer(invoice, "no_valid_po", "The invoice is $1,000 or more and has no PO number")
            else:
                invoice.po = f"PO-{90001 + position}"
                self._answer(invoice, "no_valid_po", "The PO number does not exist")

    def _plant_total_mismatches(self):
        picked = self._pick(PLANTED_ERRORS["total_mismatch"], lambda i: i.group == "small")
        for invoice in picked:
            difference = self.random.randint(100, 1500)
            invoice.total += difference
            self._answer(
                invoice, "total_mismatch", f"The total is ${format_cents(difference)} more than subtotal plus tax"
            )

    def _is_low_cost_with_history(self, invoice):
        """True for vendors that usually bill under $200, once 10 invoices exist."""
        low_cost = {name for name, _, dollars in SMALL_VENDORS if dollars < 200}
        return invoice.vendor in low_cost and int(invoice.number.split("-")[1]) > 1010

    def _multiply_amount(self, invoice, times):
        typical = {name: dollars * 100 for name, _, dollars in SMALL_VENDORS}[invoice.vendor]
        invoice.subtotal = int(typical * times)
        invoice.tax = calculate_tax(invoice.subtotal)
        invoice.total = invoice.subtotal + invoice.tax

    def _plant_unusual_amounts(self):
        for invoice in self._pick(PLANTED_ERRORS["unusual_amount"], self._is_low_cost_with_history):
            times = self.random.uniform(4.2, 5.5)
            self._multiply_amount(invoice, times)
            self._answer(invoice, "unusual_amount", f"About {times:.1f} times this vendor's typical bill, with no PO")

    # Stage 3: innocent look-alikes -----------------------------------------

    def _add_large_but_valid_invoices(self):
        for invoice in self._pick(LARGE_BUT_VALID, self._is_low_cost_with_history):
            self._multiply_amount(invoice, self.random.uniform(8, 12))
            self._add_order([invoice])
            self._answer(
                invoice, "unusual_amount", "Much larger than usual, but a PO approves this amount", kind="look_alike"
            )

    def _add_invoices_slightly_over_po(self):
        for invoice in self._pick(SLIGHTLY_OVER_PO, self._is_last_on_po):
            order = self.orders[invoice.po]
            order.amount = order.amount * 100 // 101
            self._answer(invoice, "over_po", "About 1% over the PO, inside the 2% allowance", kind="look_alike")

    def _note_regular_bills(self):
        """The cleaning vendor bills the same amount every 14 days, which is normal."""
        cleaning = [invoice for invoice in self.invoices if invoice.vendor == REGULAR_VENDORS[0][0]]
        for previous, invoice in zip(cleaning, cleaning[1:]):
            self._answer(
                invoice, "possible_duplicate", "A regular bill for the same amount every 14 days", previous, "look_alike"
            )

    # Stage 4: finishing ----------------------------------------------------

    def _number_records(self):
        """Sort by date before numbering, so an ID gives no hint about planted errors."""
        self.invoices.sort(key=lambda invoice: (invoice.day, invoice.vendor, invoice.number))
        for position, invoice in enumerate(self.invoices, start=1):
            invoice.record_id = f"BILL-{position:05d}"

    def _plant_unreadable_rows(self):
        problems = [
            ("invoice_number", "", "The invoice number is blank"),
            ("invoice_date", "2025-02-30", "The invoice date does not exist"),
            ("due_date", "", "The due date is blank"),
            ("subtotal", "abc", "The subtotal is not a number"),
            ("total", "", "The total is blank"),
            ("vendor_name", "Unlisted Vendor Demo", "The vendor is not on the vendor list"),
        ]
        picked = self._pick(PLANTED_ERRORS["unreadable_row"], lambda i: i.group == "small")
        for invoice, (column, bad_value, explanation) in zip(picked, problems):
            self.unreadable[invoice.record_id] = (column, bad_value)
            self._answer(invoice, "unreadable_row", explanation)

    def _add_payments(self):
        """Pay most invoices due by year end, whether or not they have an error."""
        for invoice in self.invoices:
            readable = invoice.record_id not in self.unreadable
            if readable and invoice.due <= LAST_DAY and self.random.random() < 0.92:
                paid_on = invoice.due - timedelta(days=self.random.randint(0, 5))
                self.payments.append((f"PAY-{len(self.payments) + 1:05d}", invoice, paid_on))

    # Writing files ---------------------------------------------------------

    def write(self, folder=DEMO_FOLDER):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)

        vendors = [vendor[:2] for vendor in SMALL_VENDORS + LARGE_VENDORS + REGULAR_VENDORS]
        write_csv(folder / "vendors.csv", ["name", "category"], vendors)
        write_csv(
            folder / "purchase_orders.csv",
            ORDER_COLUMNS,
            [(order.number, order.vendor, format_cents(order.amount), order.day) for order in self.orders.values()],
        )
        write_csv(folder / "invoices.csv", INVOICE_COLUMNS, [self._invoice_row(i) for i in self.invoices])
        write_csv(
            folder / "payments.csv",
            PAYMENT_COLUMNS,
            [(number, invoice.record_id, day, format_cents(invoice.total)) for number, invoice, day in self.payments],
        )
        answers = sorted(self.answers, key=lambda answer: (answer.kind, answer.type, answer.invoice.record_id))
        write_csv(
            folder / "answer_key.csv",
            ANSWER_COLUMNS,
            [
                (a.invoice.record_id, a.kind, a.type, a.related.record_id if a.related else "", a.explanation)
                for a in answers
            ],
        )

    def _invoice_row(self, invoice):
        row = {
            "record_id": invoice.record_id,
            "vendor_name": invoice.vendor,
            "invoice_number": invoice.number,
            "invoice_date": invoice.day,
            "due_date": invoice.due,
            "subtotal": format_cents(invoice.subtotal),
            "tax": format_cents(invoice.tax),
            "total": format_cents(invoice.total),
            "po_number": invoice.po,
        }
        if invoice.record_id in self.unreadable:
            column, bad_value = self.unreadable[invoice.record_id]
            row[column] = bad_value
        return [row[column] for column in INVOICE_COLUMNS]


def calculate_tax(subtotal):
    """Tax in whole cents, rounded to the nearest cent."""
    return (subtotal * TAX_PERCENT + 50) // 100


def format_cents(cents):
    """Turn 12550 into "125.50"."""
    return f"{cents // 100}.{cents % 100:02d}"


def write_csv(path, columns, rows):
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)


def main():
    dataset = DemoDataset().build()
    dataset.write()
    print(f"Created {len(dataset.invoices):,} synthetic invoices in {DEMO_FOLDER}")
    print("Planted errors:")
    for error_type, count in PLANTED_ERRORS.items():
        print(f"  {error_type}: {count}")


if __name__ == "__main__":
    main()
