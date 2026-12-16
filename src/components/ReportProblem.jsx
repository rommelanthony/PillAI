// "Report a problem" under every chat reply (closed beta). Sends the reason,
// an optional short comment, and which reply it was (answer id + log id).
// Never sends the question text.
import { useState } from 'react';
import { apiUrl } from '../apiBase.js';
import { betaSession, APP_VERSION } from '../beta.js';

const REASONS = [
  ['wrong_medicine', 'Wrong medicine'],
  ['wrong_form', 'Wrong form (e.g. tablet vs liquid)'],
  ['out_of_date', 'Out of date'],
  ['confusing', 'Confusing'],
  ['unsafe', 'Unsafe or could cause harm'],
  ['missing_info', 'Missing information'],
  ['other', 'Something else'],
];

export default function ReportProblem({ reply }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState('');
  const [comment, setComment] = useState('');
  const [state, setState] = useState('idle'); // idle | sending | sent | error
  const [error, setError] = useState('');

  if (!reply || !reply.route) return null;

  if (state === 'sent') {
    return (
      <div className="report-problem report-sent" role="status">
        Thanks. Your report has been sent and a pharmacist will look at it.
        {reason === 'unsafe' && <> If someone may be harmed now, call <a href="tel:111">111</a> or Poisons on <a href="tel:0800764766">0800 764 766</a>.</>}
      </div>
    );
  }

  if (!open) {
    return (
      <div className="report-problem">
        <button type="button" className="report-link" onClick={() => setOpen(true)}>
          Report a problem with this answer
        </button>
      </div>
    );
  }

  async function send(e) {
    e.preventDefault();
    if (!reason) { setError('Pick a reason.'); return; }
    setState('sending'); setError('');
    try {
      const res = await fetch(apiUrl('/api/report'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          reason, comment: comment.trim().slice(0, 500),
          answer_id: reply.answer_id ?? null, log_id: reply.log_id ?? null,
          route: reply.route, medicine_key: reply.medicine_key ?? null,
          session: betaSession(), app_version: APP_VERSION,
        }),
      });
      const r = await res.json();
      if (!r.ok) throw new Error(r.error || 'failed');
      setState('sent');
    } catch {
      setState('error');
      setError('Could not send the report. Please try again.');
    }
  }

  return (
    <form className="report-problem report-form" onSubmit={send}>
      <fieldset>
        <legend>What's wrong?</legend>
        {REASONS.map(([value, label]) => (
          <label key={value} className="report-reason">
            <input type="radio" name="report-reason" value={value}
              checked={reason === value} onChange={() => setReason(value)} />
            {' '}{label}
          </label>
        ))}
      </fieldset>
      <label className="report-comment">
        Tell us more (optional)
        <textarea maxLength={500} rows={3} value={comment} onChange={(e) => setComment(e.target.value)} />
      </label>
      <div className="report-privacy">Please don't include names, NHI numbers, phone numbers or other personal details.</div>
      {error && <div className="report-error" role="alert">{error}</div>}
      <div className="report-actions">
        <button type="submit" disabled={state === 'sending'}>{state === 'sending' ? 'Sending…' : 'Send report'}</button>
        <button type="button" className="report-cancel" onClick={() => { setOpen(false); setError(''); }}>Cancel</button>
      </div>
    </form>
  );
}
