// Medicine change alerts: the feed the phone downloads (the same for everyone)
// and the words shown for each kind. The phone matches the feed against its
// own medicine list (src/changeAlerts.js), so no medicine name is ever sent.

const fmt = (d) => {
  const x = new Date(d);
  return Number.isNaN(x.getTime()) ? '' : x.toLocaleDateString('en-NZ', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Pacific/Auckland' });
};

export const ALERT_TEXT = {
  leaflet_updated: (med, product, date) => `Medsafe published an updated leaflet for ${med}${product ? ` (${product})` : ''}` +
    `${date ? ` around ${date}` : ''}. This usually doesn’t mean your medicine has changed. ` +
    'Pill-AI’s answers about it are being re-checked by our pharmacist. If you have questions, ask your pharmacist.',
  leaflet_withdrawn: (med, product, date) => `The Medsafe leaflet for ${med}${product ? ` (${product})` : ''} is no longer listed` +
    `${date ? ` (noticed ${date})` : ''}. This on its own doesn’t mean your medicine has stopped. ` +
    'Keep taking it as prescribed, and ask your pharmacist if you have questions.',
  brand_change: (med) => `The funded brand of ${med} is changing.`,
};

// names: every name the app knows for the medicine (normalized), so the phone
// can match "Panadol" or "paracetamol 500 mg" without asking the server.
export function buildFeed(cat, { leaflets, brands }, now = new Date()) {
  const namesOf = (id) => [...new Set(cat.keysByMed.get(Number(id)) || [])];
  const medName = (id) => cat.meds.get(Number(id))?.generic_name || 'your medicine';
  const out = [];
  for (const c of leaflets) {
    if (!cat.meds.has(Number(c.medicine_id))) continue;
    const f = ALERT_TEXT[c.kind];
    if (!f) continue;
    out.push({
      id: `l${c.id}`, kind: c.kind, medicine_id: Number(c.medicine_id), medicine: medName(c.medicine_id),
      date: c.detected_on, at: c.created_at, source_url: c.source_url || null,
      text: f(medName(c.medicine_id), c.product, fmt(c.detected_on)), names: namesOf(c.medicine_id),
    });
  }
  for (const b of brands) {
    if (!cat.meds.has(Number(b.medicine_id)) || !b.reviewed_at || !b.explainer) continue;
    out.push({
      id: `b${b.id}`, kind: 'brand_change', medicine_id: Number(b.medicine_id), medicine: medName(b.medicine_id),
      date: b.reviewed_at, at: b.reviewed_at, source_url: b.notice_url || null,
      old_brand: b.old_brand || null, new_brand: b.new_brand || null, change_window: b.change_window || null,
      // explainer: pharmacist-reviewed text written from the Pharmac notice
      text: `${ALERT_TEXT.brand_change(medName(b.medicine_id))} ${b.explainer}`, names: namesOf(b.medicine_id),
    });
  }
  out.sort((x, y) => String(y.at).localeCompare(String(x.at)));
  return { as_of: now.toISOString(), changes: out };
}
