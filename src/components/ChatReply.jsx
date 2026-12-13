// Renders one reply from /api/ask. The text is a reviewed answer or a fixed
// template, shown as plain text (never as HTML). Buttons let the user answer
// the bot's question (which form, which medicine, which topic) without typing.
import ReportProblem from './ReportProblem.jsx';

import { chatStrings } from '../i18n/chat.js';

// The server adds this English line when the user picked another language.
// The chat shows its own note in the user's language instead.
const SERVER_ENGLISH_NOTE = 'This answer is in English.';

function optionLabel(o, s) {
  if (o.form_group) return s.form(o.form_group);
  if (o.intent && !o.label) return s.intent(o.intent);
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

function formatDate(iso, tag = 'en-NZ') {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  try {
    return d.toLocaleDateString(tag, { day: 'numeric', month: 'long', year: 'numeric' });
  } catch {
    return d.toLocaleDateString('en-NZ', { day: 'numeric', month: 'long', year: 'numeric' });
  }
}

// A safety line in the user's language, with the English underneath so a
// weak translation can never hide it.
function SafetyLine({ s, k, className }) {
  return (
    <div className={className}>
      {!s.isEnglish && <div lang={s.tag}>{withPhoneLinks(s(k), `${k}-t`)}</div>}
      <div lang="en">{withPhoneLinks(s.english(k), `${k}-en`)}</div>
    </div>
  );
}

export default function ChatReply({ reply, onOption, disabled, language = 'English' }) {
  if (!reply) return null;
  const s = chatStrings(language);
  const { route, text, options = [], source, draft, extras } = reply;
  const healthify = (extras?.healthify || []).filter((l) => l?.url);

  // The source line is shown separately below, so strip it from the body.
  const body = String(text || '')
    .split('\n')
    .filter((l) => !l.startsWith('Source: Medsafe') && !l.startsWith('Source: Pharmac') && !l.startsWith('[UNREVIEWED DRAFT') && !l.startsWith(SERVER_ENGLISH_NOTE))
    .join('\n')
    .trim();

  const isEmergency = route === 'emergency';

  return (
    <div
      className={`answer-box route-${route}${isEmergency ? ' emergency' : ''}`}
      role={isEmergency ? 'alert' : 'status'}
      aria-live={isEmergency ? 'assertive' : 'polite'}
      lang={s.tag}
    >
      {draft && (
        <div className="draft-banner">{s('draftBanner')}</div>
      )}

      {/* Answers and fixed templates are English only, for now. Say so in the
          user's language before the English text. */}
      {!s.isEnglish && isEmergency && (
        <div className="answer-text answer-emergency-line" lang={s.tag}>{withPhoneLinks(s('emergencyLine'), 'em')}</div>
      )}
      {!s.isEnglish && (
        <div className="answer-language-note" role="note">{s('englishOnlyNote')}</div>
      )}

      <div className="answer-text" lang="en" style={{ whiteSpace: 'pre-wrap' }}>
        {body.split('\n').map((line, i) => (
          <div key={i}>{line ? withPhoneLinks(line, i) : ' '}</div>
        ))}
      </div>

      {options.length > 0 && (
        <div className="reply-options" role="group" aria-label={s('chooseOne')}>
          {options.map((o, i) => (
            <button
              key={i}
              type="button"
              className="reply-option"
              disabled={disabled}
              onClick={() => onOption?.(o)}
            >
              {optionLabel(o, s)}
            </button>
          ))}
        </div>
      )}

      {route === 'brand_switch' && source?.url && (
        <div className="answer-source">
          <div>
            {s('source')}:{' '}
            <a href={source.url} target="_blank" rel="noopener noreferrer">{s('brandNotice')}</a>
            {source.date && <>, {s('retrieved')} {formatDate(source.date, s.tag)}</>}.
          </div>
          {source.reviewed_at && (
            <div>{s('checkedOn', formatDate(source.reviewed_at, s.tag))}</div>
          )}
        </div>
      )}

      {route === 'answer' && healthify.length > 0 && (
        <div className="answer-extras">
          <div className="answer-extras-label">
            {s.isEnglish && healthify[0].label ? healthify[0].label : s('healthifyLabel')}
          </div>
          <ul>
            {healthify.slice(0, 3).map((l) => (
              <li key={l.url}>
                <a href={l.url} target="_blank" rel="noopener noreferrer">{l.title || 'Healthify'}</a>
                {l.draft ? s('uncheckedLink') : ''}
              </li>
            ))}
          </ul>
        </div>
      )}

      {route === 'answer' && source?.url && (
        <div className="answer-source">
          <div>
            {s('source')}:{' '}
            <a href={source.url} target="_blank" rel="noopener noreferrer">
              {source.kind === 'data_sheet' ? s('dataSheet') : s('leaflet')}
              {source.filename ? ` (${source.filename.replace(/^DS_/, '').replace(/\.pdf$/i, '')})` : ''}
            </a>
            {source.date && (
              <>, {source.date_kind === 'retrieved' ? s('retrieved') : s('dated')} {formatDate(source.date, s.tag)}</>
            )}
            .
          </div>
          {source.kind === 'data_sheet' && (
            <div className="answer-datasheet-note">{s('dataSheetNote')}</div>
          )}
          {source.reviewed_at && (
            <div>{s('checkedOn', formatDate(source.reviewed_at, s.tag))}</div>
          )}
          <SafetyLine s={s} k="disclaimer" className="answer-disclaimer" />
        </div>
      )}

      <ReportProblem key={reply.log_id ?? reply.answer_id ?? reply.text} reply={reply} />
    </div>
  );
}
