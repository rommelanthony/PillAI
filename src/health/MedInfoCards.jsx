// src/health/MedInfoCards.jsx (not MedInfo.jsx: Windows can't tell it from medInfo.js)
//
// Leaflet-based cards on the My medicines screen:
//   - WelcomeCard:     the key facts when a medicine is added
//   - MissedDoseSheet: "I forgot my dose, what now?"
//   - BrandNote:       "Your pills look different because the brand changed"
//
// Every medical sentence comes from the /api/cards feed: pharmacist-reviewed
// answer bodies and Pharmac explainers, shown as written. Unchecked content is
// never shown in production; the fixed lines here only point to a pharmacist,
// Healthline, the Poisons Centre or 111.

import React, { useState } from 'react';
import { keyPoint, fullText, sourceLine, doseTiming } from './medInfoMatch';

const HELP = 'Not sure? Ask your pharmacist, or call Healthline free on 0800 611 116.';
const POISONS = 'If you have taken too much, call the National Poisons Centre on 0800 764 766. In an emergency call 111.';

const DRAFT = 'Draft: not checked by our pharmacist yet (test version only).';

function Lines({ text }) {
  return String(text || '').split('\n').map((l, i) => <div key={i}>{l || ' '}</div>);
}

function Source({ src }) {
  const line = sourceLine(src);
  if (!line) return null;
  return (
    <p className="mymeds-small muted medinfo-source">
      {src.url ? <a href={src.url} target="_blank" rel="noopener noreferrer">{line}</a> : line}
    </p>
  );
}

// What to say when there is no checked text for this medicine.
function notShownText(info, intentLabel, name) {
  if (!info) return 'Can’t load leaflet information right now. Check your connection and try again.';
  if (info.status === 'none') return `Pill-AI doesn’t have checked leaflet information about ${intentLabel} for ${name}.`;
  if (info.status === 'ambiguous') return `“${name}” could be more than one medicine (${info.medicines.join(', ')}), so Pill-AI can’t tell which leaflet applies.`;
  if (info.status === 'loading') return 'Loading…';
  return `Pill-AI doesn’t have checked leaflet information about ${intentLabel} for ${name}.`;
}

/**
 * One fact from the leaflet. Several forms (tablets, liquid...) each get a tab,
 * and nothing is shown until the person picks theirs if the advice differs.
 */
function Fact({ info, intent, label, name, topic = label.toLowerCase(), full = false }) {
  const list = info?.med?.facts?.[intent] || [];
  const [chosen, setPick] = useState(null);
  const pick = list.length === 1 ? 0 : chosen;
  const [open, setOpen] = useState(full);
  if (!list.length) {
    const pending = info?.med?.pending?.[intent];
    const msg = pending === 'stale'
      ? `The leaflet information about ${topic} for ${name} is out of date, so it isn’t shown.`
      : pending === 'unreviewed'
        ? `Our pharmacist hasn’t checked the leaflet information about ${topic} for ${name} yet, so it isn’t shown.`
        : notShownText(info, topic, name);
    return (
      <section className="medinfo-fact">
        <h5>{label}</h5>
        <p className="mymeds-small muted">{msg}</p>
      </section>
    );
  }
  const f = pick == null ? null : list[pick];
  return (
    <section className="medinfo-fact">
      <h5>{label}</h5>
      {list.length > 1 && (
        <div className="medinfo-forms" role="group" aria-label="Which form do you have?">
          <span className="mymeds-small">Which do you have? Check your pharmacy label.</span>
          {list.map((x, i) => (
            <button key={i} type="button" className={i === pick ? 'chip active' : 'chip'} onClick={() => setPick(i)}>{x.form_label}</button>
          ))}
        </div>
      )}
      {f && (
        <>
          {f.draft && <div className="draft-banner">{DRAFT}</div>}
          <div className="medinfo-text">
            {open ? <Lines text={fullText(f.text)} /> : <div>{keyPoint(f.text)}</div>}
          </div>
          {!full && fullText(f.text) !== keyPoint(f.text) && (
            <button type="button" className="linkish" onClick={() => setOpen(!open)}>{open ? 'Show less' : 'Read more'}</button>
          )}
          <Source src={f.source} />
        </>
      )}
    </section>
  );
}

function Sheet({ title, onClose, children }) {
  return (
    <div className="medinfo-sheet" role="dialog" aria-label={title}>
      <div className="medinfo-head">
        <h4>{title}</h4>
        <button type="button" className="chip" onClick={onClose} aria-label="Close">✕</button>
      </div>
      {children}
    </div>
  );
}

export function BrandNote({ brand, name, compact = false }) {
  const [open, setOpen] = useState(!compact);
  if (!brand) return null;
  const head = brand.old_brand && brand.new_brand
    ? `Pills look different? ${name}: brand changing from ${brand.old_brand} to ${brand.new_brand}`
    : `Pills look different? The funded brand of ${name} is changing`;
  return (
    <div className="medinfo-brand" role="note">
      <button type="button" className="linkish medinfo-brand-head" onClick={() => setOpen(!open)} aria-expanded={open}>
        🔄 {head}{brand.change_window ? ` (${brand.change_window.charAt(0).toLowerCase()}${brand.change_window.slice(1)})` : ''}
      </button>
      {open && (
        <>
          {brand.draft && <div className="draft-banner">{DRAFT}</div>}
          <div className="medinfo-text"><Lines text={fullText(brand.text)} /></div>
          <Source src={brand.source} />
        </>
      )}
    </div>
  );
}

export function WelcomeCard({ med, info, onClose }) {
  const name = med.name;
  return (
    <Sheet title={`Getting started with ${name}`} onClose={onClose}>
      <p className="mymeds-small">Three things from the Medsafe leaflet. Your own instructions from your doctor or pharmacy label come first.</p>
      <Fact info={info} intent="used_for" label="What it’s for" name={name} />
      <Fact info={info} intent="how_to_take" label="How to take it" name={name} />
      <Fact info={info} intent="first_week" label="When you start" name={name} />
      <PillsLookDifferent info={info} name={name} />
      <p className="mymeds-small muted">{HELP}</p>
      <div className="form-actions"><button type="button" className="send-button" onClick={onClose}>Got it</button></div>
    </Sheet>
  );
}

function PillsLookDifferent({ info, name }) {
  const brand = info?.med?.brand;
  if (brand) return <BrandNote brand={brand} name={name} compact />;
  return null;
}

const fmt = (d, now) => {
  if (!d) return null;
  const sameDay = d.toDateString() === now.toDateString();
  const tmr = new Date(now); tmr.setDate(now.getDate() + 1);
  const yst = new Date(now); yst.setDate(now.getDate() - 1);
  const day = sameDay ? 'today' : d.toDateString() === tmr.toDateString() ? 'tomorrow'
    : d.toDateString() === yst.toDateString() ? 'yesterday'
      : d.toLocaleDateString('en-NZ', { weekday: 'short', day: 'numeric', month: 'short' });
  return `${day} at ${d.toLocaleTimeString('en-NZ', { hour: 'numeric', minute: '2-digit' })}`;
};

export function MissedDoseSheet({ med, info, doses, now = new Date(), onClose }) {
  const { last, next } = doseTiming(med, doses, now);
  return (
    <Sheet title={`Missed a dose of ${med.name}?`} onClose={onClose}>
      <p className="mymeds-small">
        {last ? `Last dose logged here: ${fmt(last, now)}.` : 'No doses of this logged here yet.'}
        {next ? ` Next planned: ${fmt(next, now)}.` : ''}
      </p>
      <Fact info={info} intent="missed_dose" label="What the leaflet says" topic="missed doses" name={med.name} full />
      <p className="mymeds-small">{HELP}</p>
      <p className="mymeds-small">{POISONS}</p>
    </Sheet>
  );
}
