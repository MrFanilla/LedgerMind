"""Every limit the rules and the Skeptic use, in one place.

These were chosen before accuracy was measured. Do not change one just to make
the accuracy report look better.
"""

# Risk Agent
DUPLICATE_WINDOW_DAYS = 14
PO_ALLOWANCE_PERCENT = 2
PO_REQUIRED_FROM_CENTS = 1_000_00
UNUSUAL_TIMES_MEDIAN = 3
UNUSUAL_MIN_HISTORY = 5

# Skeptic Agent
ROUNDING_CENTS = 5  # a total this close to subtotal plus tax is a rounding difference
SMALL_PO_EXCESS_CENTS = 50_00
REGULAR_BILL_MIN_COUNT = 4  # bills needed before a repeating schedule is believed
REGULAR_BILL_TOLERANCE_DAYS = 2
SHORT_HISTORY = 10  # below this many earlier invoices, "typical" is a weak claim
