"""The boundary between outside data and LedgerMind.

Every data source returns the same records, defined here. The rest of the app
only sees these records, so it does not know or care where the data came from.

Money is always whole cents, and dates are always YYYY-MM-DD text.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class SourceError(Exception):
    """The source as a whole cannot be read, such as a file with no total column."""


@dataclass
class Vendor:
    name: str
    category: str


@dataclass
class PurchaseOrder:
    po_number: str
    vendor_name: str
    amount_cents: int
    order_date: str


@dataclass
class Invoice:
    source_id: str  # the invoice's unique ID in the place it came from
    vendor_name: str
    invoice_number: str
    invoice_date: str
    due_date: str
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    po_number: str | None = None


@dataclass
class Payment:
    """A past payment. LedgerMind only reads payments and never makes one."""

    source_id: str
    invoice_source_id: str  # the source_id of the invoice that was paid
    payment_date: str
    amount_cents: int


@dataclass
class RejectedRecord:
    """A record that could not be used, with a reason a person can act on."""

    record_type: str
    source_id: str
    raw_text: str
    reason: str
    agent: str = "Intake"  # the agent that set it aside


@dataclass
class SourceData:
    """Everything one source provides. A source leaves out what it does not have."""

    fingerprint: str  # changes whenever the contents change
    invoices: list[Invoice]
    vendors: list[Vendor] = field(default_factory=list)
    purchase_orders: list[PurchaseOrder] = field(default_factory=list)
    payments: list[Payment] = field(default_factory=list)
    rejected: list[RejectedRecord] = field(default_factory=list)


class DataSource(ABC):
    """What every data source must provide."""

    source_type: str  # a short label, such as "csv"
    source_name: str  # a name people recognise, such as the file name

    @abstractmethod
    def read(self) -> SourceData:
        """Read the outside data and return it as LedgerMind records."""
