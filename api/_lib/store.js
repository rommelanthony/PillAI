// Supabase data access over PostgREST (no SDK needed).
//
// Production uses the publishable (anon) key, so Row Level Security decides
// what can be read: `answers` only returns rows with reviewed_at set and
// is_stale false. The catalog of answer *slots* (which medicine/intent/form
// rows exist, no bodies) comes from the security-definer function
// public.answer_slots(), so the app can tell "not reviewed yet" from "no
// leaflet" without being able to read an unreviewed body.

const PAGE = 1000;

export function restStore({ url, key }) {
  if (!url || !key) throw new Error('SUPABASE_URL and a Supabase key are required');
  const base = url.replace(/\/$/, '') + '/rest/v1';
  const headers = { apikey: key, Authorization: `Bearer ${key}` };

  async function getAll(path) {
    const rows = [];
    for (let from = 0; ; from += PAGE) {
      const r = await fetch(`${base}/${path}`, {
        headers: { ...headers, 'Range-Unit': 'items', Range: `${from}-${from + PAGE - 1}` },
      });
      if (!r.ok && r.status !== 206) throw new Error(`Supabase ${path.split('?')[0]}: HTTP ${r.status}`);
      const page = await r.json();
      rows.push(...page);
      if (page.length < PAGE) return rows;
    }
  }

  return {
    async loadCatalog() {
      const [medicines, names, docs, confusables, slots] = await Promise.all([
        getAll('medicines?select=id,key,generic_name,is_active&order=id'),
        getAll('medicine_names?select=medicine_id,name,kind&order=id'),
        getAll('cmi_documents?select=id,medicine_id,source_url,source_filename,form_group,cmi_version_date,fetched_at,withdrawn_at,source_type&order=id'),
        getAll('confusable_pairs?select=a_id,b_id'),
        getAll('rpc/answer_slots?select=*&order=id'),
      ]);
      return { medicines, names, docs, confusables, slots };
    },
    async getAnswer(id) {
      const r = await fetch(`${base}/answers?id=eq.${Number(id)}&select=id,body,reviewed_at,is_stale,lang`, { headers });
      if (!r.ok) return null;
      const [row] = await r.json();
      return row || null;
    },
    // Healthify links (secondary, link-only) and the latest Pharmac brand
    // change for a medicine group. RLS returns reviewed rows only; with the
    // staging service key, unreviewed rows are filtered here unless allowed.
    async getExtras(ids, { allowUnreviewed = false } = {}) {
      const list = ids.map(Number).join(',');
      const r = await fetch(`${base}/secondary_links?medicine_id=in.(${list})&select=url,title,label,reviewed_at&order=match_kind,url`, { headers });
      const links = r.ok ? await r.json() : [];
      const seen = new Set();
      const healthify = links.filter((l) => (l.reviewed_at || allowUnreviewed) && !seen.has(l.url) && seen.add(l.url))
        .map(({ url, title, label, reviewed_at }) => ({ url, title, label, draft: !reviewed_at }));
      const brand_switch = await this.getBrandSwitch(ids, { allowUnreviewed });
      return { healthify, brand_switch };
    },
    async getBrandSwitch(ids, { allowUnreviewed = false } = {}) {
      const list = ids.map(Number).join(',');
      const r = await fetch(`${base}/brand_switches?medicine_id=in.(${list})&select=old_brand,new_brand,product,change_window,explainer,notice_url,notice_title,notice_fetched_at,reviewed_at&order=notice_fetched_at.desc`, { headers });
      const rows = r.ok ? await r.json() : [];
      return rows.find((b) => b.reviewed_at || allowUnreviewed) || null;
    },
    // Learn quiz, through public.quiz_questions_for(): approved questions,
    // plus unchecked ones while the owner's quiz_serve_unreviewed switch is on.
    // Each row says whether a pharmacist has checked it.
    async getQuizQuestions(ids) {
      const r = await fetch(`${base}/rpc/quiz_questions_for`, {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({ med_ids: ids.map(Number) }),
      });
      if (!r.ok) throw new Error(`Supabase quiz_questions_for: HTTP ${r.status}`);
      return r.json();
    },
    // Interaction checker, through public.interactions_for(): every pair of
    // these medicines one leaflet names the other. Only pharmacist-approved
    // rows carry a quote; the rest come back as checked: false with no text.
    async getInteractions(ids) {
      const r = await fetch(`${base}/rpc/interactions_for`, {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({ med_ids: ids.map(Number) }),
      });
      if (!r.ok) throw new Error(`Supabase interactions_for: HTTP ${r.status}`);
      return r.json();
    },
    // Change alerts feed: the same for everyone, so no medicine is named in
    // the request. Leaflet changes from the weekly refresh, and brand changes
    // a pharmacist has reviewed (RLS hides the rest).
    async getChanges(sinceIso) {
      const since = encodeURIComponent(sinceIso);
      const [leaflets, brands] = await Promise.all([
        fetch(`${base}/medicine_changes?created_at=gt.${since}&select=id,medicine_id,kind,product,source_url,detected_on,created_at&order=created_at.desc&limit=500`, { headers }),
        fetch(`${base}/brand_switches?reviewed_at=gt.${since}&select=id,medicine_id,old_brand,new_brand,product,change_window,explainer,notice_url,reviewed_at&order=reviewed_at.desc&limit=200`, { headers }),
      ]);
      if (!leaflets.ok) throw new Error(`Supabase medicine_changes: HTTP ${leaflets.status}`);
      return { leaflets: await leaflets.json(), brands: brands.ok ? await brands.json() : [] };
    },
    async logQuestion(entry) {
      // Only the shape of the query: never the text, never a user id.
      await fetch(`${base}/question_log`, {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json', Prefer: 'return=minimal' },
        body: JSON.stringify(entry),
      });
    },
  };
}
