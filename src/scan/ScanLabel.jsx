// "Scan pharmacy label": photo -> on-phone OCR -> parsed fields -> the user
// checks every field against the label before anything is used.
// Nothing here is sent to a server or logged.
import React, { useState } from 'react';
import { canScanLabels, scanLabelText } from './ocr';
import { buildNameIndex, parseLabel, daysOfSupply } from './labelParser';
import { saveLabelSupply } from './supply';
import { scanStrings } from '../i18n/scan.js';
import { useUiLanguage } from '../i18n/useUiLanguage.js';
import { Both } from '../i18n/Both.jsx';

let indexPromise = null;
const loadIndex = () => {
  indexPromise ||= import('./medicine-names.json').then((m) => buildNameIndex(m.default));
  return indexPromise;
};

// Labels, placeholders and hints are in src/i18n/scan.js.
const FIELDS = [
  { key: 'medicine', icon: '💊', required: true },
  { key: 'strength', icon: '⚖️', type: 'text' },
  { key: 'directions', icon: '📝', type: 'text' },
  { key: 'unitsPerDose', icon: '🔢', type: 'number' },
  { key: 'timesPerDay', icon: '🔁', type: 'times' },
  { key: 'quantity', icon: '📦', type: 'number' },
  { key: 'repeats', icon: '🔄', type: 'number' },
  { key: 'dispensedDate', icon: '📅', type: 'date' },
];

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
  const t = scanStrings(useUiLanguage());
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
        setError('readFail');
        setPhase('error');
        return;
      }
      setParsed(result);
      setValues(initialValues(result));
      setChecked({});
      setPhase('review');
    } catch (e) {
      if (e?.code === 'cancelled') { setPhase('idle'); return; }
      setError('scanFail');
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
      <div className="scan-label" lang={t.tag}>
        <button type="button" className="send-button scan-button" onClick={start} disabled={phase === 'scanning'}>
          {phase === 'scanning' ? `🔎 ${t('reading')}` : `📷 ${t('scanButton')}`}
        </button>
        <p className="scan-note">{t('scanNote')}</p>
        {phase === 'error' && <p className="scan-error" role="alert">{t(error)}</p>}
      </div>
    );
  }

  return (
    <div className="scan-review" aria-label={t('reviewAria')} lang={t.tag}>
      <Both as="h4" parts={t.both('reviewHeading')} />
      <Both as="p" className="scan-note" parts={t.both('reviewNote')} />

      {FIELDS.map(({ key, icon, type, required }) => {
        const label = `${icon} ${t('fields')[key]}`;
        const placeholder = t('placeholders')[key] || '';
        const f = parsed[key];
        const id = `scan-${key}`;
        return (
          <div className={`form-group scan-field scan-${f.state}`} key={key}>
            <label htmlFor={id}>{label}{required ? ` ${t('needed')}` : ''}</label>

            {f.state === 'choose' && (
              <div className="scan-options" role="radiogroup" aria-label={label}>
                {f.options.map((o) => {
                  const val = key === 'medicine' ? o.name : String(o);
                  return (
                    <button type="button" key={val}
                      className={`scan-option${values[key] === val ? ' selected' : ''}`}
                      aria-pressed={values[key] === val}
                      onClick={() => set(key, val)}>
                      {key === 'timesPerDay' && o === 'not daily' ? t('notEveryDay') : val}
                    </button>
                  );
                })}
              </div>
            )}

            {type === 'times' ? (
              <select id={id} value={values[key]} onChange={(e) => set(key, e.target.value)}>
                <option value="">{t('notOnLabelOption')}</option>
                {[1, 2, 3, 4].map((n) => <option key={n} value={String(n)}>{n}</option>)}
                <option value="as needed">{t('onlyWhenNeeded')}</option>
              </select>
            ) : (
              <input id={id} type={type === 'number' ? 'number' : type === 'date' ? 'date' : 'text'}
                inputMode={type === 'number' ? 'decimal' : undefined}
                min={type === 'number' ? 0 : undefined}
                placeholder={placeholder}
                value={values[key]} onChange={(e) => set(key, e.target.value)} />
            )}

            <small className="scan-hint">{t('hints')[f.state]}</small>
            <label className="inline-check scan-check">
              <input type="checkbox" checked={!!checked[key]}
                disabled={required && !values[key].trim()}
                onChange={(e) => setChecked((c) => ({ ...c, [key]: e.target.checked }))} />
              <span>{values[key] ? t('matches') : t('notOnMyLabel')}</span>
            </label>
          </div>
        );
      })}

      <div className="scan-actions">
        <button type="button" className="send-button" disabled={!allChecked} onClick={confirm}>✅ {t('useDetails')}</button>
        <button type="button" className="btn scan-retry" onClick={start}>📷 {t('scanAgain')}</button>
        <button type="button" className="btn scan-cancel" onClick={() => { setPhase('idle'); setParsed(null); }}>{t('cancel')}</button>
      </div>
    </div>
  );
}
