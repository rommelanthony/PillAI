// My medicines: the list kept on this phone, the medicine checker (what the
// Medsafe leaflets say about taking them together) and change alerts.
import React, { useEffect, useState } from 'react';
import { apiUrl } from './apiBase.js';
import { getMyMeds, addMyMed, removeMyMed, getOwnMedNames } from './myMeds.js';
import { loadAlerts, dismissAlert } from './changeAlerts.js';

const STATUS_LABEL = {
  same_medicine: '⚠️ Same medicine',
  mentioned: '⚠️ Leaflet mentions this',
  known_risk: '⚠️ Pharmacist-checked warning',
  pending: '⏳ Not checked yet',
  no_leaflet: 'ℹ️ No leaflet to check',
  not_found: 'ℹ️ Not named in the leaflets',
};

const box = { border: '1px solid #ddd', borderRadius: 10, padding: '10px 12px', margin: '8px 0', textAlign: 'left' };
const small = { fontSize: '0.85em', opacity: 0.8 };

// Shares the Track tab with My medicines (src/health, PR #4) and reads its list too.
export function MyMedsCard({ refreshKey = 0 }) {
  const [meds, setMeds] = useState(getMyMeds());
  const [newMed, setNewMed] = useState('');
  const [alerts, setAlerts] = useState([]);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // A reminder saved elsewhere in the app adds to the list.
  useEffect(() => { setMeds(getMyMeds()); }, [refreshKey]);

  useEffect(() => {
    let live = true;
    loadAlerts().then((a) => { if (live) setAlerts(a); });
    return () => { live = false; };
  }, [meds]);

  function add() {
    if (!newMed.trim()) return;
    setMeds([...addMyMed(newMed)]);
    setNewMed('');
    setResult(null);
  }
  function remove(m) {
    setMeds([...removeMyMed(m)]);
    setResult(null);
  }
  function dismiss(id) {
    dismissAlert(id);
    setAlerts((a) => a.filter((x) => x.id !== id));
  }

  async function check() {
    setLoading(true); setError(''); setResult(null);
    try {
      const r = await fetch(apiUrl('/api/interactions'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        // this list plus the person's own medicines in My medicines (not a caregiver's)
        body: JSON.stringify({ medicines: getOwnMedNames() }),
      });
      const data = await r.json();
      if (data.status === 'error' || data.status === 'off') throw new Error(data.message);
      setResult(data);
    } catch (e) {
      setError(String(e.message || 'The medicine checker isn’t available right now. Please ask your pharmacist.'));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="card my-meds-card">
      <h3>🔍 Medicine checker and updates</h3>
      <p style={small}>Kept only on this phone.</p>

      {alerts.length > 0 && (
        <div style={{ ...box, borderColor: '#e0a800', background: '#fff8e1' }} role="status">
          <strong>📰 Updates about your medicines</strong>
          {alerts.map((a) => (
            <div key={a.id} style={{ marginTop: 8 }}>
              <div style={small}>{a.mine}</div>
              <div>{a.text}</div>
              <div style={{ display: 'flex', gap: 12, marginTop: 4 }}>
                {a.source_url && (
                  <a href={a.source_url} target="_blank" rel="noopener noreferrer">
                    {a.kind === 'brand_change' ? 'Pharmac notice' : 'Medsafe leaflet'}
                  </a>
                )}
                <button type="button" onClick={() => dismiss(a.id)} style={{ fontSize: '0.85em' }}>Got it</button>
              </div>
            </div>
          ))}
          <p style={{ ...small, marginTop: 8 }}>Matched on your phone. Pill-AI doesn’t see your medicines.</p>
        </div>
      )}

      <ul style={{ listStyle: 'none', padding: 0, margin: '8px 0' }}>
        {meds.map((m) => (
          <li key={m} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '4px 0' }}>
            <span>{m}</span>
            <button type="button" aria-label={`Remove ${m}`} onClick={() => remove(m)}>✕</button>
          </li>
        ))}
        {!meds.length && <li style={small}>No medicines yet. Set a reminder or add one below.</li>}
      </ul>

      {(() => {
        const extra = getOwnMedNames().filter((n) => !meds.some((m) => m.toLowerCase() === n.toLowerCase()));
        return extra.length ? <p style={small}>Also checked, from My medicines: {extra.join(', ')}</p> : null;
      })()}

      <div style={{ display: 'flex', gap: 8 }}>
        <input type="text" placeholder="Add a medicine, e.g. Panadol" value={newMed}
          onChange={(e) => setNewMed(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && add()}
          style={{ flex: 1 }} />
        <button type="button" onClick={add} disabled={!newMed.trim()}>Add</button>
      </div>

      <button className="send-button" type="button" onClick={check} disabled={getOwnMedNames().length < 2 || loading}
        style={{ marginTop: 12 }}>
        {loading ? 'Checking…' : '🔍 Check my medicines together'}
      </button>
      <p style={small}>Your medicine names are sent only for this check and aren’t saved.</p>

      {error && <p role="alert">{error}</p>}

      {result && (
        <div>
          <p style={small}>{result.intro}</p>
          {result.unknown_text && <p>{result.unknown_text}</p>}
          {result.status === 'too_few' && <p>{result.text}</p>}
          {(result.pairs || []).map((p) => (
            <div key={`${p.a}|${p.b}`} style={box}>
              <div><strong>{p.a} + {p.b}</strong></div>
              <div style={small}>{STATUS_LABEL[p.status]}</div>
              <p style={{ margin: '6px 0' }}>{p.text}</p>
              {p.quotes.map((q, i) => (
                <blockquote key={i} style={{ margin: '6px 0', paddingLeft: 10, borderLeft: '3px solid #999' }}>
                  <div style={small}>The {q.leaflet} leaflet says:</div>
                  “{q.quote}”
                  <div><a href={q.source_url} target="_blank" rel="noopener noreferrer">Read the Medsafe leaflet</a></div>
                </blockquote>
              ))}
              {!p.quotes.length && p.leaflets.length > 0 && (
                <div style={small}>
                  Leaflets:{' '}
                  {p.leaflets.map((l, i) => (
                    <span key={l.url}>{i > 0 && ' · '}<a href={l.url} target="_blank" rel="noopener noreferrer">{l.medicine}</a></span>
                  ))}
                </div>
              )}
            </div>
          ))}
          <p style={small}>{result.help}</p>
        </div>
      )}
    </div>
  );
}
