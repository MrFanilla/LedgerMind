"""Skeptic Agent: goes back to the data and argues against each flag.

For every flag it looks for one innocent explanation the rule did not consider.
It then keeps the flag, lowers its confidence, or removes it, and always says why.
A removed flag is still saved and shown, so a person can overrule the Skeptic.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from ledgermind.ledger import dollars, plain_number
from ledgermind.risk import find_possible_original
from ledgermind.settings import (
    REGULAR_BILL_MIN_COUNT,
    REGULAR_BILL_TOLERANCE_DAYS,
    ROUNDING_CENTS,
    SHORT_HISTORY,
    SMALL_PO_EXCESS_CENTS,
)


@dataclass
class Verdict:
    result: str  # "Kept", "Lowered" or "Removed"
    confidence: str  # confidence after the check
    reason: str


def kept(flag, reason):
    return Verdict("Kept", flag.confidence, reason)


def lowered(confidence, reason):
    return Verdict("Lowered", confidence, reason)


def removed(flag, reason):
    return Verdict("Removed", flag.confidence, reason)


def check_repeated_number(ledger, flag):
    """Is it really the same bill, or a reused number on a different bill?"""
    number = plain_number(flag.invoice.number)
    same_number = [i for i in ledger.earlier_from_vendor(flag.invoice) if plain_number(i.number) == number]
    if any(other.total_cents == flag.invoice.total_cents for other in same_number):
        return kept(flag, "The amounts match exactly too, so this looks like the same bill sent twice.")
    return lowered("Medium", "The amounts differ, so this could be a corrected bill or a reused number.")


def check_possible_duplicate(ledger, flag):
    """Is this a regular bill, or two separate orders for the same amount?"""
    invoice = flag.invoice
    same_amount = sorted(
        (i for i in ledger.from_vendor(invoice.vendor) if i.total_cents == invoice.total_cents),
        key=lambda i: i.day,
    )
    gaps = [(later.day - earlier.day).days for earlier, later in zip(same_amount, same_amount[1:])]
    if len(same_amount) >= REGULAR_BILL_MIN_COUNT:
        usual_gap = int(median(gaps))
        position = same_amount.index(invoice)
        gap_before = gaps[position - 1] if position > 0 else None
        on_schedule = gap_before is not None and abs(gap_before - usual_gap) <= REGULAR_BILL_TOLERANCE_DAYS
        if usual_gap > REGULAR_BILL_TOLERANCE_DAYS and on_schedule:
            return removed(
                flag,
                f"This vendor has billed this amount {len(same_amount)} times, usually {usual_gap} days apart. "
                "This bill arrived on schedule.",
            )

    original = find_possible_original(ledger, invoice)
    order, original_order = ledger.valid_order(invoice), ledger.valid_order(original)
    if order and original_order and order is not original_order:
        return lowered(
            "Low", f"Each bill has its own valid PO ({original_order.po_number} and {order.po_number}), so both may be real."
        )
    return kept(flag, "No regular billing schedule or separate POs explain the match.")


def check_over_po(ledger, flag):
    """Is the amount over the PO big enough to matter?"""
    order = ledger.valid_order(flag.invoice)
    excess = ledger.billed_up_to(order, flag.invoice) - order.amount_cents
    if excess < SMALL_PO_EXCESS_CENTS:
        return lowered("Medium", f"The PO is only {dollars(excess)} over, which could be shipping or a small change.")
    before = ledger.billed_up_to(order, flag.invoice) - flag.invoice.total_cents
    if before <= order.limit_cents:
        return kept(flag, "Added up again: the PO was within its limit until this invoice.")
    return kept(flag, "Added up again: the PO was already over its limit before this invoice.")


def check_no_valid_po(ledger, flag):
    """Does an open PO fit this invoice, which would suggest a paperwork slip?"""
    invoice = flag.invoice
    for order in ledger.orders_for_vendor(invoice.vendor):
        unbilled = order.amount_cents - ledger.billed_on(order)
        if order.day <= invoice.day and unbilled == invoice.total_cents:
            return lowered(
                "Medium",
                f"{order.po_number} has exactly {dollars(unbilled)} left to bill, so the PO number may just be "
                "missing or mistyped.",
            )
    return kept(flag, "No open PO for this vendor has a matching amount left to bill.")


def check_total_mismatch(ledger, flag):
    """Is the difference only rounding?"""
    invoice = flag.invoice
    difference = abs(invoice.total_cents - invoice.subtotal_cents - invoice.tax_cents)
    if difference <= ROUNDING_CENTS:
        return removed(flag, f"The difference is only {dollars(difference)}, which is normal rounding.")
    return kept(flag, f"The {dollars(difference)} difference is too large to be rounding.")


def check_unusual_amount(ledger, flag):
    """Did someone approve this amount, and is there enough history to call it unusual?"""
    order = ledger.valid_order(flag.invoice)
    if order and ledger.billed_up_to(order, flag.invoice) <= order.limit_cents:
        return removed(flag, f"{order.po_number} approves {dollars(order.amount_cents)}, which covers this invoice.")
    history = len(ledger.earlier_from_vendor(flag.invoice))
    if history < SHORT_HISTORY:
        return lowered("Low", f"Only {history} earlier invoices exist, so the typical amount is uncertain.")
    return kept(flag, "No PO covers this amount, and the vendor has enough history to compare.")


CHECKS = {
    "repeated_invoice_number": check_repeated_number,
    "possible_duplicate": check_possible_duplicate,
    "over_po": check_over_po,
    "no_valid_po": check_no_valid_po,
    "total_mismatch": check_total_mismatch,
    "unusual_amount": check_unusual_amount,
}


def recheck(ledger, flag):
    return CHECKS[flag.rule](ledger, flag)
