/* Writes the memo text. It is separate from app.js so the tests can check it without a browser. */

// Python sends money in whole cents. The page and the memo show dollars.
const toDollars = (cents) => cents / 100;
const money = (n) => n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 });

// What the Skeptic Agent did with a flag, and why.
function skepticNote(e) {
  const result = { Kept: 'Kept.', Lowered: `Confidence lowered to ${e.confidence}.`, Removed: 'Removed.' }[e.skeptic_result];
  return `${result} ${e.skeptic_reason}`;
}

// decisions: flag id -> { decision, note, decided_at }. saved: true when they are stored in the database.
function memoText(results, decisions, saved) {
  const s = results.summary;
  const line = (e) => `- [${e.severity}] ${e.type}: ${e.invoice}, ${e.vendor}, ${money(toDollars(e.cents))}. ${e.evidence}`;
  const section = (title, lines) => `${title}\n${lines.length ? lines.join('\n') : 'None'}`;
  const decisionLine = (e) => {
    const d = decisions[e.id];
    return `- ${d.decision}: ${e.type}, ${e.invoice}, ${e.vendor}, ${money(toDollars(e.cents))}.`
      + (d.decision === 'Edited' ? ` New action: ${d.note}` : '')
      + (e.skeptic_result === 'Removed' ? ' (The Skeptic Agent had removed this flag.)' : '')
      + (d.decided_at ? ` (Saved ${d.decided_at} UTC)` : '');
  };
  const decided = [...results.exceptions, ...results.removed].filter(e => decisions[e.id]);
  const waiting = results.exceptions.filter(e => !decisions[e.id]).length;
  return [
    `LedgerMind Executive Memo\nSource: ${results.source}`,
    `Reviewed ${s.invoice_count} invoices totaling ${money(toDollars(s.total_cents))}.\n`
      + `Flagged ${s.flag_count} exceptions (${s.high_count} high severity), representing ${money(toDollars(s.flagged_cents))} in review exposure.\n`
      + (s.open_count === null ? 'Open invoices: this file has no payment data.'
        : `Open invoices: ${s.open_count} totaling ${money(toDollars(s.open_cents))}.`),
    section('Human decisions:', decided.map(decisionLine))
      + `\nStill waiting for a decision: ${waiting} of ${results.exceptions.length}.`
      + (saved ? '' : '\nThese decisions are recorded only in this memo. They were not saved to the database.'),
    section('Top exceptions:', results.exceptions.slice(0,10).map(e =>
      `${line(e)} Confidence: ${e.confidence}. Skeptic: ${skepticNote(e)} Recommended: ${e.action}`)),
    section(`Flags removed by the Skeptic Agent (${results.removed.length}, up to 10 shown):`,
      results.removed.slice(0,10).map(e => `${line(e)} Reason: ${e.skeptic_reason}`)),
    section('Rows set aside:', results.set_aside.map(reason => `- ${reason}`)),
    'Note: No decision here approves a payment. Flagged value is not confirmed savings. Verify source documents before payment decisions.'
  ].join('\n\n');
}
