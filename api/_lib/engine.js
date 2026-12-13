// Pill-AI chat layer: question -> route.
//
//   emergency > refer / out_of_scope > medicine match > intent > form > answer
//
// Contract: pill-ai-testing/CONTRACT.md. Every `text` is either a reviewed
// answer body or a fixed template from ./text.js. No model is called.

import {
  normalize, classifyEmergency, classifyOutOfScope, classifyRefer,
  detectIntent, hasExplicitIntent, detectForm, FORM_GROUPS, T,
  detectPatientIntent, PATIENT_INTENTS, STOP_INFO, ALCOHOL, BRAND_INFO, BRAND_PERSONAL,
  correctSpelling, isKeywordLike,
} from './text.js';
import BRAND_FORMS from './brand-forms.js';

const INTENTS = ['used_for', 'dose', 'side_effects'];
// Every answer type the engine can serve. The three core ones are the menu
// offered by ask_intent; the patient questions are asked in words.
const ALL_INTENTS = [...INTENTS, ...PATIENT_INTENTS];
// When a medicine has no live answer of a patient-question type, these fall
// back to the core answer that usually covers it; the rest refer or say so.
const FALLBACK = { missed_dose: 'dose', how_to_take: 'dose' };
const OTHER_SUBSTANCE = /\b(grapefruit|smok\w*|vap\w*|cigarettes?|cannabis|weed|supplements?|vitamins?|herbal|st\.? john'?s wort)\b/i;
const MAX_Q = 600;

// Salt and hydrate words: `metformin` -> `metformin-hydrochloride` is the same
// medicine. Nothing else is treated as interchangeable.
const SALTS = new Set(('hydrochloride hcl sodium potassium calcium magnesium phosphate sulfate sulphate ' +
  'maleate fumarate tartrate succinate monohydrate dihydrate trihydrate hemihydrate besylate besilate ' +
  'mesylate mesilate citrate acetate hyclate bromide hydrobromide nitrate lactate gluconate ' +
  'dipropionate propionate valerate disodium dihydrochloride embonate pamoate oxalate').split(' '));

// Words never treated as a medicine name on their own (some are junk names in
// the corpus: "Available", "Investigate", "Vaccine"), and never fuzzy-matched.
const STOP = new Set(`a an and are as at be been but by can could did do does doing done for from get gets
got had has have having he her him his how i if in into is it its me my no not of on or our please she should
so than that the their them then there these they this those to too up us was we were what whats when where
which who why will with would you your yours wat u r ur im ive id dont cant wont isnt about after again also
any before being both during each few more most other over own same some such only very just now take taking
taken took use used using uses side effect effects dose doses dosage much many often long tablet tablets pill
pills capsule capsules medicine medicines medication medications meds drug drugs day daily week weekly time
times morning night tell know need want feel make makes made help ok okay safe normal usual usually liquid syrup
cream inhaler injection drops eye ear first second one two three four five ten twenty half double twice
available investigate vaccine vaccines infection infections migraine headache pain cold flu cough fever beta
equine plus forte night day original extra strength junior adult adults child children baby kids hydrochloride
sodium potassium calcium phosphate sulfate sulphate acid salt water oral solution suspension tablets film coated
blood pressure heart sugar diabetes asthma sleep sleeping anxiety depression antibiotic antibiotics
antidepressant painkiller painkillers blue white pink red yellow green orange big small new old
takingyourmedicine dp why aha te rongoa le panadole`.split(/\s+/).filter(Boolean));
// ("panadole" is a misspelling we *want* fuzzy-matched; drop it from the stop
// list.)
STOP.delete('panadole');

const COMBINATION_NAME = /-with-/;

// ---------------------------------------------------------------------------
// Catalog: everything except answer bodies, loaded once per instance.
// ---------------------------------------------------------------------------
export function buildCatalog(raw) {
  const meds = new Map();
  for (const m of raw.medicines) if (m.is_active !== false) meds.set(Number(m.id), { ...m, id: Number(m.id) });

  const docsByMed = new Map();
  const docByUrl = new Map();
  for (const d of raw.docs) {
    const id = Number(d.medicine_id);
    if (!docsByMed.has(id)) docsByMed.set(id, []);
    docsByMed.get(id).push(d);
    if (!docByUrl.has(d.source_url) || !d.withdrawn_at) docByUrl.set(d.source_url, d);
  }

  const slotsByMed = new Map();
  for (const s of raw.slots) {
    const id = Number(s.medicine_id);
    if (!slotsByMed.has(id)) slotsByMed.set(id, []);
    slotsByMed.get(id).push({ ...s, id: Number(s.id), medicine_id: id });
  }

  const confusable = new Map();
  for (const p of raw.confusables || []) {
    const a = Number(p.a_id), b = Number(p.b_id);
    if (!confusable.has(a)) confusable.set(a, new Set());
    if (!confusable.has(b)) confusable.set(b, new Set());
    confusable.get(a).add(b); confusable.get(b).add(a);
  }

  // name index: normalized key -> { ids:Set, kind, display }
  const index = new Map();
  const add = (key, medId, kind, display) => {
    if (!key || key.length < 3) return;
    const toks = key.split(' ');
    if (toks.length === 1 && (STOP.has(key) || /^\d/.test(key))) return;
    if (!index.has(key)) index.set(key, { ids: new Set(), kinds: new Set(), display });
    const e = index.get(key);
    e.ids.add(medId); e.kinds.add(kind);
  };
  const STRENGTH = /^(\d[\d.,/]*|\d[\d.,/]*(mg|mcg|ml|g|iu|%)|mg|mcg|microgram|micrograms|ml|iu|ed|usp|bp|cr|sr|xr|er|mr|ec|odt)$/;
  for (const n of raw.names) {
    const medId = Number(n.medicine_id);
    if (!meds.has(medId)) continue;
    const raws = new Set([n.name]);
    const beforeComma = n.name.split(',')[0];
    raws.add(beforeComma);
    raws.add(beforeComma.replace(/\([^)]*\)/g, ' '));
    if (/\s-\s/.test(beforeComma)) raws.add(beforeComma.split(/\s-\s/).slice(1).join(' '));
    for (const r of raws) {
      const k = normalize(r);
      add(k, medId, n.kind, n.name);
      const stripped = k.split(' ').filter((t) => !STRENGTH.test(t)).join(' ');
      if (stripped !== k) add(stripped, medId, n.kind, n.name);
    }
  }
  // generic names and keys are names too
  for (const m of meds.values()) {
    add(normalize(m.generic_name || ''), m.id, 'generic', m.generic_name);
    add(normalize((m.key || '').replace(/-/g, ' ')), m.id, 'generic', m.generic_name);
  }

  // A brand's first word on its own ("NovoMix 30 FlexPen" -> "novomix"), when
  // it is distinctive: not a stop word, and naming at most two medicines.
  const firstWord = new Map();
  for (const n of raw.names) {
    if (n.kind !== 'brand' || !meds.has(Number(n.medicine_id))) continue;
    const t = normalize(n.name.split(',')[0]).split(' ')[0];
    if (!t || t.length < 5 || STOP.has(t) || /\d/.test(t) || index.has(t)) continue;
    if (!firstWord.has(t)) firstWord.set(t, { ids: new Set(), display: n.name });
    firstWord.get(t).ids.add(Number(n.medicine_id));
  }
  for (const [t, e] of firstWord) if (e.ids.size <= 2) for (const id of e.ids) add(t, id, 'brand', e.display);

  const keysByMed = new Map();
  for (const [k, e] of index) for (const id of e.ids) {
    if (!keysByMed.has(id)) keysByMed.set(id, []);
    keysByMed.get(id).push(k);
  }

  const singleTokenKeys = [...index.keys()].filter((k) => !k.includes(' ') && k.length >= 5);
  const phonKeys = singleTokenKeys.map((k) => [k, phon(k)]);
  const maxTokens = Math.min(6, Math.max(...[...index.keys()].map((k) => k.split(' ').length)));

  const keyToId = new Map([...meds.values()].map((m) => [m.key, m.id]));

  // Brand names per medicine, for telling apart two entries of one drug in a
  // "which one?" question ("Tramadol (Arrow-Tramadol)" vs "Tramadol
  // Hydrochloride (Tramal SR)").
  const brandsByMed = new Map();
  for (const n of raw.names) {
    const id = Number(n.medicine_id);
    if (n.kind !== 'brand' || !meds.has(id)) continue;
    const name = n.name.split(',')[0].trim();
    if (!brandsByMed.has(id)) brandsByMed.set(id, []);
    const list = brandsByMed.get(id);
    if (!list.some((x) => normalize(x) === normalize(name))) list.push(name);
  }

  return { meds, docsByMed, docByUrl, slotsByMed, confusable, index, keysByMed, singleTokenKeys, phonKeys, maxTokens, keyToId, brandsByMed };
}

// ---------------------------------------------------------------------------
// Name matching
// ---------------------------------------------------------------------------
function damerau(a, b, max) {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  const d = Array.from({ length: a.length + 1 }, (_, i) => [i, ...Array(b.length).fill(0)]);
  for (let j = 1; j <= b.length; j++) d[0][j] = j;
  for (let i = 1; i <= a.length; i++) {
    let rowMin = Infinity;
    for (let j = 1; j <= b.length; j++) {
      const c = a[i - 1] === b[j - 1] ? 0 : 1;
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
      rowMin = Math.min(rowMin, d[i][j]);
    }
    if (rowMin > max) return max + 1;
  }
  return d[a.length][b.length];
}

// A rough sound-alike spelling: "ibuprophen", "sertraleen" and "amoxisillin"
// land on the same string as the real name.
export function phon(s) {
  return String(s).toLowerCase()
    .replace(/ph/g, 'f').replace(/ck/g, 'k').replace(/c(?=[eiy])/g, 's').replace(/c/g, 'k')
    .replace(/q/g, 'k').replace(/x/g, 'ks').replace(/z/g, 's').replace(/th/g, 't').replace(/y/g, 'i')
    .replace(/ee|ea|ie/g, 'i').replace(/oo|ou/g, 'u').replace(/(.)\1+/g, '$1').replace(/e$/, '');
}

function fuzzyAllowance(len) {
  if (len >= 9) return 2;
  if (len >= 5) return 1;
  return 0;
}

// Returns { exact: [{key, ids, kinds}], fuzzy: [{token, key, ids, dist}] }
export function findNames(cat, question) {
  const toks = normalize(question).split(' ').filter(Boolean);
  const used = new Array(toks.length).fill(false);
  const exact = [];
  for (let n = cat.maxTokens; n >= 1; n--) {
    for (let i = 0; i + n <= toks.length; i++) {
      if (used.slice(i, i + n).some(Boolean)) continue;
      const key = toks.slice(i, i + n).join(' ');
      const e = cat.index.get(key);
      if (e) {
        exact.push({ key, ids: [...e.ids], kinds: [...e.kinds], display: e.display, at: i });
        for (let k = i; k < i + n; k++) used[k] = true;
      }
    }
  }
  // Two adjacent tokens written as one word ("nuro fen") or a hyphen dropped.
  for (let i = 0; i + 1 < toks.length; i++) {
    if (used[i] || used[i + 1]) continue;
    const e = cat.index.get(toks[i] + toks[i + 1]);
    if (e) { exact.push({ key: toks[i] + toks[i + 1], ids: [...e.ids], kinds: [...e.kinds], display: e.display, at: i }); used[i] = used[i + 1] = true; }
  }
  // Misspelt names. Each hit carries a confidence:
  //   sure:  within the edit allowance, or sounds exactly the same
  //   check: one edit past the allowance, or sounds nearly the same.
  //          These are never answered directly: the user is asked "Did you mean X?"
  const fuzzy = [];
  if (exact.length === 0) {
    toks.forEach((t, i) => {
      if (used[i] || STOP.has(t) || /\d/.test(t) || t.length < 5) return;
      if (isKeywordLike(t)) return; // "efects", "pregant", "tablit" are not names
      const max = fuzzyAllowance(t.length);
      const loose = t.length >= 7 ? max + 1 : max;
      let best = loose + 1; let hits = [];
      for (const k of cat.singleTokenKeys) {
        const dist = damerau(t, k, loose);
        if (dist < best) { best = dist; hits = [k]; } else if (dist === best && dist <= loose) hits.push(k);
      }
      const p = phon(t);
      const sounds = cat.phonKeys.filter(([, pk]) => pk === p).map(([k]) => k);
      const push = (k, dist, sure) => fuzzy.push({ token: t, key: k, ids: [...cat.index.get(k).ids], kinds: [...cat.index.get(k).kinds], display: cat.index.get(k).display, dist, sure });
      if (best <= max) { for (const k of hits) push(k, best, true); return; }
      if (sounds.length) { for (const k of sounds) push(k, best, true); return; }
      if (best <= loose) { for (const k of hits) push(k, best, false); return; }
      if (p.length >= 5) {
        let pb = 2; let ph = [];
        for (const [k, pk] of cat.phonKeys) {
          const d = damerau(p, pk, 1);
          if (d < pb) { pb = d; ph = [k]; } else if (d === pb && d <= 1) ph.push(k);
        }
        if (pb <= 1) for (const k of ph) push(k, max + 1, false);
      }
    });
  }
  return { exact, fuzzy };
}

// ---------------------------------------------------------------------------
// Turning a matched name into a medicine (or a group of salt forms)
// ---------------------------------------------------------------------------
function hasSlots(cat, id) { return (cat.slotsByMed.get(id) || []).length > 0; }

function saltVariants(cat, med) {
  const out = [];
  for (const m of cat.meds.values()) {
    if (m.id === med.id || !m.key.startsWith(med.key + '-')) continue;
    const rest = m.key.slice(med.key.length + 1).split('-');
    if (rest.length && rest.every((w) => SALTS.has(w))) out.push(m.id);
  }
  return out;
}

function baseKey(key) {
  const parts = key.split('-');
  while (parts.length > 1 && SALTS.has(parts[parts.length - 1])) parts.pop();
  return parts.join('-');
}

// -> { kind: 'one', group:[ids] } | { kind:'choose', ids:[...] } | { kind:'none' }
export function resolveIds(cat, ids, { expand = true } = {}) {
  let set = [...new Set(ids.map(Number))].filter((id) => cat.meds.has(id));
  if (!set.length) return { kind: 'none' };

  // 1. Shell medicines (no answers at all) stand in for their salt form.
  // Bare names stand in for their salt forms ("oxycodone" ->
  // oxycodone-hydrochloride), which is where Medsafe files the leaflets. If the
  // bare entry has a form the salts lack, that form is simply not offered: the
  // reply is "no information", never another medicine's answer.
  // A bare name that has answers of its own is a product in its own right
  // (Arrow-Tramadol is "Tramadol", Tramal SR is "Tramadol Hydrochloride"), so it
  // joins its salt forms instead of being replaced by them. Replacing it served
  // Tramal SR's slow-release answer to Arrow-Tramadol users, and Zyprexa
  // Relprevv's depot-injection dose to anyone asking about "olanzapine".
  if (expand) set = set.flatMap((id) => {
    const v = saltVariants(cat, cat.meds.get(id)).filter((x) => hasSlots(cat, x));
    if (!v.length) return [id];
    return hasSlots(cat, id) ? [id, ...v] : v;
  });
  set = [...new Set(set)];
  if (set.length > 1) {
    // Drop shells that still have nothing, if something real remains.
    const real = set.filter((id) => hasSlots(cat, id));
    if (real.length) set = real;
  }

  // 2. A brand listed under both a single ingredient and a combination that
  //    contains it ("Seretide" -> fluticasone + fluticasone-with-salmeterol) is
  //    the combination.
  if (set.length > 1) {
    const combos = set.filter((id) => COMBINATION_NAME.test(cat.meds.get(id).key));
    const singles = set.filter((id) => !combos.includes(id));
    if (combos.length === 1 && singles.every((s) => {
      const k = baseKey(cat.meds.get(s).key);
      return cat.meds.get(combos[0]).key.split('-with-').map(baseKey).includes(k);
    })) set = combos;
  }

  if (set.length === 1) return { kind: 'one', group: set };

  // 3. Salt forms of one base medicine, as long as no two of them offer the same
  //    dose form (metoprolol tartrate vs succinate are both tablets and differ
  //    in release: those must be asked, not merged).
  const bases = new Set(set.map((id) => baseKey(cat.meds.get(id).key)));
  if (bases.size === 1) {
    const formOwner = new Map(); let clash = false;
    for (const id of set) {
      for (const f of new Set((cat.slotsByMed.get(id) || []).map((s) => s.form_group))) {
        if (formOwner.has(f) && formOwner.get(f) !== id) clash = true;
        formOwner.set(f, id);
      }
    }
    if (!clash) return { kind: 'one', group: set };
  }
  return { kind: 'choose', ids: set };
}

// ---------------------------------------------------------------------------
// Forms
// ---------------------------------------------------------------------------
function brandForms(cat, group, brandKeys) {
  // Forms of the leaflets whose file name or Medsafe brand list carries the brand.
  const forms = new Set();
  for (const bk of brandKeys) {
    const first = bk.split(' ')[0];
    if (first.length < 4) continue;
    for (const id of group) {
      for (const d of cat.docsByMed.get(id) || []) {
        if (normalize(d.source_filename || '').replace(/ /g, '').includes(first)) forms.add(d.form_group);
      }
    }
    for (const f of BRAND_FORMS[bk] || BRAND_FORMS[first] || []) forms.add(f);
  }
  return forms;
}

function slotsFor(cat, group, intent) {
  return group.flatMap((id) => (cat.slotsByMed.get(id) || []).filter((s) => s.intent === intent));
}

// ---------------------------------------------------------------------------
// The route
// ---------------------------------------------------------------------------
// A chooser label that tells two entries of one drug apart by their brands.
function choiceLabel(cat, id) {
  const m = cat.meds.get(id);
  const name = m?.generic_name || m?.key || 'this medicine';
  const brands = (cat.brandsByMed?.get(id) || []).filter((b) => normalize(b) !== normalize(name)).slice(0, 2);
  return brands.length ? `${name} (${brands.join(', ')})` : name;
}

function medName(cat, group) {
  const m = cat.meds.get(group[0]);
  return m?.generic_name || m?.key || 'this medicine';
}

function out(route, extra) {
  return {
    route, medicine_key: null, intent: null, form_group: null, answer_id: null,
    refer_reason: null, source: null, options: [], text: '', suggested_key: null, ...extra,
  };
}

// ---------------------------------------------------------------------------
// Conversation context. The client sends the last few questions (`history`)
// and, optionally, what the last reply was about (`context`). Context only
// ever fills gaps in the new question; it never overrides what was typed.
// ---------------------------------------------------------------------------
const FOLLOW_UP = /^\s*(and|also|so|ok(ay)?|then|but)\b|\b(what|how) about\b|\bwhat if\b|\bsame (for|with)\b|\b(it|its|it'?s|this|that|them|they|these|those|this one|that one|the same)\b/i;
const PRONOUN = /\b(it|its|it'?s|this|that|them|they|these|those|this one|that one)\b/i;
const AFFIRM = /^\s*(yes|yeah|yea|yep|yup|ya|yes please|y|correct|right|that'?s (it|right|the one|correct)|that one|sure)\s*[.!]*\s*$/i;
const DENY = /^\s*(no|nope|nah|neither|none|wrong|not that one)\s*[.!]*\s*$/i;

function sameGroup(a, b) { return !!a && !!b && a.some((id) => b.includes(id)); }

function groupForKey(cat, key) {
  if (typeof key !== 'string' || !cat.keyToId.has(key)) return null;
  const id = cat.keyToId.get(key);
  const r = resolveIds(cat, [id]);
  return r.kind === 'one' ? r.group : [id];
}

// What the conversation so far was about: { group, brandKeys, intent, form, suggested }.
function priorContext(cat, req, history) {
  const c = req.context && typeof req.context === 'object' ? req.context : {};
  const prev = { group: null, brandKeys: [], intent: null, form: null, suggested: null };
  // From the questions, newest first.
  for (const h of [...history].reverse()) {
    if (h?.role !== 'user' || !h.text) continue;
    const text = String(h.text).slice(0, MAX_Q);
    const fixed = correctSpelling(text, { isName: (t) => cat.index.has(t) });
    const f = findNames(cat, text);
    if (!prev.intent) prev.intent = detectPatientIntent(text) || detectIntent(text) || detectPatientIntent(fixed) || detectIntent(fixed);
    if (f.exact.length) {
      const r = resolveIds(cat, f.exact[0].ids);
      if (r.kind === 'one') {
        prev.group = r.group;
        prev.brandKeys = f.exact.filter((e) => e.kinds.includes('brand')).map((e) => e.key);
        prev.form = detectForm(text) || detectForm(fixed);
      }
      break;
    }
    if (f.fuzzy.length) {
      const r = resolveIds(cat, [...new Set(f.fuzzy.flatMap((x) => x.ids))]);
      if (r.kind === 'one') prev.suggested = r.group;
      break;
    }
  }
  // The last reply's own context wins over what we can work out from the text.
  const g = groupForKey(cat, c.medicine_key);
  if (g) {
    if (!sameGroup(g, prev.group)) { prev.brandKeys = []; prev.form = null; }
    prev.group = g;
    if (ALL_INTENTS.includes(c.intent)) prev.intent = c.intent;
    if (FORM_GROUPS.includes(c.form_group)) prev.form = c.form_group;
  }
  const sg = groupForKey(cat, c.suggested_key);
  if (sg) prev.suggested = sg;
  return prev;
}

export async function answer(cat, store, req, { allowUnreviewed = false } = {}) {
  const lang = ['en', 'mi', 'sm', 'zh', 'to'].includes(req.lang) ? req.lang : 'en';
  const raw = String(req.question || '').slice(0, MAX_Q);
  const q = raw.replace(/\s+/g, ' ').trim();
  const history = Array.isArray(req.history) ? req.history.slice(-6) : [];
  const chosenForm = FORM_GROUPS.includes(req.form_group) ? req.form_group : null;
  const chosenIntent = ALL_INTENTS.includes(req.intent) ? req.intent : null;
  const chosenKey = typeof req.medicine_key === 'string' ? req.medicine_key : null;

  if (!q && !chosenKey) return out('ask_medicine', { text: T.askMedicineNone() });

  // A copy with misspelt keywords fixed ("sucide", "side efects"). Every rule
  // below runs on both copies; only the user's own words are ever matched
  // to a medicine name.
  const qc = correctSpelling(q, { isName: (t) => cat.index.has(t) });
  const either = (fn, ...a) => fn(q, ...a) || (qc !== q ? fn(qc, ...a) : null);

  // 1. Emergency, on the raw words and the corrected ones.
  const emg = either(classifyEmergency);
  if (emg) return out('emergency', { refer_reason: emg, text: T.emergency(emg) });

  // 2. Out of scope.
  const oos = either(classifyOutOfScope);
  if (oos) return out('out_of_scope', { refer_reason: oos, text: T.outOfScope(oos) });

  const prev = priorContext(cat, req, history);

  // "Did you mean paracetamol?" -> "yes".
  if (!chosenKey && prev.suggested && AFFIRM.test(q)) {
    return answer(cat, store, {
      ...req, question: '', medicine_key: cat.meds.get(prev.suggested[0]).key,
      intent: chosenIntent || prev.intent || undefined, context: null,
      history: history.slice(0, -1),
    }, { allowUnreviewed });
  }
  if (!chosenKey && prev.suggested && DENY.test(q)) return out('ask_medicine', { text: T.askMedicineNone() });

  // 3. Names in this question.
  let found = findNames(cat, q);
  const distinctExact = () => {
    const groups = found.exact.map((e) => resolveIds(cat, e.ids));
    return groups;
  };
  let resolved = distinctExact();
  const exactGroups = resolved.filter((r) => r.kind === 'one').map((r) => r.group.join(','));
  const namedCount = new Set(exactGroups).size + resolved.filter((r) => r.kind === 'choose').length;
  // "can I take it with ibuprofen?" after asking about paracetamol is about two
  // medicines; "can I take it with food?" is about one.
  const namesHere = found.exact.length || found.fuzzy.length;
  const carriedToo = prev.group && (!namesHere ||
    (PRONOUN.test(q) && !resolved.some((r) => r.kind === 'one' && sameGroup(r.group, prev.group))));
  const medicineCount = namedCount + (carriedToo ? 1 : 0);

  // 4. Refer (needs to know how many medicines are in play).
  let ref = either(classifyRefer, { medicineCount });
  // A leaflet answer exists for some of these: one medicine plus alcohol
  // ("is it ok to drink on metronidazole?"), or how to stop safely. Try the
  // answer first; the referral is kept and used if there is none.
  let deferredRefer = null;
  if ((ref === 'interaction' && medicineCount === 1 && either((x) => ALCOHOL.test(x)) && !OTHER_SUBSTANCE.test(q)) ||
      (ref === 'stopping' && either((x) => STOP_INFO.test(x)))) {
    deferredRefer = ref; ref = null;
  }
  // "Why do my tablets look different?" - a reviewed Pharmac brand-change
  // explainer can answer it; anything personal stays a referral.
  let brandQuestion = false;
  if (ref === 'switching' && medicineCount === 1 && either((x) => BRAND_INFO.test(x)) && !BRAND_PERSONAL.test(q)) {
    deferredRefer = ref; ref = null; brandQuestion = true;
  }
  if (!ref && !deferredRefer && either((x) => BRAND_INFO.test(x)) && !BRAND_PERSONAL.test(q)) brandQuestion = true;
  if (ref) {
    const g = resolved.find((r) => r.kind === 'one');
    return out('refer', {
      refer_reason: ref,
      text: T.refer(ref, g && medicineCount === 1 ? medName(cat, g.group) : null),
    });
  }

  // 5. Which medicine?
  let group = null; let brandKeys = [];
  if (chosenKey && cat.keyToId.has(chosenKey)) {
    const r = resolveIds(cat, [cat.keyToId.get(chosenKey)]);
    group = r.kind === 'one' ? r.group : [cat.keyToId.get(chosenKey)];
  } else if (namedCount >= 2) {
    const ids = [...new Set(resolved.flatMap((r) => (r.kind === 'one' ? r.group : r.ids)))];
    return out('ask_medicine', { text: T.askMedicineChoose(ids.map((id) => choiceLabel(cat, id))), options: ids.map((id) => ({ medicine_key: cat.meds.get(id).key, label: choiceLabel(cat, id) })) });
  } else if (found.exact.length) {
    let r = resolved[0];
    const bks = found.exact.filter((e) => e.kinds.includes('brand')).map((e) => e.key);
    // Only a name that is purely a brand picks one entry: "tramadol" is also a
    // brand word (Arrow-Tramadol) but a person typing it means the drug.
    const pureBrands = found.exact.filter((e) => e.kinds.includes('brand') && !e.kinds.includes('generic')).map((e) => e.key);
    if (r.kind === 'choose' && pureBrands.length) {
      const bks = pureBrands;
      // The whole brand first ("rubifen la" -> RubifenLA.pdf, not Rubifen.pdf),
      // then its first word.
      const ownBy = (part) => r.ids.filter((id) => (cat.docsByMed.get(id) || []).some((d) =>
        bks.some((bk) => normalize(d.source_filename || '').replace(/ /g, '').includes(part(bk)))));
      let own = ownBy((bk) => bk.replace(/ /g, ''));
      if (!own.length || own.length === r.ids.length) own = ownBy((bk) => bk.split(' ')[0]);
      if (own.length && own.length < r.ids.length) r = resolveIds(cat, own, { expand: false });
    }
    // "tramadol or trazodone": one name known, the other not. Don't answer
    // for the one we happened to recognise.
    const qn = normalize(q).split(' ');
    const orAt = qn.indexOf('or');
    if (orAt > 0 && r.kind === 'one') {
      const around = [qn[orAt - 1], qn[orAt + 1]].filter(Boolean);
      const unknown = around.filter((t) => t.length >= 5 && !STOP.has(t) && !cat.index.has(t) && !found.exact.some((e) => e.key.split(' ').includes(t)));
      if (unknown.length) {
        return out('ask_medicine', { text: T.askMedicineConfirm(medName(cat, r.group)), options: [{ medicine_key: cat.meds.get(r.group[0]).key, label: medName(cat, r.group) }] });
      }
    }
    // A stated form can settle it: of diclofenac sodium and potassium, only one
    // comes as a suppository.
    const sf = chosenForm || detectForm(qc) || detectForm(q);
    if (r.kind === 'choose' && sf) {
      const withForm = r.ids.filter((id) => (cat.slotsByMed.get(id) || []).some((x) => x.form_group === sf));
      if (withForm.length === 1) r = { kind: 'one', group: withForm };
    }
    if (r.kind === 'choose') {
      return out('ask_medicine', { text: T.askMedicineChoose(r.ids.map((id) => choiceLabel(cat, id))), options: r.ids.map((id) => ({ medicine_key: cat.meds.get(id).key, label: choiceLabel(cat, id) })) });
    }
    group = r.group;
    brandKeys = found.exact.filter((e) => e.kinds.includes('brand')).map((e) => e.key);
  } else if (found.fuzzy.length) {
    const ids = [...new Set(found.fuzzy.flatMap((f) => f.ids))];
    const r = resolveIds(cat, ids);
    const best = Math.min(...found.fuzzy.map((f) => f.dist));
    const tokens = new Set(found.fuzzy.map((f) => f.token));
    const typed = [...tokens][0];
    const confusable = r.kind === 'one' && r.group.some((id) => [...(cat.confusable.get(id) || [])].some((pid) =>
      (cat.keysByMed.get(pid) || []).some((k) => !k.includes(' ') && damerau(typed, k, best + 1) <= best + 1)));
    const sure = found.fuzzy.every((f) => f.sure);
    if (r.kind === 'one' && tokens.size === 1 && !confusable && sure && best <= 2) {
      group = r.group;
      brandKeys = found.fuzzy.filter((f) => f.kinds.includes('brand')).map((f) => f.key);
    } else {
      const opts = r.kind === 'one' ? r.group.slice(0, 1) : (r.ids || ids).slice(0, 5);
      const ask = (chosenIntent || detectIntent(qc) || detectIntent(q));
      return out('ask_medicine', {
        text: opts.length === 1 ? T.askMedicineConfirm(cat.meds.get(opts[0]).generic_name) : T.askMedicineChoose(opts.map((id) => cat.meds.get(id).generic_name)),
        options: opts.map((id) => ({ medicine_key: cat.meds.get(id).key, label: cat.meds.get(id).generic_name, ...(ask ? { intent: ask } : {}) })),
        suggested_key: opts.length === 1 ? cat.meds.get(opts[0]).key : null,
      });
    }
  } else {
    // Nothing named here: carry the medicine over from the conversation.
    if (prev.group) { group = prev.group; brandKeys = prev.brandKeys; }
    if (!group) {
      // A word that looks like a name we don't know ("Lipitor", "Ozempic"):
      // say we don't recognise it, rather than "which medicine?".
      const nameLike = normalize(q).split(' ').some((t) => t.length >= 4 && /^[a-z]+$/.test(t) && !STOP.has(t));
      if (hasExplicitIntent(q) && !nameLike) return out('ask_medicine', { text: T.askMedicineNone() });
      return out('no_match', { text: T.noMatch() });
    }
  }

  const name = medName(cat, group);
  const keyOf = (id) => cat.meds.get(id).key;
  const referNow = (reason) => out('refer', { medicine_key: keyOf(group[0]), refer_reason: reason, text: T.refer(reason, name) });

  // Brand-change explainer (Pharmac notice), only when one is live.
  if (brandQuestion && store.getBrandSwitch) {
    const bs = await store.getBrandSwitch(group, { allowUnreviewed });
    if (bs) {
      const draft = !bs.reviewed_at;
      return out('brand_switch', {
        medicine_key: keyOf(group[0]), intent: 'brand_switch', draft, medicine_name: name,
        source: { url: bs.notice_url, filename: null, date: bs.notice_fetched_at ? String(bs.notice_fetched_at).slice(0, 10) : null, date_kind: 'retrieved', reviewed_at: bs.reviewed_at || null, publisher: 'Pharmac' },
        text: [draft ? '[UNREVIEWED DRAFT: staging only, not checked by a pharmacist]' : null, bs.explainer.trim(),
          `Source: Pharmac, "${bs.notice_title}".`].filter(Boolean).join('\n\n'),
      });
    }
    if (deferredRefer) return referNow(deferredRefer);
  }

  const sameAsBefore = sameGroup(group, prev.group);
  const statedFormHere = chosenForm || detectForm(qc) || detectForm(q);

  // 6. Intent. A follow-up ("what about the liquid?", "and for ibuprofen?")
  //    keeps the question type from before.
  let intent = chosenIntent || detectPatientIntent(qc) || detectPatientIntent(q) || detectIntent(qc) || detectIntent(q);
  if (!intent && prev.intent && !chosenKey) {
    // A reply to "which medicine?" that is just the name ("prednisone").
    const justAName = !prev.group && normalize(q).split(' ').filter((t) => !STOP.has(t)).length <= 3 &&
      (found.exact.length > 0 || found.fuzzy.length > 0);
    const followUp = FOLLOW_UP.test(q) || (sameAsBefore && !!statedFormHere) || justAName;
    if (followUp) intent = prev.intent;
  }
  if (!intent) {
    return out('ask_intent', {
      medicine_key: keyOf(group[0]), text: T.askIntent(name),
      options: INTENTS.map((i) => ({ intent: i, medicine_key: keyOf(group[0]) })),
    });
  }

  // 7. Form.
  const isServable = (s) => !s.is_stale && (s.reviewed || allowUnreviewed);
  let slots = slotsFor(cat, group, intent);
  if (PATIENT_INTENTS.includes(intent) && !slots.some(isServable)) {
    // No live answer of this type: the core answer that covers it, or the
    // referral this question would have had, or "not available".
    if (FALLBACK[intent]) { intent = FALLBACK[intent]; slots = slotsFor(cat, group, intent); }
    else if (deferredRefer) return referNow(deferredRefer);
    else if (!slots.length) return out('unavailable', { medicine_key: keyOf(group[0]), intent, text: T.unavailable(name, 'none') });
  }
  const allForms = [...new Set(slots.map((s) => s.form_group))];
  const isPatient = PATIENT_INTENTS.includes(intent);
  const medForms = new Set(group.flatMap((id) => (cat.slotsByMed.get(id) || []).map((s) => s.form_group)));
  // A form carries over only for the same medicine, and only if this question
  // doesn't name a brand of its own.
  const carriedForm = !statedFormHere && sameAsBefore && !found.exact.some((e) => e.kinds.includes('brand')) &&
    prev.form && (allForms.includes(prev.form) || (isPatient && medForms.has(prev.form))) ? prev.form : null;
  const statedForm = statedFormHere || carriedForm;
  const bForms = brandForms(cat, group, brandKeys);
  const brandForm = bForms.size === 1 ? [...bForms][0] : null;

  const pickSlot = (form) => {
    const c = slots.filter((s) => s.form_group === form && (!lang || s.lang === lang || s.lang === 'en'));
    const pref = c.find((s) => s.lang === lang && isServable(s)) || c.find((s) => s.lang === 'en' && isServable(s));
    return { slot: pref || null, any: c[0] || null };
  };

  let form = null;
  if (statedForm) form = statedForm;
  else if (brandForm) form = brandForm;
  // A patient-question answer exists for only some forms of many medicines
  // (amoxicillin: alcohol answer from the injection leaflet only). Never let
  // "only one form has an answer" pick the form for someone holding another:
  // auto-pick only when the medicine itself comes in that one form.
  else if (allForms.length === 1 && !(isPatient && [...medForms].some((f) => f !== allForms[0]))) form = allForms[0];
  else if (intent === 'used_for') {
    // What a medicine is for does not depend on its form: show any live one.
    const order = ['oral_solid', 'oral_liquid', 'inhaled', 'topical', 'eye_ear', 'nasal', 'injection'];
    const live = allForms.filter((f) => pickSlot(f).slot).sort((a, b) => order.indexOf(a) - order.indexOf(b));
    form = live[0] || allForms[0] || null;
  }

  const groupKey = keyOf(group[0]);
  if (!allForms.length) {
    return out('unavailable', { medicine_key: groupKey, intent, text: T.unavailable(name, 'none') });
  }
  if (!form) {
    // For a patient question, ask about every form the medicine comes in, not
    // just the forms that happen to have this answer.
    const forms = [...(isPatient ? medForms : allForms)].sort((a, b) => FORM_GROUPS.indexOf(a) - FORM_GROUPS.indexOf(b));
    return out('ask_form', {
      medicine_key: groupKey, intent, text: T.askForm(name, forms),
      options: forms.map((f) => ({ form_group: f, intent, medicine_key: groupKey })),
    });
  }
  if (isPatient && !allForms.includes(form)) {
    // No answer of this type for the form they have: the core answer that
    // covers it for THAT form, or the referral, or "not available". Never
    // another form's answer.
    if (FALLBACK[intent]) {
      intent = FALLBACK[intent]; slots = slotsFor(cat, group, intent);
      if (!slots.some((x) => x.form_group === form)) {
        return out('unavailable', { medicine_key: groupKey, intent, form_group: form, text: T.unavailable(name, 'form') });
      }
    } else if (deferredRefer) return referNow(deferredRefer);
    else return out('unavailable', { medicine_key: groupKey, intent, form_group: form, text: T.unavailable(name, 'form') });
  }
  if (!slots.some((x) => x.form_group === form)) {
    return out('unavailable', { medicine_key: groupKey, intent, form_group: form, text: T.unavailable(name, 'form') });
  }

  const { slot, any: anySlot } = pickSlot(form);
  if (!slot) {
    const why = anySlot?.is_stale ? 'stale' : 'unreviewed';
    return out('unavailable', { medicine_key: keyOf(anySlot?.medicine_id ?? group[0]), intent, form_group: form, text: T.unavailable(name, why) });
  }

  // 8. Fetch the body. In production this goes through RLS, so an unreviewed
  //    or stale row comes back empty even if the catalog said otherwise.
  const row = await store.getAnswer(slot.id, { allowUnreviewed });
  if (!row || !row.body || row.is_stale || (!row.reviewed_at && !allowUnreviewed)) {
    return out('unavailable', { medicine_key: keyOf(slot.medicine_id), intent, form_group: form, text: T.unavailable(name, 'unreviewed') });
  }

  const doc = cat.docByUrl.get(slot.source_url) || {};
  const date = doc.cmi_version_date || (doc.fetched_at ? String(doc.fetched_at).slice(0, 10) : null);
  const draft = !row.reviewed_at;
  const note = T.translationNote(lang !== slot.lang ? lang : 'en');
  // A medicine with no consumer leaflet may be answered from its Medsafe Data
  // Sheet (the document written for doctors and pharmacists). Say so, every
  // time, and say whether our pharmacist has checked the wording.
  const isDataSheet = doc.source_type === 'datasheet';
  const fileLabel = (doc.source_filename || '').replace(/^DS_/, '') || (isDataSheet ? 'data sheet' : 'leaflet');
  const dated = doc.cmi_version_date ? 'dated ' + doc.cmi_version_date : 'retrieved ' + date;
  const sourceLine = isDataSheet
    ? `Source: Medsafe Data Sheet (${fileLabel}), ${dated}. There is no consumer leaflet for this medicine, so this was written in plain words from the document for health professionals.`
    : `Source: Medsafe Consumer Medicine Information (${fileLabel}), ${dated}.`;
  const dsLabel = isDataSheet
    ? (row.reviewed_at
      ? 'This comes from the Medsafe data sheet and has been checked by our pharmacist.'
      : 'This hasn’t been checked by our pharmacist yet. It comes from the Medsafe data sheet, so please check with your pharmacist or doctor before acting on it.')
    : null;
  const text = [
    draft ? '[UNREVIEWED DRAFT: staging only, not checked by a pharmacist]' : null,
    dsLabel,
    row.body.trim(),
    note || null,
    sourceLine,
  ].filter(Boolean).join('\n\n');

  const extras = store.getExtras ? await store.getExtras(group, { allowUnreviewed }).catch(() => null) : null;
  return out('answer', {
    extras: extras || { healthify: [], brand_switch: null },
    medicine_key: keyOf(slot.medicine_id), intent, form_group: form, answer_id: slot.id,
    source: {
      url: slot.source_url, filename: doc.source_filename || null, date,
      date_kind: doc.cmi_version_date ? (isDataSheet ? 'data_sheet' : 'leaflet') : 'retrieved',
      kind: isDataSheet ? 'data_sheet' : 'cmi',
      reviewed_at: row.reviewed_at || null,
    },
    draft, lang: slot.lang, text,
    medicine_name: name,
  });
}
