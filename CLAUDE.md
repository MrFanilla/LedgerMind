# LedgerMind

## What this is
LedgerMind is a portfolio project: a multi-agent accounts payable and business analytics copilot. A user uploads synthetic invoices or uses demo data; specialized agents validate, clean, analyze, flag exceptions, challenge weak findings, and draft a report for human approval.

## Owner context
- Built by Cole Helgeson, a Business Administration student.
- This project must be explainable in an interview. Favor clear code and clear business logic over clever complexity.

## Hard rules
- Use synthetic data only. Never request, store, or process real employer/client/school data.
- Nothing auto-pays, auto-sends email, or makes a final decision. Human approval is required.
- Core calculations must be deterministic in code/SQL. Do not assume free Claude API access from a Claude Pro subscription.
- Every exception needs evidence, severity, confidence, and a recommended action.
- Confidence is High, Medium or Low, set by written rules. Never show it as a percentage.
- The Skeptic may remove a weak flag, but the flag and the reason must stay saved and visible, and a person can overrule it.
- Never invent metrics. Accuracy, false positives, and time saved must come from tests or be labeled as estimates. Do not tune rules or tests to improve a score. Report misses and false alarms.
- Only tests may read an answer key. The app must never use one.
- Keep secrets out of the repo. API keys and OAuth tokens, if added later, go in environment variables only.

## Agent workflow
Intake Agent → Data Agent → Risk Agent → Skeptic Agent → Report Agent → Human Review

Each agent must produce structured output that the next agent can read, plus a short human-readable handoff note for the visible timeline.

## Architecture
- Python and SQL do every check and calculation. `app.js` only displays results. Never add detection or totals to it.
- The demo must run by opening `index.html` with no server. It reads `demo-results.js`, which `python -m ledgermind.export_demo` creates. Run that after changing a rule or the results format.
- CSV upload and saved decisions need the local server, started with `start.command`. The page must say plainly when decisions are not being saved. The app uses only Python's standard library, so there is nothing to install.
- Decisions go in the `reviews` table, which is only ever added to. Approved means the person agrees with the recommended action, Rejected dismisses the flag, and Edited stores their own action. None approves a payment.
- `memo.js` writes the memo, separately from `app.js`, so tests can check it.
- Every data source returns the records in `ledgermind/sources/base.py`. Nothing after that step may depend on where the data came from.
- Rule and Skeptic limits live only in `ledgermind/settings.py`. Rule confidence is explained in `README.md`, so update both together.
- Keep the page design in `styles.css` unless Cole asks for a change.

## QuickBooks direction
- Design a data-source adapter so CSV, demo data, and QuickBooks Online normalize into the same invoice schema.
- QuickBooks integration should start read-only in Intuit's sandbox, reading Bills, Vendors, and Payments.
- Write actions require explicit human approval and production app assessment.

## Build style
- Small, testable steps. Run tests after each meaningful change.
- Explain major choices in plain English.
- Update README.md as features land.
- Commit working checkpoints with Git when Cole approves.
