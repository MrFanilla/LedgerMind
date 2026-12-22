const $ = (id) => document.getElementById(id);

/* This file only displays results. Every rule, check and total is worked out in Python and SQL.
   Opened directly, the page shows the saved results in demo-results.js. Started with start.command,
   it asks the local server, which also saves your decisions. memo.js writes the memo text. */
let state = { results: null, exceptions: [], removed: [], decisions: {} }; // decisions: flag id -> { decision, note, decided_at }

// Uploading a file and saving decisions need the local server. Opening index.html directly does not have one.
const hasServer = location.protocol !== 'file:';
let saving = Promise.resolve(); // decisions are saved one at a time, in the order they were clicked

const inDollars = (entries) => entries.map(([label, cents]) => [label, toDollars(cents)]);

/* ===== UI rendering: everything below draws the page. It never changes the results. ===== */

// Where the page is in its life: 'idle' (nothing run), 'running' or 'ready'. Picks the right empty message.
let phase = 'idle';
const REMOVED = 'removed'; // the filter choice that lists flags the Skeptic Agent removed
const CONFIDENCE_BLOCKS = { High: 3, Medium: 2, Low: 1 }; // blocks filled; confidence is a label, not a percentage
const MONTH_LIMIT = 12; // a full year of columns
const DECISIONS = { Approve: 'Approved', Reject: 'Rejected', Edit: 'Edited' }; // button -> what the database stores
const TABLE_LIMIT = 80; // most rows drawn at once, to keep the page fast

// Uploaded CSV text is shown as plain text, so characters like < can't be read as HTML.
const esc = (v) => String(v).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const emptyState = (title, note) => `<div class="empty"><strong>${title}</strong>${note}</div>`;
const share = (value, total) => total ? `${(value / total * 100).toFixed(1)}% of total spend` : 'No spend';
const shortMoney = (n) => n.toLocaleString('en-US', { style:'currency', currency:'USD', notation:'compact', maximumSignificantDigits:3 });

// '2026-07' -> 'Jul 26'. Anything that isn't a year and month is shown unchanged.
function monthLabel(key) {
  const match = /^(\d{4})-(0[1-9]|1[0-2])$/.exec(key);
  if (!match) return key;
  const names = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  return `${names[match[2] - 1]} ${match[1].slice(2)}`;
}

// Horizontal bars, for comparing vendors. Each bar is sized against the largest one.
function renderBars(el, entries, total, limit=7) {
  const top = entries.slice(0,limit); const max = Math.max(...top.map(e=>e[1]),1);
  el.innerHTML = top.length ? top.map(([label,value]) => `<div class="bar-row" data-tip="${esc(label)}: ${share(value,total)}">
    <span>${esc(label)}</span><div><div class="bar-fill" style="width:${Math.max(3,value/max*100)}%"></div></div><span>${money(value)}</span></div>`).join('')
    : emptyState('No spend to chart','This batch has no invoices.');
}

// Upright columns, because months read left to right as time.
function renderColumns(el, entries, total, limit=MONTH_LIMIT) {
  const shown = entries.slice(0,limit); const max = Math.max(...shown.map(e=>e[1]),1);
  el.innerHTML = shown.length ? shown.map(([label,value]) => `<div class="col" data-tip="${money(value)}, ${share(value,total)}">
    <div class="col-value">${shortMoney(value)}</div><div class="col-plot"><div class="col-fill" style="height:${Math.max(3,value/max*100)}%"></div></div>
    <div class="col-label">${esc(monthLabel(label))}</div></div>`).join('')
    : emptyState('No months to chart','This batch has no invoices.');
}

// Counts a number up from zero to its real value, so it reads as a freshly worked-out result.
// The real value is on the page first, so it is right even if the animation never runs.
const COUNT_MS = 400;
const lessMotion = matchMedia('(prefers-reduced-motion: reduce)');
function countUp(el, value, format) {
  el.textContent = format(value);
  if (lessMotion.matches) return;
  const start = performance.now();
  const draw = (now) => {
    if (phase !== 'ready') return; // a new run has started, so leave its placeholder alone
    const progress = Math.min(Math.max((now - start) / COUNT_MS, 0), 1);
    const eased = 1 - (1 - progress) ** 3; // fast start, gentle stop (ease-out)
    el.textContent = format(progress === 1 ? value : Math.round(value * eased));
    if (progress < 1) requestAnimationFrame(draw);
  };
  requestAnimationFrame(draw);
}
const wholeNumber = (n) => n.toLocaleString();

function renderKpis(cards, waiting=false) {
  $('kpis').innerHTML = cards.map(([label,value,note])=>`<article class="kpi ${waiting?'waiting':''}"><small>${label}</small><strong>${value}</strong><p>${note}</p></article>`).join('');
}

// Shown before the first run and while agents work, so old results are never mistaken for new ones.
function renderPlaceholders() {
  const running = phase === 'running';
  const note = running ? 'Calculating…' : 'Waiting for a batch';
  $('heroCount').textContent = '—';
  renderKpis([['Total spend reviewed','—',note],['Exceptions flagged','—',note],['Flagged value','—',note],['Open invoices','—',note]], true);
  $('vendorNote').textContent = 'Top vendors';
  $('monthNote').textContent = 'Invoice date';
  $('vendorChart').innerHTML = running ? emptyState('Adding up spend','Totals appear when the run finishes.')
    : emptyState('No spend data yet','Run the demo dataset or upload a CSV.');
  $('monthChart').innerHTML = running ? emptyState('Grouping by month','Months appear when the run finishes.')
    : emptyState('No monthly data yet','Months appear after your first run.');
  $('summary').innerHTML = running ? emptyState('Drafting the summary','It will be ready for your review shortly.')
    : emptyState('No summary yet','The Report Agent drafts this after a run.');
  renderExceptions();
}

// Runs once, when a review finishes. This is where the results animate in.
function renderAll() {
  const s = state.results.summary;
  const total = toDollars(s.total_cents), flagged = toDollars(s.flagged_cents);
  countUp($('heroCount'), s.invoice_count, wholeNumber);
  renderKpis([
    ['Total spend reviewed', money(total), `${s.invoice_count.toLocaleString()} invoices from ${esc(state.results.source)}`],
    ['Exceptions flagged', s.flag_count, `${s.high_count} high severity`],
    ['Flagged value', money(flagged), 'Value tied to exceptions needing review'],
    s.open_count === null ? ['Open invoices', '—', 'This file has no payment data']
      : ['Open invoices', s.open_count, `${money(toDollars(s.open_cents))} still open`]
  ]);
  // Same order as the cards above. An unknown open count stays as a dash.
  const kpiNumbers = document.querySelectorAll('#kpis strong');
  countUp(kpiNumbers[0], total, money);
  countUp(kpiNumbers[1], s.flag_count, wholeNumber);
  countUp(kpiNumbers[2], flagged, money);
  if (s.open_count !== null) countUp(kpiNumbers[3], s.open_count, wholeNumber);
  const vendors = inDollars(s.by_vendor), months = inDollars(s.by_month);
  renderBars($('vendorChart'), vendors, total, 7);
  renderColumns($('monthChart'), months, total);
  // Say so when a chart leaves something out.
  $('vendorNote').textContent = vendors.length > 7 ? `Top 7 of ${vendors.length} vendors` : 'All vendors';
  $('monthNote').textContent = months.length > MONTH_LIMIT ? `First ${MONTH_LIMIT} of ${months.length} months` : 'Invoice date';
  renderExceptions(true);
  $('summary').innerHTML = `<ul>
    <li>Reviewed <strong>${s.invoice_count.toLocaleString()}</strong> invoices totaling <strong>${money(total)}</strong>.</li>
    <li>Flagged <strong>${s.flag_count}</strong> exceptions, including <strong>${s.high_count}</strong> with high severity. The Skeptic Agent removed <strong>${state.removed.length}</strong> weaker flags.</li>
    <li>Flagged invoice value totals <strong>${money(flagged)}</strong>; this is review exposure, not confirmed savings.</li>
    <li>Recommended next step: hold high-severity items, verify source documents, then approve or reject each recommendation.</li></ul>`;
  $('memoBtn').disabled = false;
}

// Picks the message for an empty table: not run, still running, clean batch, or filtered to nothing.
function emptyTableMessage() {
  if (phase === 'idle') return emptyState('Nothing to review yet','Run the demo dataset or upload a CSV to see exceptions.');
  if (phase === 'running') return emptyState('Agents are reviewing the batch','Exceptions appear here when the run finishes.');
  if ($('severityFilter').value === REMOVED && !state.removed.length) return emptyState('Nothing was removed','The Skeptic Agent kept every flag in this batch.');
  if (!state.exceptions.length) return emptyState('No exceptions found','No invoice in this batch matched a detection rule.');
  return emptyState('No exceptions match this filter','Try another severity or clear the search.');
}

function renderReviewCount() {
  const decided = state.exceptions.filter(e => state.decisions[e.id]).length;
  // Say plainly whether decisions are kept.
  const kept = hasServer ? 'Decisions are saved on this computer.' : 'Decisions are not saved. Use start.command to keep them.';
  $('reviewCount').textContent = phase === 'ready' && (state.exceptions.length || state.removed.length)
    ? `${decided} of ${state.exceptions.length} decided by you. ${kept}` : '';
}

// The person's own recommended action, shown under the evidence after they choose Edit.
const editNote = (d) => d?.decision === 'Edited' ? `<span class="muted your-edit"><b>Your edit:</b> ${esc(d.note)}</span>` : '';

// fadeIn is true for a new batch or severity filter. Typing in the search box does not fade, or it would flicker.
function renderExceptions(fadeIn=false) {
  $('exceptionsBody').classList.toggle('fresh', fadeIn);
  const sev = $('severityFilter').value;
  const q = $('searchInput').value.toLowerCase();
  const ready = phase === 'ready';
  const showRemoved = sev === REMOVED;
  const list = showRemoved ? state.removed : state.exceptions;
  const rows = !ready ? [] : list.filter(e => (sev==='all'||showRemoved||e.severity===sev) &&
    (`${e.vendor} ${e.invoice} ${e.type}`.toLowerCase().includes(q)));
  const shown = rows.slice(0,TABLE_LIMIT);
  // data-label names each cell, because the phone layout hides the column headings.
  $('exceptionsBody').innerHTML = shown.length ? shown.map(e => `<tr>
    <td data-label="Severity"><span class="sev ${e.severity}">${e.severity}</span></td>
    <td data-label="Type">${e.type}</td>
    <td data-label="Invoice" class="invoice-id">${esc(e.invoice)}</td>
    <td data-label="Vendor">${esc(e.vendor)}</td>
    <td data-label="Amount" class="num-col">${money(toDollars(e.cents))}</td>
    <td data-label="Evidence" class="evidence">${esc(e.evidence)}<span class="muted"><b>Next step:</b> ${esc(e.action)}</span><span class="muted"><b>Skeptic:</b> ${esc(skepticNote(e))}</span>${editNote(state.decisions[e.id])}</td>
    <td data-label="Confidence"><div class="conf" data-name="Confidence"><div class="conf-blocks" aria-hidden="true">${[1,2,3].map(n=>`<i class="${n<=CONFIDENCE_BLOCKS[e.confidence]?'on':''}"></i>`).join('')}</div>${e.confidence}</div></td>
    <td data-label="Decision"><div class="decision" role="group" aria-label="Decision for ${esc(e.invoice)}">${['Approve','Reject','Edit'].map(d=>{
      const on = state.decisions[e.id]?.decision === DECISIONS[d];
      return `<button type="button" data-id="${e.id}" data-decision="${d}" aria-pressed="${on}" class="${on?'selected':''}">${d}</button>`;
    }).join('')}</div></td></tr>`).join('')
    : `<tr><td colspan="8" class="empty">${emptyTableMessage()}</td></tr>`;

  $('rowCount').textContent = !ready ? 'No exceptions yet'
    : rows.length > shown.length ? `Showing the first ${shown.length} of ${rows.length} exceptions. Filter or search to see the rest.`
    : showRemoved ? `Showing ${rows.length} of ${state.removed.length} flags removed by the Skeptic Agent. You can still approve one.`
    : `Showing ${rows.length} of ${state.exceptions.length} exceptions`;
  renderReviewCount();

  document.querySelectorAll('.decision button').forEach(btn => btn.onclick = () => decide(btn));
}

// Shows the current decision in one row. Only this row changes, so the color change is smooth and focus stays put.
function showDecision(id) {
  const buttons = [...document.querySelectorAll(`.decision button[data-id="${id}"]`)];
  const current = state.decisions[id];
  buttons.forEach(choice => {
    const on = current?.decision === DECISIONS[choice.dataset.decision];
    choice.classList.toggle('selected', on);
    choice.setAttribute('aria-pressed', on);
  });
  if (buttons.length) {
    const evidence = buttons[0].closest('tr').querySelector('.evidence');
    evidence.querySelector('.your-edit')?.remove();
    evidence.insertAdjacentHTML('beforeend', editNote(current));
  }
  renderReviewCount();
}

// Records a click on Approve, Reject or Edit, and saves it when the local server is running.
function decide(btn) {
  const batch = state, id = btn.dataset.id, decision = DECISIONS[btn.dataset.decision];
  const flag = [...batch.exceptions, ...batch.removed].find(e => String(e.id) === id);
  const before = batch.decisions[id];
  let note = '';
  if (decision === 'Edited') {
    note = (prompt('Write the action you recommend instead:', before?.note || flag.action) || '').trim();
    if (!note) return; // cancelled, or left blank
  }
  const chosen = { decision, note, decided_at: null };
  batch.decisions[id] = chosen;
  showDecision(id);
  if (!hasServer) return;
  saving = saving.then(async () => {
    const saved = await askServer('/decision', 'application/json', JSON.stringify({ id: flag.id, decision, note }));
    if (saved) { batch.lastSaved[id] = saved; Object.assign(chosen, saved); return; }
    // Not saved, so go back to the last decision that was.
    if (batch.decisions[id] !== chosen) return;
    if (batch.lastSaved[id]) batch.decisions[id] = batch.lastSaved[id]; else delete batch.decisions[id];
    if (batch === state) showDecision(id);
  });
}

const agents = [
  ['Intake Agent','Validates required fields, dates, and amounts.'],
  ['Data Agent','Matches invoices to known vendors and purchase orders.'],
  ['Risk Agent','Flags duplicates, PO problems, wrong totals, and unusual amounts.'],
  ['Skeptic Agent','Re-checks each flag, then keeps, lowers, or removes it.'],
  ['Report Agent','Drafts the executive summary and recommended next actions.'],
  ['Human Review','You approve, reject, or edit every recommendation.']
];
// Draw the six steps once, then only switch classes, so the CSS transitions can play.
$('timeline').innerHTML = agents.map(([name,desc],i)=>`<li class="step"><div class="num">${i+1}</div>
  <div><h3>${name}</h3><p>${desc}</p><div class="handoff"></div></div></li>`).join('');
function renderTimeline(active=-1, doneThrough=-1) {
  [...$('timeline').children].forEach((step,i) => {
    step.classList.toggle('active', i===active);
    step.classList.toggle('done', i<=doneThrough);
  });
}

// Buttons are locked during a run so two runs can't overlap or export a half-finished memo.
function setBusy(busy) {
  $('demoBtn').disabled = busy;
  $('csvInput').disabled = busy;
  $('demoBtn').textContent = busy ? 'Running…' : 'Run demo dataset';
  $('runStatus').classList.toggle('running', busy);
  if (busy) $('memoBtn').disabled = true; // renderAll() turns it back on
}

// The agents have already run in Python. This replays their real handoff notes one step at a time.
async function run(results) {
  const saved = Object.fromEntries([...results.exceptions, ...results.removed].filter(e => e.decision).map(e => [e.id, e.decision]));
  state = { results, exceptions: results.exceptions, removed: results.removed, decisions: { ...saved }, lastSaved: { ...saved } };
  phase = 'running';
  setBusy(true);
  renderPlaceholders();
  $('runStatus').textContent = 'Running…';
  [...$('timeline').children].forEach((step,i) => {
    step.querySelector('.handoff').textContent = `Handoff: ${results.handoffs[i]}`;
  });
  try {
    for (let i=0;i<agents.length;i++) {
      renderTimeline(i,i-1);
      await new Promise(r=>setTimeout(r,420));
    }
    renderTimeline(-1,agents.length-1);
    phase = 'ready';
    $('runStatus').textContent = 'Complete — awaiting human review';
    renderAll();
  } finally {
    setBusy(false);
  }
}

async function exportMemo() {
  await saving; // so the memo never lists a decision that failed to save
  const text = memoText(state.results, state.decisions, hasServer);
  const blob = new Blob([text], {type:'text/plain'});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'ledgermind-memo.txt'; a.click();
  URL.revokeObjectURL(a.href);
}

// Sends something to the local server. Shows the problem and returns null if it does not work.
async function askServer(path, type, body) {
  let response;
  try {
    // keepalive lets a small save finish even if the page is closed straight away.
    response = await fetch(path, { method: 'POST', headers: { 'Content-Type': type }, body, keepalive: path === '/decision' });
  } catch {
    alert('LedgerMind is not responding, so nothing was saved. Check that the start.command window is still open.');
    return null;
  }
  const answer = await response.json();
  if (response.ok) return answer;
  alert(answer.error);
  return null;
}

async function runFromServer(path, type, body) {
  await saving; // finish saving first, so the new results include every decision
  const results = await askServer(path, type, body);
  if (results) run(results);
}

$('demoBtn').onclick = () => hasServer ? runFromServer('/demo', 'application/json', '{}') : run(DEMO_RESULTS);
$('memoBtn').onclick = exportMemo;
$('severityFilter').onchange = () => renderExceptions(true);
$('searchInput').oninput = () => renderExceptions();
$('csvInput').onclick = (event) => {
  if (hasServer) return;
  event.preventDefault();
  alert('To upload a CSV, start LedgerMind with start.command. The README has the steps. The demo dataset works without it.');
};
$('csvInput').onchange = (event) => {
  const file = event.target.files[0];
  event.target.value = ''; // lets the same file be chosen again
  if (file) runFromServer(`/upload?name=${encodeURIComponent(file.name)}`, 'text/csv', file);
};
renderPlaceholders();
