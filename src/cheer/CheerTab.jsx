// src/cheer/CheerTab.jsx
// Cheer Squad: friends who encourage each other. No accounts and no health
// details: a nickname, invite codes, and preset messages only.
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  getState, setNickname, createInvite, joinSquad, sendCheer, markRead,
  removeMate, deleteMe, rememberNickname, shareProgressOn, setShareProgress,
} from './api.js';
import { PRESETS, KIND_LABEL, eventText, errorText } from './messages.js';

const POLL_MS = 30_000;
const EMPTY = { me: null, squad: [], events: [], invites: [] };

function fmtWhen(iso) {
  const d = new Date(iso);
  if (isNaN(+d)) return '';
  const mins = Math.round((Date.now() - d) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  if (mins < 24 * 60) return `${Math.round(mins / 60)} h ago`;
  return d.toLocaleDateString('en-NZ', { day: 'numeric', month: 'short' });
}

export default function CheerTab({ initialCode = '' }) {
  const [state, setState] = useState(EMPTY);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');
  const [nameDraft, setNameDraft] = useState('');
  const [editingName, setEditingName] = useState(false);
  const [code, setCode] = useState((initialCode || '').toUpperCase());
  const [to, setTo] = useState('');
  const [kind, setKind] = useState('CHEER');
  const [preset, setPreset] = useState(PRESETS.CHEER[0][0]);
  const [share, setShare] = useState(() => shareProgressOn());

  const refresh = useCallback(async () => {
    try {
      const s = await getState();
      setState(s || EMPTY);
      if (s?.me?.nickname) rememberNickname(s.me.nickname);
    } catch (e) {
      setStatus(errorText(e));
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, POLL_MS);
    return () => clearInterval(id);
  }, [refresh]);

  // Opening the tab reads the messages.
  const unread = state.events.filter((e) => !e.read).length;
  useEffect(() => {
    if (unread) markRead().catch(() => {});
  }, [unread]);

  useEffect(() => {
    if (!to && state.squad.length) setTo(state.squad[0].id);
    if (to && !state.squad.some((m) => m.id === to)) setTo(state.squad[0]?.id || '');
  }, [state.squad, to]);

  async function run(fn, ok) {
    if (busy) return;
    setBusy(true);
    setStatus('');
    try {
      const r = await fn();
      if (r && r.ok === false) setStatus(errorText({ code: r.error }));
      else if (ok) setStatus(typeof ok === 'function' ? ok(r) : ok);
      await refresh();
      return r;
    } catch (e) {
      setStatus(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const me = state.me?.nickname ? state.me : null;
  const invite = state.invites[0] || null;

  async function saveName(e) {
    e?.preventDefault?.();
    const n = nameDraft.trim();
    if (!n) return setStatus('Pick a nickname first.');
    const r = await run(() => setNickname(n), 'Saved.');
    if (r?.nickname) { rememberNickname(r.nickname); setEditingName(false); }
  }

  async function shareInvite(c) {
    const text = `Join my Cheer Squad on Pill-AI. Open the Cheer tab, tap Join and enter ${c}. The code works for 48 hours.`;
    try {
      if (navigator.share) { await navigator.share({ text }); return; }
    } catch { /* cancelled */ }
    try { await navigator.clipboard.writeText(c); setStatus('Code copied.'); } catch { /* blocked */ }
  }

  const presets = useMemo(() => PRESETS[kind] || [], [kind]);
  useEffect(() => { setPreset(presets[0]?.[0] || ''); }, [presets]);

  if (!loaded) return <p>Loading your Cheer Squad…</p>;

  // ---- First time: pick a nickname ----
  if (!me || editingName) {
    return (
      <form className="cheer-start" onSubmit={saveName}>
        {!me && (
          <p>
            Your Cheer Squad is a few friends or whānau who can send you encouragement,
            and you them. There’s no account: just pick a nickname they’ll see.
            Pill-AI never shares your medicines with your squad.
          </p>
        )}
        <label htmlFor="cheer-nick" style={{ fontWeight: 600 }}>Nickname</label>
        <div className="cs-pop-row" style={{ marginTop: 4 }}>
          <input
            id="cheer-nick"
            className="form-input"
            placeholder="e.g. Alex"
            maxLength={30}
            value={nameDraft}
            onChange={(e) => setNameDraft(e.target.value)}
          />
          <button className="send-button small" type="submit" disabled={busy || !nameDraft.trim()}>
            {me ? 'Save' : 'Start my Cheer Squad'}
          </button>
          {me && (
            <button type="button" className="cancel-button small" onClick={() => setEditingName(false)}>Cancel</button>
          )}
        </div>
        {status && <div className="status-note" style={{ marginTop: 8 }}>{status}</div>}
      </form>
    );
  }

  return (
    <div className="cheer-tab">
      <p style={{ marginTop: 0 }}>
        You’re <strong>{me.nickname}</strong>{' '}
        <button type="button" className="link" onClick={() => { setNameDraft(me.nickname); setEditingName(true); }}>
          Change
        </button>
      </p>

      {/* Invite / join */}
      <div className="cs-actions-row" style={{ flexWrap: 'wrap', gap: 8 }}>
        <button className="pill-btn pill-orange" disabled={busy}
          onClick={() => run(createInvite, 'Code ready. Send it to a friend.')}>
          Invite a friend
        </button>
        <form onSubmit={(e) => { e.preventDefault(); run(() => joinSquad(code), (r) => `You and ${r.nickname || 'your friend'} are now in each other’s Cheer Squad.`).then(() => setCode('')); }}
          className="cs-pop-row">
          <input
            className="form-input cs-code-input"
            placeholder="Friend’s code"
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ''))}
            maxLength={6}
            aria-label="Invite code"
            autoCapitalize="characters"
          />
          <button className="pill-btn pill-blue" type="submit" disabled={busy || code.length !== 6}>Join</button>
        </form>
      </div>

      {invite && (
        <div className="invite-box" style={{ margin: '10px 0' }}>
          <b>Your invite code:</b> <code style={{ fontSize: '1.2em', letterSpacing: 2 }}>{invite.code}</code>{' '}
          <button className="success-button small" onClick={() => shareInvite(invite.code)}>Share</button>
          <div style={{ fontSize: 12, color: '#555' }}>
            Works once, until {new Date(invite.expires_at).toLocaleString('en-NZ', { weekday: 'short', hour: 'numeric', minute: '2-digit' })}.
          </div>
        </div>
      )}

      {status && <div className="status-note" style={{ margin: '8px 0' }}>{status}</div>}

      {/* Squad */}
      <h4 style={{ margin: '14px 0 6px' }}>Your Cheer Squad</h4>
      {state.squad.length === 0 ? (
        <p className="empty-state">No one yet. Invite a friend, or join with their code.</p>
      ) : (
        <ul className="supporter-list">
          {state.squad.map((m) => (
            <li key={m.id} className="supporter-item squad-row"
              style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span className="supporter-name">{m.nickname || 'Friend'}</span>
              <button className="link danger" disabled={busy}
                onClick={() => {
                  if (!confirm(`Remove ${m.nickname || 'this friend'}? You’ll leave each other’s Cheer Squad.`)) return;
                  run(() => removeMate(m.id), 'Removed.');
                }}>
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}

      {/* Send */}
      {state.squad.length > 0 && (
        <form className="quick-send" style={{ margin: '12px 0' }}
          onSubmit={(e) => { e.preventDefault(); run(() => sendCheer(to, kind, preset), 'Sent!'); }}>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <select className="form-input" value={to} onChange={(e) => setTo(e.target.value)} aria-label="Send to">
              {state.squad.map((m) => <option key={m.id} value={m.id}>{m.nickname || 'Friend'}</option>)}
            </select>
            <select className="form-input" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Message type">
              {Object.keys(PRESETS).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
            </select>
            <select className="form-input" value={preset} onChange={(e) => setPreset(e.target.value)} aria-label="Message">
              {presets.map(([k, text]) => <option key={k} value={k}>{text}</option>)}
            </select>
            <button className="send-button" type="submit" disabled={busy || !to}>Send</button>
          </div>
        </form>
      )}

      {/* Feed */}
      <h4 style={{ margin: '14px 0 6px' }}>Messages</h4>
      {state.events.length === 0 ? (
        <p className="empty-state">No messages yet.</p>
      ) : (
        <ul className="supporter-list">
          {state.events.map((ev) => (
            <li key={ev.id} className="supporter-item"
              style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontWeight: ev.read ? 400 : 600 }}>
              <div className="supporter-meta">
                {!ev.kind.endsWith('_REQUEST') && <span className="supporter-name">{ev.from || 'Friend'}: </span>}
                <span>{eventText(ev)}</span>
              </div>
              <span className="supporter-phone" style={{ whiteSpace: 'nowrap' }}>{fmtWhen(ev.at)}</span>
            </li>
          ))}
        </ul>
      )}

      {/* Privacy controls */}
      <label className="inline-check" style={{ display: 'flex', gap: 8, alignItems: 'flex-start', marginTop: 14 }}>
        <input type="checkbox" checked={share}
          onChange={(e) => { setShareProgress(e.target.checked); setShare(e.target.checked); }} />
        <span>
          Tell my squad when I miss a dose or reach 25%, 50%, 75% or 100% of a course.
          They never see which medicine.
        </span>
      </label>
      <p style={{ fontSize: 12, color: '#666', marginTop: 12 }}>
        Messages are deleted after 30 days.{' '}
        <button type="button" className="link danger" disabled={busy}
          onClick={async () => {
            if (!confirm('Delete your nickname, your Cheer Squad links and all your messages? This cannot be undone.')) return;
            const r = await run(deleteMe, 'Your Cheer Squad data has been deleted.');
            if (r?.ok) { setState(EMPTY); setShare(false); }
          }}>
          Delete my Cheer Squad data
        </button>
      </p>
    </div>
  );
}
