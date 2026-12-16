// src/health/BackupView.jsx
//
// Back up, restore, share one person with another phone (caregivers), and
// delete everything. Files only: nothing goes to a server.

import React, { useState } from 'react';
import * as H from './store';
import { makeBackup, readBackup, peekBackup, applyBackup, backupFilename, pillAiKeys, BackupError } from './backup';
import { saveTextFile } from '../ui/share';
import { cancelAllReminders } from '../notifications/api';

const MIN_PW = 6;

function PasswordFields({ pw, setPw, pw2, setPw2 }) {
  return (
    <div className="form-row">
      <div className="form-group">
        <label>Password (recommended)</label>
        <input type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder={`At least ${MIN_PW} characters`} />
      </div>
      {pw && (
        <div className="form-group">
          <label>Type it again</label>
          <input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} />
        </div>
      )}
    </div>
  );
}

function ExportBox({ title, hint, state, personId, filename, flash }) {
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [busy, setBusy] = useState(false);
  const problem = pw && pw.length < MIN_PW ? `Use at least ${MIN_PW} characters.` : (pw && pw !== pw2 ? 'The passwords don’t match.' : '');
  const save = async () => {
    if (problem) return;
    if (!pw && !window.confirm('Save without a password? Anyone who gets the file can read the medicines in it.')) return;
    setBusy(true);
    try {
      const text = await makeBackup(state, { personId, password: pw });
      const r = await saveTextFile(filename, text);
      if (r === 'shared' || r === 'downloaded') { flash(pw ? 'Backup saved. Keep the password somewhere safe: it can’t be recovered.' : 'Backup saved.'); setPw(''); setPw2(''); }
      else if (r === 'failed') flash('Could not save the file on this phone.');
    } finally { setBusy(false); }
  };
  return (
    <section className="backup-box">
      <h4>{title}</h4>
      <p className="mymeds-small">{hint}</p>
      <PasswordFields pw={pw} setPw={setPw} pw2={pw2} setPw2={setPw2} />
      {problem && <p className="mymeds-small danger-text">{problem}</p>}
      <button className="send-button" disabled={busy || !!problem} onClick={save}>💾 Save file</button>
    </section>
  );
}

function ImportBox({ commit, flash }) {
  const [file, setFile] = useState(null); // { text, encrypted, scope, createdAt }
  const [pw, setPw] = useState('');
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const pick = async (e) => {
    setError(''); setFile(null); setPw('');
    const f = e.target.files?.[0];
    e.target.value = '';
    if (!f) return;
    if (f.size > 5_000_000) { setError('That file is too big to be a Pill-AI backup.'); return; }
    const text = await f.text();
    try { setFile({ text, ...peekBackup(text) }); } catch (err) { setError(err.message); }
  };

  const run = async () => {
    setBusy(true); setError('');
    try {
      const data = await readBackup(file.text, pw);
      const current = H.load();
      if (data.scope === 'all' && !window.confirm('Restore this backup? It replaces everything in My medicines on this phone.')) return;
      const next = H.save(applyBackup(current, data, { name }));
      commit(next, { resync: true });
      flash(data.scope === 'all' ? 'Backup restored.' : `Added ${next.people.find((p) => p.id === next.activePersonId)?.name || 'them'}.`);
      setFile(null); setPw(''); setName('');
    } catch (err) {
      setError(err instanceof BackupError ? err.message : 'Could not read that file.');
    } finally { setBusy(false); }
  };

  return (
    <section className="backup-box">
      <h4>Restore or add from a file</h4>
      <p className="mymeds-small">Pick a Pill-AI backup, or a file someone shared for caregiving.</p>
      <input type="file" accept="application/json,.json" onChange={pick} aria-label="Choose a backup file" />
      {file && (
        <div>
          <p className="mymeds-small">
            {file.scope === 'all' ? 'Full backup' : 'One person’s medicines'}
            {file.createdAt ? `, made ${new Date(file.createdAt).toLocaleDateString('en-NZ', { day: 'numeric', month: 'short', year: 'numeric' })}` : ''}.
          </p>
          {file.encrypted && (
            <div className="form-group">
              <label>Password</label>
              <input type="password" autoComplete="off" value={pw} onChange={(e) => setPw(e.target.value)} />
            </div>
          )}
          {file.scope === 'person' && (
            <div className="form-group">
              <label>Who is this? (shown on this phone)</label>
              <input maxLength={40} placeholder="e.g. Mum" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
          )}
          <button className="send-button" disabled={busy || (file.encrypted && !pw)} onClick={run}>
            {file.scope === 'all' ? '♻️ Restore' : '➕ Add to this phone'}
          </button>
        </div>
      )}
      {error && <p className="mymeds-small danger-text" role="alert">{error}</p>}
    </section>
  );
}

function DeleteBox() {
  const wipe = async () => {
    if (!window.confirm('Delete everything Pill-AI keeps on this phone? Medicines, doses, diary, reminders and settings. This can’t be undone.')) return;
    if (!window.confirm('Are you sure? Save a backup first if you might want it back.')) return;
    // Deliberately every reminder: the user asked to remove everything.
    try { await cancelAllReminders(); } catch { /* still wipe the data */ }
    for (const k of pillAiKeys()) localStorage.removeItem(k);
    window.location.reload();
  };
  return (
    <section className="backup-box danger">
      <h4>Delete all my data</h4>
      <p className="mymeds-small">Removes everything Pill-AI keeps on this phone, including reminders.</p>
      <button className="send-button danger" onClick={wipe}>🗑️ Delete everything</button>
    </section>
  );
}

export default function BackupView({ state, person, commit, flash, onClose }) {
  return (
    <div className="backup">
      <button className="linkish" onClick={onClose}>← Back</button>
      <p className="mymeds-small">
        Everything in My medicines lives only on this phone. If you lose the phone, it’s gone, so save a backup now and then.
        Files never go to Pill-AI: you choose where to keep them (Google Drive, email, Files).
      </p>
      <ExportBox
        title="Back up everything"
        hint="Everyone on this phone: medicines, doses, diary and questions. Restore it on a new phone."
        state={state}
        personId={null}
        filename={backupFilename('all')}
        flash={flash}
      />
      <ExportBox
        title={person.self ? 'Share my medicines with a carer' : `Share ${person.name}’s medicines with another phone`}
        hint={`Only ${person.self ? 'your' : `${person.name}’s`} medicines, doses, diary and questions. The other phone adds them as a new person. It’s a copy: changes don’t sync, so share again after changes.`}
        state={state}
        personId={person.id}
        filename={backupFilename('person', person.name)}
        flash={flash}
      />
      <ImportBox commit={commit} flash={flash} />
      <DeleteBox />
    </div>
  );
}
