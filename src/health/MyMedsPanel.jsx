// src/health/MyMedsPanel.jsx
//
// "My medicines" on the Track tab: refill tracker, streaks and adherence
// calendar, side-effect diary, visit summary, and caregiver mode (several
// people on one phone). All data stays on this phone (see store.js).

import React, { useEffect, useMemo, useState, useCallback, useRef } from 'react';
import * as H from './store';
import { syncHealthReminders } from './reminders';
import { addMyMed } from '../myMeds';
import { loadMedInfo, cachedInfo, infoFor } from './medInfo';
import { WelcomeCard, MissedDoseSheet, BrandNote } from './MedInfoCards';
import { shareText } from '../ui/share';
import BackupView from './BackupView';
import { isNativeApp } from '../notifications/api';
import { healthStrings } from '../i18n/health.js';
import { useUiLanguage } from '../i18n/useUiLanguage.js';
import { Both } from '../i18n/Both.jsx';

const VIEWS = [
  ['today', '☀️'],
  ['meds', '💊'],
  ['calendar', '🔥'],
  ['diary', '📝'],
  ['summary', '🩺'],
];

const emptyForm = { name: '', dosesPerDay: 1, unitsPerDose: 1, times: [''], days: null, supply: '', repeatsLeft: '', lowDays: H.DEFAULT_LOW_DAYS };

export default function MyMedsPanel() {
  const lang = useUiLanguage();
  const t = healthStrings(lang);
  const [state, setState] = useState(() => H.importLabelSupply());
  // Today is the home view once there is something to take; Meds before that.
  const [view, setView] = useState(() => (state.meds.some((m) => m.personId === state.activePersonId) ? 'today' : 'meds'));
  const [now, setNow] = useState(() => new Date());
  const [form, setForm] = useState(null);         // null | { ...emptyForm, id? }
  const [newPerson, setNewPerson] = useState(null); // null | string
  const [note, setNote] = useState(null);       // null | { msg, action? }

  const personId = state.activePersonId;
  const person = state.people.find((p) => p.id === personId) || state.people[0];
  const meds = state.meds.filter((m) => m.personId === personId);

  const commit = useCallback((next, { resync = false } = {}) => {
    setState(next);
    setNow(new Date());
    if (resync) syncHealthReminders();
  }, []);

  // Pick up doses logged by the Meds Taken button, and scanned labels.
  useEffect(() => {
    const refresh = () => commit(H.importLabelSupply(), { resync: true });
    window.addEventListener('pillai:health', refresh);
    window.addEventListener('pillai:labelSupply', refresh);
    const tick = setInterval(() => setNow(new Date()), 60_000);
    syncHealthReminders();
    return () => {
      window.removeEventListener('pillai:health', refresh);
      window.removeEventListener('pillai:labelSupply', refresh);
      clearInterval(tick);
    };
  }, [commit]);

  // Leaflet cards (missed dose, welcome, brand change): one shared feed,
  // matched here. Every medicine on the phone, all people.
  const [medInfo, setMedInfo] = useState(() => cachedInfo());
  const [infoSig, setInfoSig] = useState(null);
  const allNames = [...new Set(state.meds.map((m) => m.name.trim().toLowerCase()))].sort().join('|');
  const infoLoading = !!allNames && infoSig !== allNames;
  useEffect(() => {
    if (!allNames) return undefined;
    let live = true;
    loadMedInfo(allNames.split('|'))
      .then((r) => { if (live) setMedInfo(r); })
      .finally(() => { if (live) setInfoSig(allNames); });
    return () => { live = false; };
  }, [allNames]);

  // A short status line. With an action (e.g. Undo) it stays a little longer.
  const noteTimer = useRef(null);
  const flash = useCallback((msg, action = null) => {
    setNote({ msg, action });
    clearTimeout(noteTimer.current);
    noteTimer.current = setTimeout(() => setNote(null), action ? 6000 : 3500);
  }, []);

  // Reminder text follows the chosen language.
  useEffect(() => { syncHealthReminders(); }, [lang]);

  const lowMeds = useMemo(
    () => meds.map((m) => ({ m, r: H.refillStatus(m, state.doses, now) })).filter(({ r }) => r.tracked && r.low),
    [meds, state.doses, now],
  );

  return (
    <div className="mymeds" lang={t.tag}>
      <div className="mymeds-head">
        <h3>👪 {t('title')}</h3>
        <div className="mymeds-people" role="tablist" aria-label={t('whoseMeds')}>
          {state.people.map((p) => (
            <button
              key={p.id}
              role="tab"
              aria-selected={p.id === personId}
              className={p.id === personId ? 'chip active' : 'chip'}
              onClick={() => commit(H.setActivePerson(p.id))}
            >{p.name}</button>
          ))}
          {newPerson === null ? (
            <button className="chip add" onClick={() => setNewPerson('')} title={t('addPersonTitle')}>＋ {t('addPerson')}</button>
          ) : (
            <form className="inline-form" onSubmit={(e) => { e.preventDefault(); commit(H.addPerson(newPerson)); setNewPerson(null); }}>
              <input autoFocus placeholder={t('personPlaceholder')} value={newPerson} maxLength={40} onChange={(e) => setNewPerson(e.target.value)} />
              <button className="chip" type="submit">{t('add')}</button>
              <button className="chip" type="button" aria-label={t('close')} onClick={() => setNewPerson(null)}>✕</button>
            </form>
          )}
        </div>
        {!person.self && (
          <p className="mymeds-small">
            {t('lookingAfter')} <strong>{person.name}</strong>.{' '}
            <button className="linkish" onClick={() => {
              const n = window.prompt(t('newNamePrompt'), person.name);
              if (n) commit(H.renamePerson(person.id, n));
            }}>{t('rename')}</button>{' · '}
            <button className="linkish danger" onClick={() => {
              if (window.confirm(t('confirmRemovePerson', person.name))) commit(H.removePerson(person.id), { resync: true });
            }}>{t('remove')}</button>
          </p>
        )}
      </div>

      {lowMeds.map(({ m, r }) => (
        <div key={m.id} className={`refill-banner${r.ordered ? ' ordered' : ''}`} role="status">
          <span>
            {r.out ? `⚠️ ${t('refillOut', m.name)}` : `💊 ${t('refillDaysLeft', r.days, m.name)}`}{' '}
            {r.ordered ? t('repeatOrdered') : (m.repeatsLeft === 0 ? <Both parts={t.both('noRepeats')} /> : t('orderRepeat'))}
          </span>
          <span className="refill-actions">
            {!r.ordered && <PharmacyLinks pharmacy={person.pharmacy} />}
            {!r.ordered && <button className="chip" onClick={() => commit(H.markOrdered(m.id), { resync: true })}>{t('iveOrdered')}</button>}
            <button className="chip" onClick={() => {
              const n = window.prompt(t('newPackPrompt'), String(m.supply || 30));
              if (n && Number(n) > 0) { commit(H.addSupply(m.id, Number(n)), { resync: true }); flash(t('supplyUpdated')); }
            }}>{t('pickedUp')}</button>
          </span>
        </div>
      ))}

      <div className="mymeds-views" role="tablist">
        {VIEWS.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={view === k} className={view === k ? 'seg active' : 'seg'} onClick={() => setView(k)}>
            <span className="seg-icon" aria-hidden="true">{label.split(' ')[0]}</span>
            <span>{k === 'today' ? t('today') : t('views')[k]}</span>
          </button>
        ))}
      </div>

      {note && (
        <p className="mymeds-note" role="status">
          {note.msg}
          {note.action && (
            <button className="linkish" onClick={() => { note.action.run(); setNote(null); }}>{note.action.label}</button>
          )}
        </p>
      )}

      {view === 'today' && <TodayView state={state} person={person} now={now} commit={commit} flash={flash} onAdd={() => setView('meds')} />}
      {view === 'meds' && (
        <MedsView
          state={state} meds={meds} now={now} person={person}
          form={form} setForm={setForm} commit={commit} flash={flash}
          medInfo={medInfo} infoLoading={infoLoading}
        />
      )}
      {view === 'calendar' && <CalendarView state={state} personId={personId} now={now} />}
      {view === 'diary' && <DiaryView state={state} person={person} meds={meds} now={now} commit={commit} flash={flash} />}
      {view === 'summary' && <SummaryView state={state} person={person} now={now} commit={commit} flash={flash} />}

      {view === 'backup' && <BackupView state={state} person={person} commit={commit} flash={flash} onClose={() => setView('meds')} />}

      <p className="mymeds-small muted">
        🔒 {t('localOnly')}{' '}
        {view !== 'backup' && <button className="linkish" onClick={() => setView('backup')}>{t('backupLink')}</button>}
      </p>
    </div>
  );
}

function MedsView({ state, meds, now, person, form, setForm, commit, flash, medInfo, infoLoading }) {
  const t = healthStrings(useUiLanguage());
  const [sheet, setSheet] = useState(null); // null | { kind: 'welcome' | 'missed', medId }
  const infoOf = (m) => infoFor(medInfo, m.name) || (infoLoading ? { status: 'loading' } : null);

  const saveForm = (e) => {
    e.preventDefault();
    const times = form.times.filter(Boolean);
    const input = {
      name: form.name,
      dosesPerDay: times.length || Number(form.dosesPerDay),
      unitsPerDose: form.unitsPerDose,
      times,
      supply: form.supply,
      repeatsLeft: form.repeatsLeft,
      lowDays: form.lowDays,
      days: form.days && form.days.length ? form.days : null,
      personId: person.id,
    };
    if (!String(form.name).trim()) return;
    const isNew = !form.id && !meds.some((m) => m.name.toLowerCase() === String(form.name).trim().toLowerCase());
    const next = form.id ? H.updateMed(form.id, input) : H.addMed(input);
    if (person.self) addMyMed(form.name); // the Learn quiz asks about the patient's own medicines
    commit(next, { resync: true });
    setForm(null);
    flash(form.id ? t('saved') : t('medAdded', form.name));
    // A new medicine: show its welcome card (key facts from the leaflet).
    if (isNew) {
      const added = next.meds.find((m) => m.personId === person.id && m.name.toLowerCase() === String(form.name).trim().toLowerCase());
      if (added) setSheet({ kind: 'welcome', medId: added.id });
    }
  };

  if (form) {
    const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
    return (
      <form className="mymeds-form" onSubmit={saveForm}>
        <div className="form-group">
          <label>💊 {t('medicine')}</label>
          <input required maxLength={80} placeholder={t('medPlaceholder')} value={form.name} onChange={set('name')} />
        </div>
        <div className="form-row">
          <div className="form-group">
            <label>{t('unitsEachTime')}</label>
            <input type="number" min="0.25" max="20" step="0.25" placeholder={t('unitsPlaceholder')} value={form.unitsPerDose ?? ''} onChange={set('unitsPerDose')} />
          </div>
          <div className="form-group">
            <label>{t('timesADay')}</label>
            <select value={form.times.length} onChange={(e) => {
              const n = Number(e.target.value);
              setForm({ ...form, dosesPerDay: n, times: Array.from({ length: n }, (_, i) => form.times[i] || '') });
            }}>
              <option value={0}>{t('asNeeded')}</option>
              {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </div>
        </div>
        {form.times.length > 0 && (
          <div className="form-row">
            {form.times.map((t, i) => (
              <div className="form-group" key={i}>
                <label>🕒 Time {i + 1} (optional)</label>
                <input type="time" value={t} onChange={(e) => {
                  const times = [...form.times]; times[i] = e.target.value; setForm({ ...form, times });
                }} />
              </div>
            ))}
          </div>
        )}
        {form.times.length > 0 && (
          <div className="form-group">
            <label>{t('whichDays')}</label>
            <div className="day-toggles" role="group" aria-label={t('whichDays')}>
              {[1, 2, 3, 4, 5, 6, 0].map((d) => {
                const on = !form.days || form.days.includes(d);
                return (
                  <button
                    type="button" key={d} aria-pressed={on} className={on ? 'chip active' : 'chip'}
                    onClick={() => {
                      const cur = form.days || [0, 1, 2, 3, 4, 5, 6];
                      const next = on ? cur.filter((x) => x !== d) : [...cur, d];
                      setForm({ ...form, days: next.length === 7 ? null : next });
                    }}
                  >{t('dayNames')[d]}</button>
                );
              })}
            </div>
            <span className="mymeds-small muted">{!form.days ? t('everyDay') : form.days.length ? t('onlyDaysPicked') : t('pickOneDay')}</span>
          </div>
        )}
        <div className="form-row">
          <div className="form-group">
            <label>{t('unitsLeft')}</label>
            <input type="number" min="0" max="10000" placeholder={t('skipToNotTrack')} value={form.supply ?? ''} onChange={set('supply')} />
          </div>
          <div className="form-group">
            <label>{t('repeatsLeft')}</label>
            <input type="number" min="0" max="20" placeholder={t('optional')} value={form.repeatsLeft ?? ''} onChange={set('repeatsLeft')} />
          </div>
          <div className="form-group">
            <label>{t('remindAtDays')}</label>
            <input type="number" min="1" max="30" value={form.lowDays} onChange={set('lowDays')} />
          </div>
        </div>
        <p className="mymeds-small muted">{t('remindNote', person.self ? null : person.name)}</p>
        <div className="form-actions">
          <button className="send-button" type="submit">{t('save')}</button>
          <button className="cancel-button small" type="button" onClick={() => setForm(null)}>{t('cancel')}</button>
        </div>
      </form>
    );
  }

  const sheetMed = sheet && meds.find((m) => m.id === sheet.medId);
  if (sheetMed) {
    const close = () => setSheet(null);
    return sheet.kind === 'missed'
      ? <MissedDoseSheet med={sheetMed} info={infoOf(sheetMed)} doses={state.doses} now={now} onClose={close} />
      : <WelcomeCard med={sheetMed} info={infoOf(sheetMed)} onClose={close} />;
  }

  return (
    <div>
      {!meds.length && (
        <p className="mymeds-small">{t('emptyMeds', person.self ? null : person.name)}</p>
      )}
      <ul className="med-list">
        {meds.map((m) => {
          const r = H.refillStatus(m, state.doses, now);
          const today = H.takenToday(state, m.id, now);
          const done = m.dosesPerDay > 0 && today >= m.dosesPerDay;
          return (
            <li key={m.id} className="med-row">
              <div className="med-main">
                <strong>{m.name}</strong>
                <span className="mymeds-small">
                  {m.dosesPerDay ? t('todayCount', today, m.dosesPerDay) : t('todayAsNeeded', today)}
                  {m.times?.length ? ` · ${m.times.join(', ')}` : ''}
                  {m.days ? ` · ${m.days.map((d) => t('dayNames')[d]).join(' ')}` : ''}
                  {r.tracked ? ` · ${t('leftDays', r.left, r.days)}` : ''}
                  {!r.tracked && m.supply != null && !m.unitsPerDose ? ` · ${t('addUnitsHint')}` : ''}
                  {m.repeatsLeft != null ? ` · ${t('repeatsCount', m.repeatsLeft)}` : ''}
                </span>
                <span className="medinfo-links">
                  <button className="linkish" onClick={() => setSheet({ kind: 'missed', medId: m.id })}>{t('missedDoseLink')}</button>
                  {' · '}
                  <button className="linkish" onClick={() => setSheet({ kind: 'welcome', medId: m.id })}>{t('aboutMedLink')}</button>
                </span>
                {infoOf(m)?.med?.brand && <BrandNote brand={infoOf(m).med.brand} name={m.name} compact />}
              </div>
              <div className="med-actions">
                <button
                  className={done ? 'chip done' : 'chip take'}
                  onClick={() => {
                    commit(H.logDose(m.id), { resync: true });
                    flash(`✅ ${t('medLogged', m.name)}. `, { label: t('undo'), run: () => commit(H.undoDose(m.id), { resync: true }) });
                  }}
                  title={t('logTitle')}
                >{done ? `✅ ${t('done')}` : `✅ ${t('taken')}`}</button>
                {today > 0 && <button className="chip" title={t('undoTitle')} aria-label={t('undoTitle')} onClick={() => commit(H.undoDose(m.id), { resync: true })}>↩︎</button>}
                <button className="chip" title={t('edit')} aria-label={t('edit')} onClick={() => setForm({
                  id: m.id, name: m.name, dosesPerDay: m.dosesPerDay, unitsPerDose: m.unitsPerDose,
                  times: m.times?.length ? m.times : Array(m.dosesPerDay > 4 ? 4 : m.dosesPerDay).fill(''),
                  supply: r.left ?? m.supply ?? '', repeatsLeft: m.repeatsLeft ?? '', lowDays: m.lowDays, days: m.days || null,
                })}>✏️</button>
                <button className="chip" title={t('remove')} aria-label={t('remove')} onClick={() => {
                  if (window.confirm(t('confirmRemoveMed', m.name))) commit(H.removeMed(m.id), { resync: true });
                }}>🗑️</button>
              </div>
            </li>
          );
        })}
      </ul>
      <button className="send-button" onClick={() => setForm({ ...emptyForm })}>➕ {t('addMedicine')}</button>
      <PharmacyBox person={person} commit={commit} flash={flash} />
    </div>
  );
}

// Order a repeat: call the pharmacy, or open its ordering page / app link.
function PharmacyLinks({ pharmacy }) {
  const t = healthStrings(useUiLanguage());
  if (!pharmacy) return null;
  return (
    <>
      {pharmacy.phone && <a className="chip" href={`tel:${pharmacy.phone.replace(/\s/g, '')}`}>📞 {t('callPharmacy', pharmacy.name)}</a>}
      {pharmacy.url && <a className="chip" href={pharmacy.url} target="_blank" rel="noopener noreferrer">🛒 {t('orderOnline')}</a>}
    </>
  );
}

function PharmacyBox({ person, commit, flash }) {
  const t = healthStrings(useUiLanguage());
  const [edit, setEdit] = useState(null); // null | { name, phone, url }
  const ph = person.pharmacy;
  if (edit) {
    const set = (k) => (e) => setEdit({ ...edit, [k]: e.target.value });
    return (
      <form className="backup-box" onSubmit={(e) => {
        e.preventDefault();
        commit(H.setPharmacy(person.id, edit));
        setEdit(null);
        flash(t('pharmacySaved'));
      }}>
        <h4>{t('whereOrders', person.self ? null : person.name)}</h4>
        <div className="form-group"><label>{t('pharmacyName')}</label><input maxLength={60} placeholder={t('pharmacyNamePh')} value={edit.name} onChange={set('name')} /></div>
        <div className="form-row">
          <div className="form-group"><label>{t('phone')}</label><input type="tel" maxLength={20} placeholder="09 123 4567" value={edit.phone} onChange={set('phone')} /></div>
          <div className="form-group"><label>{t('orderLink')}</label><input type="url" maxLength={300} placeholder={t('orderLinkPh')} value={edit.url} onChange={set('url')} /></div>
        </div>
        <p className="mymeds-small muted">{t('pharmacyNote')}</p>
        <div className="form-actions">
          <button className="send-button" type="submit">{t('save')}</button>
          {ph && <button className="cancel-button small" type="button" onClick={() => { commit(H.setPharmacy(person.id, null)); setEdit(null); }}>{t('remove')}</button>}
          <button className="cancel-button small" type="button" onClick={() => setEdit(null)}>{t('cancel')}</button>
        </div>
      </form>
    );
  }
  return (
    <p className="mymeds-small">
      🏥 {ph ? <>{t('repeatsFrom')} <strong>{ph.name || ph.phone || t('yourPharmacy')}</strong>. </> : `${t('addPharmacyPrompt')} `}
      <button className="linkish" onClick={() => setEdit({ name: ph?.name || '', phone: ph?.phone || '', url: ph?.url || '' })}>{ph ? t('change') : t('addPharmacy')}</button>
    </p>
  );
}

// A symbol as well as a colour, so the calendar works for colour-blind users.
const CAL_MARK = { full: '✓', part: '½', none: '✗' };

function TodayView({ state, person, now, commit, flash, onAdd }) {
  const t = healthStrings(useUiLanguage());
  const plan = H.todayPlan(state, person.id, now);
  const take = (med) => {
    commit(H.logDose(med.id), { resync: true });
    flash(`✅ ${t('medLogged', med.name)}. `, { label: t('undo'), run: () => commit(H.undoDose(med.id), { resync: true }) });
  };
  if (!plan.slots.length && !plan.asNeeded.length) {
    const any = state.meds.some((m) => m.personId === person.id);
    return (
      <div className="today">
        <p className="mymeds-small">{any ? t('nothingToday') : t('emptyToday', person.self ? null : person.name)}</p>
        {!any && <button className="send-button" onClick={onAdd}>➕ {t('addMedicine')}</button>}
      </div>
    );
  }
  const left = plan.slots.filter((x) => x.status !== 'taken').length;
  const LABEL = t('statusLabels');
  return (
    <div className="today">
      <p className="today-head">
        {plan.slots.length === 0 ? '' : left === 0 ? `🎉 ${t('allDoneToday')}` : t('dosesLeftToday', left, plan.next?.time || null)}
      </p>
      <ul className="today-list">
        {plan.slots.map((x) => {
          // Only the next untaken dose of each medicine gets a Taken button.
          const first = x.status !== 'taken' && !plan.slots.some((y) => y.med.id === x.med.id && y.status !== 'taken' && y.index < x.index);
          return (
            <li key={`${x.med.id}-${x.index}`} className={`today-row ${x.status}`}>
              <span className="today-time">{x.time || '—'}</span>
              <span className="today-med">
                <strong>{x.med.name}</strong>
                {x.med.unitsPerDose != null && <span className="mymeds-small">{t('atATime', x.med.unitsPerDose)}</span>}
              </span>
              <span className={`today-status ${x.status}`}>{x.status === 'taken' ? '✓ ' : x.status === 'overdue' ? '! ' : ''}{LABEL[x.status]}</span>
              {first && <button className="chip take" onClick={() => take(x.med)}>✅ {t('taken')}</button>}
            </li>
          );
        })}
      </ul>
      {plan.asNeeded.length > 0 && (
        <>
          <p className="mymeds-small"><strong>{t('asNeeded')}</strong></p>
          <ul className="today-list">
            {plan.asNeeded.map(({ med, taken }) => (
              <li key={med.id} className="today-row">
                <span className="today-time">—</span>
                <span className="today-med"><strong>{med.name}</strong><span className="mymeds-small">{t('takenTodayN', taken)}</span></span>
                <button className="chip" onClick={() => take(med)}>➕ {t('logADose')}</button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function CalendarView({ state, personId, now }) {
  const t = healthStrings(useUiLanguage());
  const a = H.adherence(state, personId, 28, now);
  if (!a.days.some((d) => d.expected)) {
    return <p className="mymeds-small">{t('calEmpty')}</p>;
  }
  const first = a.days[0].date.getDay(); // 0 = Sunday
  const pad = (first + 6) % 7;            // weeks start Monday
  return (
    <div className="adherence">
      <div className="streak-row">
        <div className="stat"><span className="big">🔥 {a.streak}</span><span>{t('dayStreak')}</span></div>
        <div className="stat"><span className="big">{a.fullDays}/{a.trackedDays}</span><span>{t('fullDays4w')}</span></div>
        <div className="stat"><span className="big">{a.bestStreak}</span><span>{t('bestStreak')}</span></div>
      </div>
      <div className="cal" role="grid" aria-label={t('last4Weeks')}>
        {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((d, i) => <span key={i} className="cal-h">{d}</span>)}
        {Array.from({ length: pad }).map((_, i) => <span key={`p${i}`} />)}
        {a.days.map((d) => (
          <span
            key={d.key}
            className={`cal-d ${d.status}`}
            role="gridcell"
            aria-label={`${d.date.toLocaleDateString(t.locales, { weekday: 'long', day: 'numeric', month: 'long' })}: ${d.expected ? t('dayTakenLong', d.taken, d.expected) : t('nothingDue')}`}
            title={`${d.date.toLocaleDateString(t.locales, { weekday: 'short', day: 'numeric', month: 'short' })}: ${d.expected ? t('dayTaken', d.taken, d.expected) : t('nothingDue')}`}
          >
            <span aria-hidden="true">{d.date.getDate()}</span>
            {CAL_MARK[d.status] && <span className="cal-mark" aria-hidden="true">{CAL_MARK[d.status]}</span>}
          </span>
        ))}
      </div>
      <p className="mymeds-small legend">
        <span className="cal-d full sw">✓</span> {t('legendAll')} <span className="cal-d part sw">½</span> {t('legendSome')} <span className="cal-d none sw">✗</span> {t('legendNone')}
      </p>
      {a.missed > 0 && <p className="mymeds-small">{a.missed} dose{a.missed === 1 ? '' : 's'} not logged in the last 4 weeks. Missed one? Check the leaflet or ask your pharmacist what to do.</p>}
    </div>
  );
}

function DiaryView({ state, person, meds, now, commit, flash }) {
  const t = healthStrings(useUiLanguage());
  const [feeling, setFeeling] = useState(0);
  const [text, setText] = useState('');
  const [medId, setMedId] = useState('');
  const entries = state.diary
    .filter((d) => d.personId === person.id)
    .sort((a, b) => new Date(b.at) - new Date(a.at))
    .slice(0, 50);
  const medName = (id) => state.meds.find((m) => m.id === id)?.name;
  return (
    <div className="diary">
      <form onSubmit={(e) => {
        e.preventDefault();
        if (!feeling && !text.trim()) return;
        commit(H.addDiary({ personId: person.id, medId: medId || null, feeling: feeling || 3, note: text }));
        setFeeling(0); setText(''); setMedId('');
        flash(t('diarySaved'));
      }}>
        <p className="mymeds-small">How {person.self ? 'are you' : `is ${person.name}`} feeling today?</p>
        <div className="feelings">
          {H.FEELINGS.map((f) => (
            <button type="button" key={f.v} className={feeling === f.v ? 'feel active' : 'feel'} onClick={() => setFeeling(f.v)} aria-label={f.label} title={f.label}>{f.emoji}</button>
          ))}
        </div>
        <textarea rows={2} maxLength={500} placeholder={t('diaryPlaceholder')} value={text} onChange={(e) => setText(e.target.value)} />
        {meds.length > 0 && (
          <select value={medId} onChange={(e) => setMedId(e.target.value)}>
            <option value="">{t('notAboutOne')}</option>
            {meds.map((m) => <option key={m.id} value={m.id}>About {m.name}</option>)}
          </select>
        )}
        <div className="form-actions">
          <button className="send-button" type="submit">{t('saveEntry')}</button>
          {entries.length > 0 && (
            <button type="button" className="send-button secondary" onClick={async () => {
              const r = await shareText('Side-effect diary', H.diaryText(state, person.id, 90, now));
              if (r === 'copied') flash(t('copiedGP'));
              else if (r === 'failed') flash(t('shareFailed'));
            }}>📤 {t('shareGP')}</button>
          )}
        </div>
        <Both as="p" className="mymeds-small muted" parts={t.both('severeNote')} />
      </form>
      <ul className="diary-list">
        {entries.map((e) => {
          const f = H.FEELINGS.find((x) => x.v === e.feeling);
          return (
            <li key={e.id}>
              <span className="feel-sm">{f?.emoji}</span>
              <span className="diary-body">
                <span className="mymeds-small">{new Date(e.at).toLocaleString('en-NZ', { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}{medName(e.medId) ? ` · ${medName(e.medId)}` : ''}</span>
                {e.note && <span>{e.note}</span>}
              </span>
              <button className="chip" title={t('deleteTitle')} aria-label={t('deleteTitle')} onClick={() => { if (window.confirm(t('confirmDeleteEntry'))) commit(H.removeDiary(e.id)); }}>✕</button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

// The visit summary text as a tidy one-page card: UPPER-CASE lines are
// headings, "- " lines are list items. The same text is what Share sends.
function VisitCard({ text }) {
  const [title, made, ...rest] = text.split('\n');
  const blocks = [];
  for (const line of rest) {
    if (!line.trim()) continue;
    if (/^[A-Z][A-Z0-9 ()]+$/.test(line.trim())) blocks.push({ h: line.trim(), items: [] });
    else if (blocks.length) blocks[blocks.length - 1].items.push(line.replace(/^- /, ''));
  }
  const cap = (h) => (h.charAt(0) + h.slice(1).toLowerCase()).replace(/\bi\b/g, 'I');
  return (
    <div className="visit-card">
      <h4>{title}</h4>
      <p className="mymeds-small muted">{made}</p>
      {blocks.map((b) => (
        <section key={b.h}>
          <h5>{cap(b.h)}</h5>
          <ul>{b.items.map((x, i) => <li key={i}>{x.replace(/^\d+\. /, '')}</li>)}</ul>
        </section>
      ))}
    </div>
  );
}

function SummaryView({ state, person, now, commit, flash }) {
  const t = healthStrings(useUiLanguage());
  const [q, setQ] = useState('');
  const text = H.visitSummaryText(state, person.id, now);
  const qs = state.questions.filter((x) => x.personId === person.id);
  return (
    <div className="visit">
      <p className="mymeds-small">{t('showAtVisit', person.self ? null : person.name)}</p>
      {!t.isEnglish && <p className="mymeds-small muted">{t('summaryInEnglish')}</p>}
      <form className="inline-form" onSubmit={(e) => { e.preventDefault(); commit(H.addQuestion(person.id, q)); setQ(''); }}>
        <input placeholder={t('questionPlaceholder')} maxLength={300} value={q} onChange={(e) => setQ(e.target.value)} />
        <button className="chip" type="submit">{t('add')}</button>
      </form>
      {qs.length > 0 && (
        <ul className="q-list">
          {qs.map((x) => (
            <li key={x.id}>❓ {x.text} <button className="chip" title={t('remove')} aria-label={t('remove')} onClick={() => commit(H.removeQuestion(x.id))}>✕</button></li>
          ))}
        </ul>
      )}
      <VisitCard text={text} />
      <div className="form-actions">
        <button className="send-button" onClick={async () => {
          const r = await shareText('Medicine summary', text);
          if (r === 'copied') flash(t('copied'));
          else if (r === 'failed') flash(t('shareFailed'));
        }}>📤 {t('shareOrCopy')}</button>
        {!isNativeApp() && typeof window.print === 'function' && (
          <button className="send-button secondary" onClick={() => {
            document.body.classList.add('print-visit');
            const done = () => { document.body.classList.remove('print-visit'); window.removeEventListener('afterprint', done); };
            window.addEventListener('afterprint', done);
            window.print();
          }}>🖨️ {t('print')}</button>
        )}
      </div>
    </div>
  );
}
