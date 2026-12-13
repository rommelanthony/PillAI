// Renders one reply from /api/ask. The text is a reviewed answer or a fixed
// template, shown as plain text (never as HTML). Buttons let the user answer
// the bot's question (which form, which medicine, which topic) without typing.

const INTENT_LABELS = {
  used_for: 'What it is used for',
  dose: 'How to take it',
  side_effects: 'Side effects',
};

const FORM_LABELS = {
  oral_solid: 'Tablets or capsules',
  oral_liquid: 'Liquid (syrup or suspension)',
  inhaled: 'Inhaler',
  nasal: 'Nasal spray',
  sublingual: 'Under the tongue',
  injection: 'Injection',
  topical: 'Cream, gel or patch',
  eye_ear: 'Eye or ear drops',
  rectal_vaginal: 'Suppository or pessary',
  multiple: 'Several forms (one leaflet)',
  other: 'Another form',
  unknown: 'Another form',
};

function optionLabel(o) {
  if (o.form_group) return FORM_LABELS[o.form_group] || o.form_group;
  if (o.intent) return INTENT_LABELS[o.intent] || o.intent;
  return o.label || o.medicine_key;
}

// Turn phone numbers in fixed templates into tap-to-call links.
const PHONE = /\b(111|1737|0800 \d{3} \d{3})\b/g;
function withPhoneLinks(line, key) {
  // split() with a capture group puts the matches at the odd indexes
  return line.split(PHONE).map((p, i) =>
    i % 2 === 1
      ? <a key={`${key}-${i}`} href={`tel:${p.replace(/\s/g, '')}`} className="phone-link">{p}</a>
      : <span key={`${key}-${i}`}>{p}</span>
  );
}

function formatDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('en-NZ', { day: 'numeric', month: 'long', year: 'numeric' });
}

export default function ChatReply({ reply, onOption, disabled }) {
  if (!reply) return null;
  const { route, text, options = [], source, draft, extras } = reply;
  const healthify = (extras?.healthify || []).filter((l) => l?.url);

  // The source line is shown separately below, so strip it from the body.
  const body = String(text || '')
    .split('\n')
    .filter((l) => !l.startsWith('Source: Medsafe') && !l.startsWith('Source: Pharmac') && !l.startsWith('[UNREVIEWED DRAFT'))
    .join('\n')
    .trim();

  const isEmergency = route === 'emergency';

  return (
    <div
      className={`answer-box route-${route}${isEmergency ? ' emergency' : ''}`}
      role={isEmergency ? 'alert' : 'status'}
      aria-live={isEmergency ? 'assertive' : 'polite'}
      lang="en"
    >
      {draft && (
        <div className="draft-banner">
          Unreviewed draft (test build only). Not checked by a pharmacist.
        </div>
      )}

      <div className="answer-text" style={{ whiteSpace: 'pre-wrap' }}>
        {body.split('\n').map((line, i) => (
          <div key={i}>{line ? withPhoneLinks(line, i) : ' '}</div>
        ))}
      </div>

      {options.length > 0 && (
        <div className="reply-options" role="group" aria-label="Choose one">
          {options.map((o, i) => (
            <button
              key={i}
              type="button"
              className="reply-option"
              disabled={disabled}
              onClick={() => onOption?.(o)}
            >
              {optionLabel(o)}
            </button>
          ))}
        </div>
      )}

      {route === 'brand_switch' && source?.url && (
        <div className="answer-source">
          <div>
            Source:{' '}
            <a href={source.url} target="_blank" rel="noopener noreferrer">Pharmac brand-change notice</a>
            {source.date && <>, retrieved {formatDate(source.date)}</>}.
          </div>
          {source.reviewed_at && (
            <div>Checked by a New Zealand pharmacist on {formatDate(source.reviewed_at)}.</div>
          )}
        </div>
      )}

      {route === 'answer' && healthify.length > 0 && (
        <div className="answer-extras">
          <div className="answer-extras-label">
            {healthify[0].label || 'Extra tips from Healthify (not part of the Medsafe leaflet)'}
          </div>
          <ul>
            {healthify.slice(0, 3).map((l) => (
              <li key={l.url}>
                <a href={l.url} target="_blank" rel="noopener noreferrer">{l.title || 'Healthify'}</a>
                {l.draft ? ' (unchecked link, test build)' : ''}
              </li>
            ))}
          </ul>
        </div>
      )}

      {route === 'answer' && source?.url && (
        <div className="answer-source">
          <div>
            Source:{' '}
            <a href={source.url} target="_blank" rel="noopener noreferrer">
              {source.kind === 'data_sheet' ? 'Medsafe data sheet' : 'Medsafe consumer leaflet'}
              {source.filename ? ` (${source.filename.replace(/^DS_/, '').replace(/\.pdf$/i, '')})` : ''}
            </a>
            {source.date && (
              <>, {source.date_kind === 'retrieved' ? 'retrieved' : 'dated'} {formatDate(source.date)}</>
            )}
            .
          </div>
          {source.kind === 'data_sheet' && (
            <div className="answer-datasheet-note">
              There is no consumer leaflet for this medicine. This answer was written in plain words from the Medsafe data sheet, which is written for doctors and pharmacists.
            </div>
          )}
          {source.reviewed_at && (
            <div>Checked by a New Zealand pharmacist on {formatDate(source.reviewed_at)}.</div>
          )}
          <div className="answer-disclaimer">
            General information from the medicine leaflet, not advice for you personally. Ask your pharmacist or doctor, or call Healthline on <a href="tel:0800611116">0800 611 116</a>. In an emergency call <a href="tel:111">111</a>.
          </div>
        </div>
      )}
    </div>
  );
}
