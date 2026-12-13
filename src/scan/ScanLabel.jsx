// "Scan pharmacy label": photo -> on-phone OCR -> parsed fields -> the user
// checks every field against the label before anything is used.
// Nothing here is sent to a server or logged.
import React, { useState } from 'react';
import { canScanLabels, scanLabelText } from './ocr';
import { buildNameIndex, parseLabel, daysOfSupply } from './labelParser';
import { saveLabelSupply } from './supply';

let indexPromise = null;
const loadIndex = () => {
  indexPromise ||= import('./medicine-names.json').then((m) => buildNameIndex(m.default));
  return indexPromise;
};

const FIELDS = [
  { key: 'medicine', label: '💊 Medicine', required: true },
  { key: 'strength', label: '⚖️ Strength', type: 'text', placeholder: 'e.g. 500 mg' },
  { key: 'directions', label: '📝 Directions', type: 'text', placeholder: 'As written on the label' },
  { key: 'unitsPerDose', label: '🔢 How many each time', type: 'number', placeholder: 'e.g. 1' },
  { key: 'timesPerDay', label: '🔁 Times per day', type: 'times' },
  { key: 'quantity', label: '📦 Quantity supplied', type: 'number', placeholder: 'e.g. 60' },
  { key: 'repeats', label: '🔄 Repeats left', type: 'number', placeholder: 'e.g. 2' },
  { key: 'dispensedDate', label: '📅 Date dispensed', type: 'date' },
];

const HINT = {
  found: 'Read from the label. Check it matches.',
  choose: 'We read more than one possibility. Pick the one on your label.',
  missing: "We couldn't read this clearly. Type it from the label, or leave it blank if it isn't there.",
};

function initialValues(parsed) {
  const v = {};
  for (const { key } of FIELDS) {
    const f = parsed[key];
    if (key === 'medicine') v.medicine = f.state === 'found' ? f.value.name : '';
    else v[key] = f.state === 'found' && f.value != null ? String(f.value) : '';
  }
  return v;
}

export default function ScanLabel({ onConfirm }) {
  const [phase, setPhase] = useState('idle'); // idle | scanning | review | error
  const [error, setError] = useState('');
  const [parsed, setParsed] = useState(null);
  const [values, setValues] = useState({});
  const [checked, setChecked] = useState({});

  if (!canScanLabels()) return null; // web: the reminder form is typed as before

  const start = async () => {
    setPhase('scanning');
    setError('');
    try {
      const [text, index] = await Promise.all([scanLabelText(), loadIndex()]);
      const result = parseLabel(text, index);
      if (!text.trim() || result.lineCount < 2) {
        setError("We couldn't read that label. Try again in good light with the label flat, or type the details in.");
        setPhase('error');
        return;
      }
      setParsed(result);
      setValues(initialValues(result));
      setChecked({});
      setPhase('review');
    } catch (e) {
      if (e?.code === 'cancelled') { setPhase('idle'); return; }
      setError("Scanning didn't work this time. You can type the details in instead.");
      setPhase('error');
    }
  };

  const set = (key, val) => {
    setValues((v) => ({ ...v, [key]: val }));
    setChecked((c) => ({ ...c, [key]: false })); // an edit needs a fresh check
  };

  const allChecked = FIELDS.every(({ key }) => checked[key]) && values.medicine.trim();

  const confirm = () => {
    const num = (s) => (s === '' || s == null ? null : Number(s));
    const times = values.timesPerDay === 'as needed' ? null : num(values.timesPerDay);
    const out = {
      medicine: values.medicine.trim(),
      strength: values.strength.trim() || null,
      directions: values.directions.trim() || null,
      unitsPerDose: num(values.unitsPerDose),
      timesPerDay: Number.isFinite(times) ? times : null,
      asNeeded: values.timesPerDay === 'as needed',
      quantity: num(values.quantity),
      repeats: num(values.repeats),
      dispensedDate: values.dispensedDate || null,
    };
    out.daysOfSupply = daysOfSupply(out);
    saveLabelSupply(out);
    setPhase('idle');
    setParsed(null);
    onConfirm?.(out);
  };

  if (phase === 'idle' || phase === 'scanning' || phase === 'error') {
    return (
      <div className="scan-label">
        <button type="button" className="send-button scan-button" onClick={start} disabled={phase === 'scanning'}>
          {phase === 'scanning' ? '🔎 Reading label…' : '📷 Scan pharmacy label'}
        </button>
        <p className="scan-note">Reads the sticker your pharmacy put on the box. The photo stays on your phone and is deleted once it's read.</p>
        {phase === 'error' && <p className="scan-error" role="alert">{error}</p>}
      </div>
    );
  }

  return (
    <div className="scan-review" aria-label="Check what we read from your label">
      <h4>Check each detail against your label</h4>
      <p className="scan-note">Tick each one when it matches. Change anything that's wrong. Leave a box empty if it isn't on the label.</p>

      {FIELDS.map(({ key, label, type, placeholder, required }) => {
        const f = parsed[key];
        const id = `scan-${key}`;
        return (
          <div className={`form-group scan-field scan-${f.state}`} key={key}>
            <label htmlFor={id}>{label}{required ? ' (needed)' : ''}</label>

            {f.state === 'choose' && (
              <div className="scan-options" role="radiogroup" aria-label={label}>
                {f.options.map((o) => {
                  const val = key === 'medicine' ? o.name : String(o);
                  return (
                    <button type="button" key={val}
                      className={`scan-option${values[key] === val ? ' selected' : ''}`}
                      aria-pressed={values[key] === val}
                      onClick={() => set(key, val)}>
                      {key === 'timesPerDay' && o === 'not daily' ? 'Not every day' : val}
                    </button>
                  );
                })}
              </div>
            )}

            {type === 'times' ? (
              <select id={id} value={values[key]} onChange={(e) => set(key, e.target.value)}>
                <option value="">Not on label</option>
                {[1, 2, 3, 4].map((n) => <option key={n} value={String(n)}>{n}</option>)}
                <option value="as needed">Only when needed</option>
              </select>
            ) : (
              <input id={id} type={type === 'number' ? 'number' : type === 'date' ? 'date' : 'text'}
                inputMode={type === 'number' ? 'decimal' : undefined}
                min={type === 'number' ? 0 : undefined}
                placeholder={placeholder || (key === 'medicine' ? 'Name on the label' : '')}
                value={values[key]} onChange={(e) => set(key, e.target.value)} />
            )}

            <small className="scan-hint">{HINT[f.state]}</small>
            <label className="inline-check scan-check">
              <input type="checkbox" checked={!!checked[key]}
                disabled={required && !values[key].trim()}
                onChange={(e) => setChecked((c) => ({ ...c, [key]: e.target.checked }))} />
              <span>{values[key] ? 'Matches my label' : 'Not on my label'}</span>
            </label>
          </div>
        );
      })}

      <div className="scan-actions">
        <button type="button" className="send-button" disabled={!allChecked} onClick={confirm}>✅ Use these details</button>
        <button type="button" className="btn scan-retry" onClick={start}>📷 Scan again</button>
        <button type="button" className="btn scan-cancel" onClick={() => { setPhase('idle'); setParsed(null); }}>Cancel</button>
      </div>
    </div>
  );
}
