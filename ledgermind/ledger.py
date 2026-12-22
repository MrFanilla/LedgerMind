"""Read-only view of the saved invoices, used by the Risk and Skeptic agents."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from ledgermind.settings import PO_ALLOWANCE_PERCENT


@dataclass(eq=False)
class SavedInvoice:
    invoice_id: int
    import_id: int
    vendor: str
    number: str
    day: date
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    po_number: str | None


@dataclass(eq=False)
class SavedOrder:
    po_number: str
    vendor: str
    amount_cents: int
    day: date

    @property
    def limit_cents(self):
        """The most that can be billed before the Over PO rule flags it."""
        return self.amount_cents * (100 + PO_ALLOWANCE_PERCENT) // 100


class Ledger:
    """All invoices up to one import, in the order they were received.

    Earlier imports are included as history. That is how an uploaded invoice can
    be recognised as a copy of one that was already in the database.
    """

    def __init__(self, connection, import_id):
        self.import_id = import_id
        self.orders = {
            row["po_number"]: SavedOrder(
                row["po_number"], row["name"], row["amount_cents"], date.fromisoformat(row["order_date"])
            )
            for row in connection.execute(
                """
                SELECT po_number, name, amount_cents, order_date
                FROM purchase_orders JOIN vendors USING (vendor_id)
                """
            )
        }
        self.invoices = [
            SavedInvoice(
                invoice_id=row["invoice_id"],
                import_id=row["import_id"],
                vendor=row["name"],
                number=row["invoice_number"],
                day=date.fromisoformat(row["invoice_date"]),
                subtotal_cents=row["subtotal_cents"],
                tax_cents=row["tax_cents"],
                total_cents=row["total_cents"],
                po_number=row["po_number"],
            )
            for row in connection.execute(
                """
                SELECT invoices.*, vendors.name
                FROM invoices JOIN vendors USING (vendor_id)
                WHERE import_id <= ?
                ORDER BY import_id, invoice_date, invoice_id
                """,
                (import_id,),
            )
        ]
        self._position = {invoice: position for position, invoice in enumerate(self.invoices)}
        self._by_vendor = defaultdict(list)
        self._by_order = defaultdict(list)
        for invoice in self.invoices:
            self._by_vendor[invoice.vendor].append(invoice)
            order = self.valid_order(invoice)
            if order:
                self._by_order[order.po_number].append(invoice)

    def invoices_to_review(self):
        """Only the newest import is reviewed. Older ones are history."""
        return [invoice for invoice in self.invoices if invoice.import_id == self.import_id]

    def valid_order(self, invoice):
        """The invoice's PO, if it exists and belongs to the same vendor."""
        order = self.orders.get(invoice.po_number)
        return order if order and order.vendor == invoice.vendor else None

    def from_vendor(self, vendor):
        return self._by_vendor[vendor]

    def earlier_from_vendor(self, invoice):
        position = self._position[invoice]
        return [other for other in self._by_vendor[invoice.vendor] if self._position[other] < position]

    def orders_for_vendor(self, vendor):
        return [order for order in self.orders.values() if order.vendor == vendor]

    def billed_on(self, order):
        """Everything billed on a PO."""
        return sum(invoice.total_cents for invoice in self._by_order[order.po_number])

    def billed_up_to(self, order, invoice):
        """Everything billed on a PO up to and including this invoice."""
        position = self._position[invoice]
        return sum(
            other.total_cents for other in self._by_order[order.po_number] if self._position[other] <= position
        )


def dollars(cents):
    """Turn 1255050 into "$12,550.50"."""
    return f"${cents // 100:,}.{cents % 100:02d}"


def plain_number(text):
    """Compare numbers by letters and digits only, so "INV-001" matches "inv 001"."""
    return "".join(character for character in (text or "").casefold() if character.isalnum())
