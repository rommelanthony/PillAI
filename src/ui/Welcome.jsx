// src/ui/Welcome.jsx
//
// First-run welcome: what Pill-AI is, the privacy promise, pick a language,
// then one clear first step. Shown once per phone.

import { useState } from 'react';

import { markWelcomeSeen as markSeen } from './firstRun';

const LANGS = [
  ['English', 'English', 'Welcome'],
  ['Te Reo Māori', 'Te Reo Māori', 'Nau mai'],
  ['Samoan', 'Gagana Sāmoa', 'Talofa'],
  ['Mandarin', '中文', '欢迎'],
];

const STEPS = [
  {
    icon: '💊',
    title: 'Medicine answers you can trust',
    body: 'Ask about any medicine used in New Zealand. Answers come from the official Medsafe leaflet and are checked by a New Zealand pharmacist.',
  },
  {
    icon: '🔒',
    title: 'Private by design',
    body: 'No account, no sign-up. Your medicines, doses and diary stay on this phone. Pill-AI is free.',
  },
];

export default function Welcome({ language, setLanguage, onDone }) {
  const [step, setStep] = useState(0);
  const finish = (where) => { markSeen(); onDone(where); };
  const last = step === STEPS.length;
  return (
    <div className="modal-backdrop welcome-backdrop" role="dialog" aria-modal="true" aria-labelledby="welcome-title">
      <div className="welcome">
        {!last ? (
          <>
            <div className="welcome-icon" aria-hidden="true">{STEPS[step].icon}</div>
            <h2 id="welcome-title">{STEPS[step].title}</h2>
            <p>{STEPS[step].body}</p>
            <div className="welcome-actions">
              <button className="send-button" onClick={() => setStep(step + 1)}>Next</button>
              <button className="linkish" onClick={() => finish('ask')}>Skip</button>
            </div>
          </>
        ) : (
          <>
            <h2 id="welcome-title">Pick your language</h2>
            <div className="welcome-langs" role="radiogroup" aria-label="Language">
              {LANGS.map(([key, label, hello]) => (
                <button key={key} role="radio" aria-checked={language === key} className={language === key ? 'chip active' : 'chip'} onClick={() => setLanguage(key)}>
                  <strong>{hello}</strong> · {label}
                </button>
              ))}
            </div>
            <p className="mymeds-small muted">Buttons and safety notes change language. Medicine answers stay in checked English for now.</p>
            <h2>What would you like to do first?</h2>
            <div className="welcome-actions column">
              <button className="send-button" onClick={() => finish('track')}>➕ Add my medicines and reminders</button>
              <button className="send-button secondary" onClick={() => finish('ask')}>💬 Ask about a medicine</button>
            </div>
          </>
        )}
        <div className="welcome-dots" aria-hidden="true">
          {[...STEPS, null].map((_, i) => <span key={i} className={i === step ? 'on' : ''} />)}
        </div>
      </div>
    </div>
  );
}
