// Pill-AI pharmacist review page. Plain JS, no build step.
//
// Sign-in: Supabase Auth magic link. The page only ever holds the reviewer's
// own session; every read and write goes through the review_* database
// functions, which check the reviewer allowlist themselves and stamp
// reviewed_by from the signed-in email. Nothing here can widen access.
//
// All data is written into the page with textContent, never as HTML.

import { numbersNotInSource, findLoose, findAll, pieces } from './checks.js';

const KINDS = [
  { kind: 'answer', label: 'Answers' },
  { kind: 'datasheet', label: 'Data-sheet answers' },
  { kind: 'quiz', label: 'Quiz' },
  { kind: 'interaction', label: 'Interactions' },
  { kind: 'brand_switch', label: 'Brand switches' },
];
const INTENT = {
  used_for: 'What is it for', dose: 'How much to take', side_effects: 'Side effects', missed_dose: 'Missed dose',
  how_to_take: 'How to take it', first_week: 'First week', alcohol: 'Alcohol', driving: 'Driving',
  stopping: 'Stopping', storage_travel: 'Storage and travel',
};
const SESSION_KEY = 'pillai-review-session';
const PAGE = 50;

const $ = (id) => document.getElementById(id);
function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === 'class') n.className = v;
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) n.append(k instanceof Node ? k : document.createTextNode(String(k)));
  return n;
}
function marked(text, spans) {
  return pieces(text, spans).map((p) => (p.cls ? el('mark', { class: p.cls }, p.text) : p.text));
}
function toast(msg, isErr = false) {
  const t = $('toast');
  t.textContent = msg; t.className = 'toast' + (isErr ? ' err' : ''); t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, isErr ? 7000 : 2200);
}

// ── Supabase auth + RPC ────────────────────────────────────────────────────
let cfg; // { url, anonKey }
let session = null; // { access_token, refresh_token, expires_at }

function saveSession(s) {
  session = s;
  if (s) localStorage.setItem(SESSION_KEY, JSON.stringify(s)); else localStorage.removeItem(SESSION_KEY);
}

async function auth(path, body, token) {
  const r = await fetch(`${cfg.url}/auth/v1/${path}`, {
    method: 'POST',
    headers: { apikey: cfg.anonKey, 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(body || {}),
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.msg || j.error_description || j.message || `Sign-in error ${r.status}`);
  return j;
}

async function refresh() {
  if (!session?.refresh_token) throw new Error('signed out');
  const j = await auth('token?grant_type=refresh_token', { refresh_token: session.refresh_token });
  saveSession({ access_token: j.access_token, refresh_token: j.refresh_token, expires_at: Date.now() / 1000 + (j.expires_in || 3600) });
}

async function rpc(fn, args = {}, retried = false) {
  if (!session) throw new Error('signed out');
  if (session.expires_at && session.expires_at - 60 < Date.now() / 1000) await refresh();
  const r = await fetch(`${cfg.url}/rest/v1/rpc/${fn}`, {
    method: 'POST',
    headers: { apikey: cfg.anonKey, Authorization: `Bearer ${session.access_token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify(args),
  });
  if (r.status === 401 && !retried) { await refresh(); return rpc(fn, args, true); }
  const j = await r.json().catch(() => null);
  if (!r.ok) {
    const msg = j?.message || `Error ${r.status}`;
    const e = new Error(msg); e.code = j?.code; throw e;
  }
  return j;
}

// ── state ──────────────────────────────────────────────────────────────────
const state = { kind: 'answer', status: 'todo', tier: '', search: '', rows: [], offset: 0, done: false, current: null, item: null, editing: false, stats: null };

// ── sign-in ────────────────────────────────────────────────────────────────
function showSignin(msg) {
  $('app').hidden = true; $('signin').hidden = false;
  $('signin-msg').textContent = msg || '';
}

$('signin-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const email = $('email').value.trim().toLowerCase();
  const btn = ev.submitter; if (btn) btn.disabled = true;
  try {
    const redirect = encodeURIComponent(location.origin + location.pathname);
    // create_user false: this never makes new accounts. A link only arrives
    // for an account Rommel has set up.
    await auth(`otp?redirect_to=${redirect}`, { email, create_user: false });
    $('signin-msg').textContent = 'If this email is set up for review, a sign-in link is on its way. Open it on this device.';
  } catch {
    $('signin-msg').textContent = 'If this email is set up for review, a sign-in link is on its way. If nothing arrives, ask Rommel for a link.';
  } finally { if (btn) btn.disabled = false; }
});

$('signout').addEventListener('click', async () => {
  try { if (session) await auth('logout', {}, session.access_token); } catch { /* signed out anyway */ }
  saveSession(null); showSignin('Signed out.');
});

// ── list ───────────────────────────────────────────────────────────────────
function renderTabs() {
  const nav = $('tabs'); nav.replaceChildren();
  for (const k of KINDS) {
    const s = state.stats?.[k.kind];
    nav.append(el('button', { 'aria-pressed': String(state.kind === k.kind), onclick: () => switchKind(k.kind) },
      k.label, s ? el('span', { class: 'n' }, `${s.todo} to do${s.urgent_todo ? ` · ${s.urgent_todo} flagged` : ''}`) : null));
  }
  $('today').textContent = state.stats ? `${state.stats.today} today` : '';
}

async function loadStats() {
  try { state.stats = await rpc('review_stats'); renderTabs(); } catch (e) { toast(e.message, true); }
}

async function loadQueue(reset = true) {
  if (reset) { state.rows = []; state.offset = 0; state.done = false; }
  const rows = await rpc('review_queue', {
    p_kind: state.kind, p_status: state.status, p_search: state.search || null,
    p_tier: state.tier ? Number(state.tier) : null, p_offset: state.offset, p_limit: PAGE,
  });
  state.rows.push(...rows); state.offset += rows.length; state.done = rows.length < PAGE;
  renderList();
}

function renderList() {
  const ol = $('queue'); ol.replaceChildren();
  if (!state.rows.length) ol.append(el('li', { class: 'empty' }, state.kind === 'interaction' && !state.stats?.interaction?.total
    ? 'Nothing to review yet. The interaction lines arrive once the interaction checker update is installed.' : 'Nothing here.'));
  state.rows.forEach((r, i) => {
    ol.append(el('li', { 'aria-current': String(state.current?.id === r.id), onclick: () => { openAt(i); $('list').classList.remove('open'); } },
      el('div', { class: 't' }, r.medicine, ' ', r.tier ? el('span', { class: `badge t${r.tier}` }, `T${r.tier}`) : null),
      el('div', { class: 's' }, label(r.subtitle)),
      r.priority < 10 ? el('div', { class: 'flag' }, `PRIORITY ${r.priority}`) : null,
      state.status !== 'todo' ? el('span', { class: `badge st-${r.status}` }, r.status) : null));
  });
  $('more').hidden = state.done;
}

function label(sub) {
  if (!sub) return '';
  const [intent, ...rest] = String(sub).split(' · ');
  return INTENT[intent] ? [INTENT[intent], ...rest].join(' · ') : sub;
}

async function switchKind(kind) {
  state.kind = kind; state.current = null; state.item = null;
  renderTabs(); clearDetail();
  await loadQueue();
  if (state.rows.length) openAt(0);
}

function clearDetail() {
  $('detail').replaceChildren(el('p', { class: 'empty' }, 'Pick an item on the left.'));
  $('leaflet').replaceChildren();
}

// ── detail ─────────────────────────────────────────────────────────────────
async function openAt(i) {
  const row = state.rows[i]; if (!row) return;
  state.current = row; state.editing = false; renderList();
  try {
    state.item = await rpc('review_item', { p_kind: state.kind, p_id: row.id });
    renderDetail();
  } catch (e) { toast(e.message, true); }
}

async function openById(kind, id) {
  try {
    state.item = await rpc('review_item', { p_kind: kind, p_id: id });
    state.current = { id, kind }; state.editing = false; renderList(); renderDetail();
  } catch (e) { toast(e.message, true); }
}

function sourceText(it) { return (it.source?.sections || []).map((s) => s.body).join('\n'); }

function renderDetail() {
  const it = state.item; const d = $('detail');
  const status = it.is_stale ? 'stale' : it.reviewed_at ? 'done' : it.decision === 'REJECT' ? 'rejected' : it.decision === 'QUERY' ? 'query' : 'todo';
  const head = [
    el('div', {},
      it.tier ? el('span', { class: `badge t${it.tier}` }, `Tier ${it.tier}`) : null,
      it.kind === 'datasheet' || it.source?.type === 'datasheet' ? el('span', { class: 'badge ds' }, 'From data sheet (no CMI)') : null,
      el('span', { class: `badge st-${status}` }, { todo: 'Not reviewed', done: 'Approved', rejected: 'Rejected', query: 'Queried', stale: 'Stale' }[status]),
      el('span', { class: 'badge' }, `#${it.id}`)),
    el('h2', {}, it.kind === 'interaction' ? `${it.medicine} leaflet mentions ${it.other_medicine}` : it.medicine),
    it.intent ? el('div', {}, el('strong', {}, INTENT[it.intent] || it.intent), it.form_group ? ` · ${it.form_group.replace('_', ' ')}` : '') : null,
    it.kind === 'brand_switch' ? el('div', {}, `${it.old_brand || '?'} → ${it.new_brand || '?'}`, it.change_window ? ` · ${it.change_window}` : '') : null,
    it.reason ? el('div', { class: 'check' }, el('strong', {}, 'What to check: '), it.reason) : null,
    it.is_stale ? el('div', { class: 'warn' }, 'The leaflet changed after this was written. It can’t be approved; it will be regenerated. Reject or query it if something is wrong.', it.stale_reason ? ` (${it.stale_reason})` : '') : null,
    it.source?.withdrawn ? el('div', { class: 'warn' }, 'This leaflet has been withdrawn from Medsafe.') : null,
  ];

  const content = state.editing ? editor(it) : viewer(it);
  const note = el('input', { id: 'note', class: 'note', type: 'text', placeholder: 'Note (needed for Query, optional otherwise)', value: it.note || '' });
  const canPublish = !it.is_stale;
  const actions = el('div', { class: 'actions' },
    state.editing
      ? [el('button', { class: 'edit', onclick: () => decide('EDIT') }, 'Save and approve (Ctrl+Enter)'),
         el('button', { onclick: () => { state.editing = false; renderDetail(); } }, 'Cancel')]
      : [el('button', { class: 'ok', disabled: !canPublish, onclick: () => decide('OK') }, 'Approve (A)'),
         it.kind !== 'interaction' ? el('button', { class: 'edit', disabled: !canPublish, onclick: () => startEdit() }, 'Edit (E)') : null,
         el('button', { class: 'reject', onclick: () => decide('REJECT') }, it.kind === 'interaction' ? 'Wrong match (R)' : 'Reject (R)'),
         el('button', { class: 'query', onclick: () => decide('QUERY') }, 'Query (Q)'),
         status !== 'todo' && status !== 'stale' ? el('button', { onclick: () => decide('RESET') }, 'Undo decision') : null,
         el('button', { onclick: () => step(1) }, 'Skip (J)')]);
  const meta = el('div', { class: 'meta' },
    it.reviewed_at ? `Approved by ${it.reviewed_by} on ${new Date(it.reviewed_at).toLocaleString('en-NZ')}. ` : '',
    it.generated_by ? `Written by: ${it.generated_by}.` : '');
  const sib = it.siblings?.length ? el('div', { class: 'siblings' }, 'Other answers for this medicine: ',
    it.siblings.map((s) => el('button', { onclick: () => openById(state.kind, s.id) }, `${INTENT[s.intent] || s.intent}${s.form_group ? ` (${s.form_group.replace('_', ' ')})` : ''}`))) : null;

  d.replaceChildren(...[...head, content, note, actions, meta, sib].filter(Boolean));
  d.scrollTop = 0;
  renderLeaflet(it);
}

function viewer(it) {
  const src = sourceText(it);
  if (it.kind === 'quiz') {
    const t = it.text;
    return el('div', { class: 'body' },
      el('strong', {}, t.question),
      el('ol', { class: 'choices', type: 'A' }, t.choices.map((c, i) => el('li', { class: i === t.correct_index ? 'correct' : null }, c))),
      el('div', {}, el('em', {}, 'Explanation: '), t.explanation));
  }
  const text = it.text.body ?? it.text.explainer ?? it.text.quote ?? '';
  if (it.kind === 'interaction') {
    return el('div', {}, el('div', { class: 'body' }, marked(text, findAll(text, it.matched_term))),
      el('p', { class: 'small' }, `Matched “${it.matched_term}” (${it.match_kind === 'class' ? 'medicine group' : 'name'}). Approve only if this line really is about ${it.other_medicine} and is shown in full context.`));
  }
  const miss = it.kind === 'brand_switch' ? [] : numbersNotInSource(text, src).map((s) => ({ ...s, cls: 'num-miss' }));
  return el('div', {},
    miss.length ? el('div', { class: 'warn' }, `Numbers not found in the leaflet: ${[...new Set(miss.map((m) => m.text))].join(', ')}`) : null,
    el('div', { class: 'body' }, marked(text, miss)));
}

function editor(it) {
  if (it.kind === 'quiz') {
    const t = it.text;
    return el('div', { class: 'quiz-edit' },
      el('label', {}, 'Question', el('input', { type: 'text', id: 'q-question', value: t.question })),
      ...t.choices.map((c, i) => el('div', { class: 'row' },
        el('input', { type: 'radio', name: 'q-correct', value: String(i), checked: i === t.correct_index, 'aria-label': `Choice ${i + 1} is correct` }),
        el('input', { type: 'text', class: 'q-choice', value: c }))),
      el('label', {}, 'Explanation', el('textarea', { id: 'q-expl', style: null }, t.explanation)));
  }
  return el('textarea', { id: 'edit-text' }, it.text.body ?? it.text.explainer ?? '');
}

function startEdit() {
  if (state.item?.is_stale || state.item?.kind === 'interaction') return;
  state.editing = true; renderDetail();
  ($('edit-text') || $('q-question'))?.focus();
}

function renderLeaflet(it) {
  const box = $('leaflet');
  const src = it.source;
  if (!src) { box.replaceChildren(el('p', { class: 'empty' }, 'No source leaflet is linked.')); return; }
  const title = src.type === 'pharmac_notice' ? 'Pharmac notice' : src.type === 'datasheet' ? 'Medsafe data sheet' : 'Medsafe consumer leaflet (CMI)';
  const linkOk = /^https:\/\//.test(src.url || '');
  const kids = [el('h3', {}, title),
    el('div', { class: 'small' }, linkOk ? el('a', { href: src.url, target: '_blank', rel: 'noopener noreferrer' }, src.title || 'Open the original') : '',
      src.date ? ` · ${String(src.date).slice(0, 10)}` : '')];
  const quote = it.kind === 'interaction' ? it.text.quote : null;
  let quoteFound = false;
  for (const s of src.sections || []) {
    const spans = [];
    if (quote) {
      const q = findLoose(s.body, quote);
      if (q) { spans.push({ ...q, cls: 'quote' }); quoteFound = true; }
    }
    if (it.kind === 'interaction' && !spans.length) spans.push(...findAll(s.body, it.matched_term));
    const hit = spans.length > 0;
    kids.push(el('details', { class: s.used ? 'used' : null, open: s.used || hit },
      el('summary', {}, s.heading || s.key, s.used ? '  (used to write this)' : '', hit ? '  · match' : ''),
      el('div', { class: 'sec' }, marked(s.body, spans))));
  }
  if (quote && !quoteFound) kids.splice(2, 0, el('div', { class: 'warn' }, 'This quote was not found word for word in the current leaflet text. Check it carefully.'));
  if (!src.sections?.length && src.type !== 'pharmac_notice') kids.push(el('p', { class: 'empty' }, 'No leaflet text stored for this source.'));
  box.replaceChildren(...kids.filter(Boolean));
  box.scrollTop = 0;
}

// ── decisions ──────────────────────────────────────────────────────────────
let busy = false;
async function decide(decision) {
  const it = state.item; if (!it || busy) return;
  const note = $('note')?.value.trim() || null;
  if (decision === 'QUERY' && !note) { toast('Add a note saying what needs checking, then press Query.', true); $('note').focus(); return; }
  let text = null;
  if (decision === 'EDIT') {
    if (it.kind === 'quiz') {
      const correct = document.querySelector('input[name=q-correct]:checked');
      text = { question: $('q-question').value, choices: [...document.querySelectorAll('.q-choice')].map((c) => c.value),
               correct_index: correct ? Number(correct.value) : null, explanation: $('q-expl').value };
    } else if (it.kind === 'brand_switch') text = { explainer: $('edit-text').value };
    else text = { body: $('edit-text').value };
  }
  busy = true;
  try {
    await rpc('review_decide', { p_kind: state.kind, p_id: it.id, p_decision: decision, p_version: it.version, p_note: note, p_text: text });
    toast({ OK: 'Approved', EDIT: 'Saved and approved', REJECT: 'Rejected', QUERY: 'Queried', RESET: 'Decision undone' }[decision]);
    loadStats();
    const i = state.rows.findIndex((r) => r.id === it.id);
    const leaves = state.status !== 'all' && decision !== 'RESET';
    if (leaves && i >= 0) { state.rows.splice(i, 1); renderList(); openAt(Math.min(i, state.rows.length - 1)); }
    else if (i >= 0) openAt(i + 1 < state.rows.length ? i + 1 : i);
    else openById(state.kind, it.id);
    if (state.rows.length < 10 && !state.done) loadQueue(false);
  } catch (e) {
    toast(e.message, true);
    if (e.code === '40001') openById(state.kind, it.id);
  } finally { busy = false; }
}

function step(delta) {
  const i = state.rows.findIndex((r) => r.id === state.current?.id);
  const j = Math.max(0, Math.min(state.rows.length - 1, i + delta));
  if (j !== i) openAt(j);
  if (j >= state.rows.length - 3 && !state.done) loadQueue(false);
}

document.addEventListener('keydown', (ev) => {
  if ($('app').hidden) return;
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName);
  if (state.editing && (ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') { ev.preventDefault(); decide('EDIT'); return; }
  if (typing) { if (ev.key === 'Escape') document.activeElement.blur(); return; }
  if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
  const k = ev.key.toLowerCase();
  if (k === 'a' && !state.editing && !state.item?.is_stale) decide('OK');
  else if (k === 'e' && !state.editing) { ev.preventDefault(); startEdit(); }
  else if (k === 'r' && !state.editing) decide('REJECT');
  else if (k === 'q' && !state.editing) { if ($('note')?.value.trim()) decide('QUERY'); else { ev.preventDefault(); $('note')?.focus(); toast('Type a note, then press Query.'); } }
  else if (k === 'j') step(1);
  else if (k === 'k') step(-1);
  else if (k === '/') { ev.preventDefault(); $('f-search').focus(); }
});

// ── filters ────────────────────────────────────────────────────────────────
$('f-status').addEventListener('change', (e) => { state.status = e.target.value; switchKind(state.kind); });
$('f-tier').addEventListener('change', (e) => { state.tier = e.target.value; switchKind(state.kind); });
let searchT;
$('f-search').addEventListener('input', (e) => { clearTimeout(searchT); searchT = setTimeout(() => { state.search = e.target.value.trim(); switchKind(state.kind); }, 300); });
$('more').addEventListener('click', () => loadQueue(false));
$('toggle-list').addEventListener('click', () => $('list').classList.toggle('open'));

// ── start ──────────────────────────────────────────────────────────────────
async function start() {
  try {
    const r = await fetch('/api/review-config', { cache: 'no-store' });
    if (!r.ok) throw new Error();
    cfg = await r.json();
  } catch { showSignin('The review page is not set up yet. Tell Rommel.'); return; }

  // Coming back from a magic link: tokens are in the URL fragment.
  if (location.hash.length > 1) {
    const h = new URLSearchParams(location.hash.slice(1));
    history.replaceState(null, '', location.pathname);
    if (h.get('access_token')) {
      saveSession({ access_token: h.get('access_token'), refresh_token: h.get('refresh_token'),
                    expires_at: Number(h.get('expires_at')) || Date.now() / 1000 + Number(h.get('expires_in') || 3600) });
    } else if (h.get('error')) {
      showSignin(h.get('error_code') === 'otp_expired' ? 'That sign-in link has expired or was already used. Ask for a new one.' : (h.get('error_description') || 'Sign-in failed.'));
      return;
    }
  }
  if (!session) { try { session = JSON.parse(localStorage.getItem(SESSION_KEY)); } catch { session = null; } }
  if (!session) { showSignin(); return; }

  try {
    const me = await rpc('review_me');
    $('who').textContent = me.name || me.email;
  } catch (e) {
    saveSession(null);
    showSignin(/reviewer/i.test(e.message) ? 'This account is not set up as a reviewer.' : 'Please sign in again.');
    return;
  }
  $('signin').hidden = true; $('app').hidden = false;
  await loadStats();
  await switchKind('answer');
}

start();
