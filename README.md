# LedgerMind

**Multi-agent accounts payable & business analytics copilot**

LedgerMind reviews invoice batches, builds spend analytics, flags duplicate and unusual bills, challenges weak findings, and drafts an audit-ready memo, with a human approving every recommendation.

Built by Cole Helgeson as a portfolio project combining Accounts Payable experience, business analytics, SQL, dashboards, and AI workflow design.

**All data is synthetic.** Do not load real employer, client or school data. LedgerMind never pays or sends anything.

## Why I built this

I work in accounts payable, so I know how much of the job is checking: does this invoice match its purchase order, does the total add up, and have we seen this bill before? Those checks matter, but doing them by hand is slow, and it is easy to miss something in a large batch.

I built LedgerMind to see how much of that first pass could be automated without taking the decision away from a person. I wanted every flag to show its evidence, so a reviewer can agree or disagree with it instead of just trusting the software. I also wanted a step that argues against the flags, because too many false alarms would waste the time the tool is meant to save.

I am a Business Administration student working toward a business or data analyst role. This project let me combine what I know about accounts payable with SQL, Python, testing and dashboard design. I built it with help from Claude, an AI coding assistant, and used only synthetic data.

## Run it

**See the demo:** open `index.html` in a browser and click **Run demo dataset**. Nothing needs to be installed. Decisions you make this way are not saved after you close the page.

**Use the full app:** this saves your decisions and lets you upload a CSV. Run this in Terminal, then use the page it opens:

```bash
bash ~/LedgerMind/start.command
```

If the project is somewhere else, change the path to match. You can also double-click `start.command` in Finder. If macOS blocks it, use the Terminal command. It needs Python 3.9 or newer and nothing else. Leave the window open while you work, and press Control+C to stop.

To try it, upload `data/sample_upload.csv`. It should show 5 exceptions, 2 removed flags and 2 rows set aside.

### CSV format

- The file needs these columns: `vendor_name`, `invoice_number`, `invoice_date`, `due_date`, `subtotal`, `tax`, `total`, `po_number`.
- Write dates as `2025-03-31` and amounts as `125.50`, without `$` or commas.
- Vendors must be on the demo vendor list (`data/demo/vendors.csv`). Rows with other vendors are set aside.
- Each upload is checked against the demo data and your earlier uploads. Uploading the same file again shows its results again.
- If rows are set aside, put only the corrected rows in a new file. Otherwise the good rows will be flagged as duplicates of themselves.
- To clear your uploads and decisions, stop the server and delete `data/ledgermind.db`.

## What it does

The agents are plain Python steps that follow written rules. They are not AI models, so the same data always gives the same answer.

1. **Intake Agent** checks fields, dates and amounts, and sets aside rows it cannot read.
2. **Data Agent** matches invoices to known vendors and purchase orders (POs).
3. **Risk Agent** runs six rules on every invoice.
4. **Skeptic Agent** re-checks each flag and can keep it, lower its confidence or remove it.
5. **Report Agent** adds up the totals in SQL and prepares the summary.
6. **Human Review** is you. You decide on each recommendation, and nothing is paid or sent.

On the page, each flag shows the Skeptic's reason under its evidence. To see what the Skeptic removed, choose **Removed flags** in the severity filter. You can still approve one of them.

## Your decisions

- **Approve** means you agree with the recommended action.
- **Reject** means you dismiss the flag.
- **Edit** lets you write a different action.

None of these approves a payment.

When you use `start.command`, each decision is saved in a SQLite database on your computer (`data/ledgermind.db`). To see your decisions again, run the demo or upload the same CSV again. If you change your mind, the page shows the newest decision and the database keeps the older ones. If a rule change alters a flag's evidence, that flag needs a new decision.

**Export memo** lists every decision and how many flags are still waiting.

## Rules and confidence

**Severity** is how much the problem could matter. **Confidence** is how strong the evidence is. Confidence is a label set by the rules below, not a measured probability.

- **High:** the records show the problem directly, such as a total that does not add up.
- **Medium:** the pattern is suspicious, but there could be a normal explanation.
- **Low:** the Skeptic found a likely explanation, or there is too little history to judge.

| Rule | Flags when | Severity | Starts at | What the Skeptic checks |
| --- | --- | --- | --- | --- |
| Repeated invoice number | The vendor already used this invoice number | High | High | If the amounts differ, lowers to Medium |
| Over PO | Total billed is more than 2% over the PO | High | High | If it is under $50 over, lowers to Medium |
| Possible duplicate | Same vendor and amount within 14 days, different number | Medium | Medium | If it is a regular bill that arrived on schedule, removes it. If each bill has its own PO, lowers to Low |
| No valid PO | $1,000 or more with a missing, unknown or wrong-vendor PO | Medium | High | If an open PO has exactly this amount left, lowers to Medium |
| Total mismatch | Subtotal plus tax does not equal the total | Medium | High | If the difference is 5 cents or less, removes it as rounding |
| Unusual amount | More than 3 times the vendor's typical (median) bill, with 5 or more earlier bills | Low | Medium | If a PO approves the amount, removes it. If there are fewer than 10 earlier bills, lowers to Low |

A bill counts as regular when the vendor has billed the same amount at least 4 times at a steady interval, give or take 2 days.

Every limit is in `ledgermind/settings.py`.

## Accuracy

These figures come from the tests, and a test fails if this section is out of date. The rules were not changed after they were measured.

**Read them with care.** The generator and the rules were written together, so the rules know what kinds of errors to expect. A perfect score here shows that the code does what it says. It does not show how LedgerMind would do on real invoices.

- **Caught** and **Missed** count planted errors after the Skeptic has finished.
- **False alarms** are flags on invoices with no planted error of that type.

### Demo dataset

| Rule | Planted | Caught | Missed | False alarms from rules | False alarms after Skeptic |
| --- | --- | --- | --- | --- | --- |
| Repeated invoice number | 12 | 12 | 0 | 0 | 0 |
| Over PO | 24 | 24 | 0 | 0 | 0 |
| Possible duplicate | 12 | 12 | 0 | 26 | 0 |
| No valid PO | 12 | 12 | 0 | 0 | 0 |
| Total mismatch | 12 | 12 | 0 | 0 | 0 |
| Unusual amount | 12 | 12 | 0 | 5 | 0 |
| **Total** | 84 | 84 | 0 | 31 | 0 |

### Five new datasets, added together

| Rule | Planted | Caught | Missed | False alarms from rules | False alarms after Skeptic |
| --- | --- | --- | --- | --- | --- |
| Repeated invoice number | 60 | 60 | 0 | 0 | 0 |
| Over PO | 120 | 120 | 0 | 0 | 0 |
| Possible duplicate | 60 | 60 | 0 | 130 | 0 |
| No valid PO | 60 | 60 | 0 | 0 | 0 |
| Total mismatch | 60 | 60 | 0 | 0 | 0 |
| Unusual amount | 60 | 60 | 0 | 25 | 0 |
| **Total** | 420 | 420 | 0 | 155 | 0 |

### Hard cases

| Hard case | Should it be flagged? | Cases | Flagged |
| --- | --- | --- | --- |
| Same amount, new number, 20 to 40 days later | Yes | 6 | 0 |
| Copy with a new number and an amount changed by up to $5 | Yes | 6 | 0 |
| 2 to 2.8 times the vendor's typical amount, no PO | Yes | 6 | 0 |
| No PO, billed at $950 to $999 to stay under $1,000 | Yes | 6 | 0 |
| Two real orders for the same amount, each with its own PO | No | 6 | 6 (6 Low confidence) |
| A vendor reuses an old number on a different, valid bill | No | 6 | 6 (6 Medium confidence) |

The hard cases sit outside the rules on purpose. LedgerMind misses all 24 of the hard errors and raises 12 false alarms on valid bills, though the Skeptic lowers its confidence in all 12. Tightening a limit would catch more errors but cause more false alarms.

The six unreadable rows planted in the demo data are Intake's job, so they are not in these tables. All six are set aside.

## Demo dataset

There are 1,150 made-up invoices from 23 made-up vendors, all dated 2025. `ledgermind/generate_demo.py` plants the errors, and the same seed always makes the same files. Half of the 24 copied bills also take a PO over its amount, which is why there are 24 over-PO errors instead of 12.

The data also includes innocent look-alikes, such as a cleaning bill for the same amount every 14 days.

`data/demo/answer_key.csv` lists every planted error. Only tests may use answer keys. The app must never read them.

## Architecture

```text
Demo files ──> DemoSource ─┐
CSV upload ──> CsvSource  ─┼─> SourceData ─> SQLite ─> Risk ─> Skeptic ─> Report ─> page
QuickBooks ──> (future)   ─┘
```

Python and SQL do every check and calculation. The page only displays results, which reach it in two ways:

- **Opened directly:** `index.html` shows demo results saved in `demo-results.js`, so it works without a server.
- **Started with `start.command`:** a small server on your own computer runs the same code, returns the results and saves your decisions. It accepts connections only from that computer.

```text
index.html, styles.css, app.js   the page
memo.js                          writes the memo text
demo-results.js                  saved demo results (made by export_demo.py)
start.command                    starts the full app
data/                            demo files, answer key and a sample upload
sql/schema.sql                   database tables
ledgermind/
  sources/                       turns each kind of data into the same records
  load.py                        saves those records (Intake and Data)
  settings.py                    every limit, in one place
  ledger.py                      looks up saved invoices and POs
  risk.py                        the six rules
  skeptic.py                     one check for each rule
  report.py                      totals in SQL
  pipeline.py                    runs the agents in order
  review.py                      loads a source and runs the agents on it
  decisions.py                   saves human decisions
  server.py                      the local server
  export_demo.py                 saves the demo results for the page
  generate_demo.py               makes the synthetic data
tests/                           automated tests and the accuracy report
```

## Run the tests

The tests need Python 3.10 or newer.

```bash
cd ~/LedgerMind
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest
```

The accuracy tables print at the end. Two tests check the memo text and need [Node.js](https://nodejs.org). Without it, they are skipped.

After changing a rule, run these two commands, then paste the new tables into this README:

```bash
python -m ledgermind.export_demo
python -m tests.accuracy
```

## Limitations

- **It has only been tested on synthetic data.** Its accuracy on real invoices is unknown.
- **The rules have blind spots.** The hard cases above show errors it misses completely.
- **It does not learn.** The rules are fixed, and rejecting a flag does not change them.
- **It is built for one person.** There are no logins, so every decision is saved under "Local user".
- **It reads one CSV layout.** It cannot read PDFs or scanned invoices, and new vendors must be added in the code.
- **It does not connect to any accounting system.** The QuickBooks section below is a plan.

## QuickBooks roadmap

QuickBooks is **not implemented**. Adding it should mean one new file, `ledgermind/sources/quickbooks_source.py`, with a class that has `source_type`, `source_name` and `read()`. A test proves that a made-up API source already loads this way with no change to the loader. The records it must return are defined in `ledgermind/sources/base.py`.

This is the planned mapping. Check the field names against Intuit's API reference before building it.

| QuickBooks | LedgerMind | Notes |
| --- | --- | --- |
| Vendor `DisplayName` | `Vendor.name` | Choose a default category |
| Bill `Id` | `Invoice.source_id` | |
| Bill `VendorRef` | `Invoice.vendor_name` | Look up the vendor's display name |
| Bill `DocNumber` | `Invoice.invoice_number` | Can be blank, so reject with a reason |
| Bill `TxnDate`, `DueDate` | `Invoice.invoice_date`, `due_date` | |
| Bill `TotalAmt` | `Invoice.total_cents` | Convert to whole cents |
| Bill tax details | `Invoice.tax_cents`, `subtotal_cents` | Confirm how tax is reported |
| Bill `LinkedTxn` | `Invoice.po_number` | Look up the linked purchase order's number |
| BillPayment | `Payment` | One record for each bill it pays |

Rules for that future source:

- Connect through Intuit OAuth, starting with the QuickBooks sandbox (test) company and its sample data.
- Read only at first. Add write actions only behind explicit human approval.
- Keep keys and tokens in environment variables, never in the code or in Git.
- Complete Intuit's app assessment before any production access.

In QuickBooks, **Invoices** are money customers owe the business, while **Bills** are money the business owes vendors. LedgerMind focuses on Bills.

## Guardrails

- Synthetic data only in the demo
- No real employer/client/school data
- Deterministic calculations in code/SQL
- Evidence, severity, confidence, and recommended action for every exception
- Nothing is ever paid or sent
- Flagged value is review exposure, not confirmed savings
- Human approval required before payment or external action
