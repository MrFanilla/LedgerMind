"""Risk Agent: six fixed rules that flag invoices for a person to review.

Each rule returns a sentence of evidence when it applies, or None when it does
not. The rules are deliberately simple. The Skeptic Agent checks their work next.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from ledgermind.ledger import SavedInvoice, dollars, plain_number
from ledgermind.settings import (
    DUPLICATE_WINDOW_DAYS,
    PO_ALLOWANCE_PERCENT,
    PO_REQUIRED_FROM_CENTS,
    UNUSUAL_MIN_HISTORY,
    UNUSUAL_TIMES_MEDIAN,
)


@dataclass
class Flag:
    invoice: SavedInvoice
    rule: str
    evidence: str
    severity: str
    confidence: str
    recommended_action: str


def repeated_invoice_number(ledger, invoice):
    number = plain_number(invoice.number)
    for other in ledger.earlier_from_vendor(invoice):
        if plain_number(other.number) == number:
            return (
                f"{invoice.vendor} already billed invoice number {other.number} on {other.day} "
                f"for {dollars(other.total_cents)}. This bill is dated {invoice.day}."
            )
    return None


def find_possible_original(ledger, invoice):
    """The most recent earlier bill with the same vendor and amount but another number."""
    for other in reversed(ledger.earlier_from_vendor(invoice)):
        same_amount = other.total_cents == invoice.total_cents
        close_in_time = abs((invoice.day - other.day).days) <= DUPLICATE_WINDOW_DAYS
        if same_amount and close_in_time and plain_number(other.number) != plain_number(invoice.number):
            return other
    return None


def possible_duplicate(ledger, invoice):
    other = find_possible_original(ledger, invoice)
    if other is None:
        return None
    days = abs((invoice.day - other.day).days)
    return (
        f"Same vendor and amount as invoice {other.number}, dated {days} days apart "
        f"({other.day} and {invoice.day}), with a different invoice number."
    )


def over_po(ledger, invoice):
    order = ledger.valid_order(invoice)
    if order is None:
        return None
    billed = ledger.billed_up_to(order, invoice)
    if billed <= order.limit_cents:
        return None
    return (
        f"{order.po_number} approves {dollars(order.amount_cents)}, but {dollars(billed)} has been billed. "
        f"That is {dollars(billed - order.amount_cents)} over, beyond the {PO_ALLOWANCE_PERCENT}% allowance."
    )


def no_valid_po(ledger, invoice):
    if invoice.total_cents < PO_REQUIRED_FROM_CENTS or ledger.valid_order(invoice):
        return None
    amount = f"This {dollars(invoice.total_cents)} invoice"
    if not invoice.po_number:
        return f"{amount} has no PO number. One is required from {dollars(PO_REQUIRED_FROM_CENTS)}."
    if invoice.po_number in ledger.orders:
        return f"{amount} uses {invoice.po_number}, which belongs to a different vendor."
    return f"{amount} uses {invoice.po_number}, which does not exist."


def total_mismatch(ledger, invoice):
    expected = invoice.subtotal_cents + invoice.tax_cents
    if invoice.total_cents == expected:
        return None
    return (
        f"Subtotal {dollars(invoice.subtotal_cents)} plus tax {dollars(invoice.tax_cents)} is {dollars(expected)}, "
        f"but the invoice total is {dollars(invoice.total_cents)}."
    )


def unusual_amount(ledger, invoice):
    history = [other.total_cents for other in ledger.earlier_from_vendor(invoice)]
    if len(history) < UNUSUAL_MIN_HISTORY:
        return None
    typical = int(median(history))
    if invoice.total_cents <= UNUSUAL_TIMES_MEDIAN * typical:
        return None
    return (
        f"{dollars(invoice.total_cents)} is {invoice.total_cents / typical:.1f} times this vendor's "
        f"typical invoice of {dollars(typical)}, based on {len(history)} earlier invoices."
    )


# Rule -> (check, name on the page, severity, starting confidence, recommended action)
RULES = {
    "repeated_invoice_number": (
        repeated_invoice_number, "Repeated invoice number", "High", "High", "Hold and compare both invoices."
    ),
    "over_po": (over_po, "Over PO", "High", "High", "Hold and check with the PO owner."),
    "possible_duplicate": (
        possible_duplicate, "Possible duplicate", "Medium", "Medium", "Ask the vendor whether both bills are valid."
    ),
    "no_valid_po": (no_valid_po, "No valid PO", "Medium", "High", "Request a valid PO before going further."),
    "total_mismatch": (total_mismatch, "Total mismatch", "Medium", "High", "Request a corrected invoice."),
    "unusual_amount": (unusual_amount, "Unusual amount", "Low", "Medium", "Review the supporting documents."),
}


def find_flags(ledger):
    """Run every rule on every invoice in the import being reviewed."""
    flags = []
    for invoice in ledger.invoices_to_review():
        for rule, (check, _, severity, confidence, action) in RULES.items():
            evidence = check(ledger, invoice)
            if evidence:
                flags.append(Flag(invoice, rule, evidence, severity, confidence, action))
    return flags
