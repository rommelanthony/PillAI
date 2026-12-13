// Medicine info cards: missed-dose help, new-medicine welcome cards and
// brand-change explainers for the My medicines screen.
//
// The phone downloads ONE feed, the same for everyone (/api/cards), and keeps
// only the medicines saved on it (src/health/medInfo.js). The request never
// names a medicine.
//
// Every text here is an answer body or a Pharmac brand explainer, written from
// the Medsafe leaflet (or Pharmac notice) and served under the same rules as
// the chat: in production only pharmacist-reviewed, non-stale rows (RLS
// enforces it); unreviewed drafts only on staging, marked as drafts. Nothing is
// written or reworded here.

import { FORM_LABELS } from './text.js';

export const CARD_INTENTS = ['missed_dose', 'used_for', 'how_to_take', 'first_week'];
const FORM_ORDER = ['oral_solid', 'oral_liquid', 'sublingual', 'inhaled', 'nasal', 'topical', 'eye_ear', 'rectal_vaginal', 'injection', 'multiple', 'other', 'unknown'];

function sourceOf(cat, url) {
  const doc = cat.docByUrl.get(url) || {};
  const isDataSheet = doc.source_type === 'datasheet';
  const date = doc.cmi_version_date || (doc.fetched_at ? String(doc.fetched_at).slice(0, 10) : null);
  return {
    url: url || null,
    kind: isDataSheet ? 'data_sheet' : 'cmi',
    filename: (doc.source_filename || '').replace(/^DS_/, '') || null,
    date,
    date_kind: doc.cmi_version_date ? 'leaflet' : 'retrieved',
  };
}

/**
 * @param cat      catalog from buildCatalog()
 * @param answers  answer rows {id, medicine_id, intent, form_group, lang, body, reviewed_at, is_stale, source_url}
 * @param brands   brand_switches rows, newest first
 * -> { as_of, meds: [{ id, medicine, names[], facts: {intent: [{form, form_label, text, draft, source}]},
 *                      pending: {intent: 'unreviewed'|'stale'}, brand }] }
 */
export function buildCards(cat, { answers = [], brands = [] }, { allowUnreviewed = false, now = new Date() } = {}) {
  const servable = (a) => a && a.body && !a.is_stale && (a.lang || 'en') === 'en' && (a.reviewed_at || allowUnreviewed);
  const byMed = new Map();
  const entry = (id) => {
    if (!byMed.has(id)) byMed.set(id, { facts: {}, pending: {}, brand: null });
    return byMed.get(id);
  };

  for (const a of answers) {
    const id = Number(a.medicine_id);
    if (!cat.meds.has(id) || !CARD_INTENTS.includes(a.intent) || !servable(a)) continue;
    const e = entry(id);
    (e.facts[a.intent] ||= []).push({
      form: a.form_group || 'unknown',
      form_label: FORM_LABELS[a.form_group] || FORM_LABELS.unknown,
      text: String(a.body).trim(),
      draft: !a.reviewed_at,
      source: sourceOf(cat, a.source_url),
    });
  }

  // Slots that exist but can't be shown: the phone says "not checked yet"
  // (or "out of date") instead of "no leaflet information".
  for (const [id, slots] of cat.slotsByMed) {
    if (!cat.meds.has(id)) continue;
    for (const s of slots) {
      if (!CARD_INTENTS.includes(s.intent) || (s.lang || 'en') !== 'en') continue;
      const e = entry(id);
      if (e.facts[s.intent]?.length) continue;
      if (!e.pending[s.intent] || e.pending[s.intent] === 'stale') e.pending[s.intent] = s.is_stale ? 'stale' : 'unreviewed';
    }
  }

  for (const b of brands) {
    const id = Number(b.medicine_id);
    if (!cat.meds.has(id) || !b.explainer || !(b.reviewed_at || allowUnreviewed)) continue;
    const e = entry(id);
    if (e.brand) continue; // newest first: keep the latest
    e.brand = {
      old_brand: b.old_brand || null, new_brand: b.new_brand || null, product: b.product || null,
      change_window: b.change_window || null, text: String(b.explainer).trim(), draft: !b.reviewed_at,
      source: { url: b.notice_url || null, title: b.notice_title || null, publisher: 'Pharmac',
        date: b.notice_fetched_at ? String(b.notice_fetched_at).slice(0, 10) : null, date_kind: 'retrieved' },
    };
  }

  // Every active medicine is listed, even with nothing to show, so the phone
  // can tell "no checked information" apart from "not a medicine we know", and
  // so a name shared by two medicines is always seen as ambiguous.
  for (const id of cat.meds.keys()) entry(id);
  const meds = [];
  for (const [id, e] of byMed) {
    for (const list of Object.values(e.facts)) list.sort((x, y) => FORM_ORDER.indexOf(x.form) - FORM_ORDER.indexOf(y.form));
    const m = cat.meds.get(id);
    meds.push({ id, medicine: m.generic_name || m.key, names: [...new Set(cat.keysByMed.get(id) || [])], ...e });
  }
  meds.sort((a, b) => a.id - b.id);
  return { as_of: now.toISOString(), meds };
}
