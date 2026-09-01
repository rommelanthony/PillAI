// /api/chat.js
// Vercel Node serverless function — OpenAI Responses API + File Search.
//
// MIGRATION NOTE (Aug 2026): the Assistants API (/v1/assistants, /v1/threads,
// /v1/runs) was sunset on 26 Aug 2026. This file replaces that flow with a
// single /v1/responses call. The vector store is unaffected and is reused.
//
// Required env:
//   OPENAI_API_KEY
//   OPENAI_VECTOR_STORE_ID   (vs_...)  — falls back to the known Pill-AI store
// Optional env:
//   OPENAI_MODEL             (default gpt-4o-mini — review this, it is old)
//   OPENAI_PROJECT_ID
//
// ASSISTANT_ID is no longer used and can be deleted from Vercel.

const DEFAULT_MODEL = process.env.OPENAI_MODEL || 'gpt-4o-mini';
const VECTOR_STORE_ID =
  process.env.OPENAI_VECTOR_STORE_ID || 'vs_681bf61f65d88191a1f9e1c57e68593a';

// How many CMI chunks to retrieve. Fewer = faster + cheaper. 3-5 is plenty
// for a single-medicine question.
const MAX_RESULTS = 5;

/* 🔒 Domain guard: allow only medicine-related questions */
const MED_KEYWORDS = [
  'medicine','medicines','medication','medications','drug','drugs',
  'dose','dosing','dosage','side effect','side effects','adverse effect','adverse effects',
  'interact','interaction','interactions','contraindication','contraindications',
  'tablet','capsule','syrup','inhaler','antibiotic','painkiller','analgesic',
  'prescription','rx','over the counter','otc',
  'pregnancy','breastfeeding','lactation','storage','with food','on empty stomach',
  'missed dose','overdose','cmi','consumer medicine information','medsafe',
  'new zealand formulary','nz formulary','pharmac'
];

const OFF_TOPIC_HINTS = [
  'capital of','recipe','how to cook','weather','population',
  'currency of','president of','lyrics','movie plot'
];

function normalizeText(s = '') {
  return String(s)
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}
function isMedicineQuestion(q = '') {
  const text = normalizeText(q);
  if (!text || text.length < 3) return false;
  if (OFF_TOPIC_HINTS.some(h => text.includes(h))) return false;
  if (MED_KEYWORDS.some(k => text.includes(k))) return true;
  if (/^what (should|can) i take for /.test(text)) return true;
  if (/^can i take .* with /.test(text)) return true;
  return false;
}
function looksMedicineAnswer(s = '') {
  const t = normalizeText(s);
  if (!t) return false;
  if (OFF_TOPIC_HINTS.some(h => t.includes(h))) return false;
  if (MED_KEYWORDS.some(k => t.includes(k))) return true;
  if (t.includes('pill ai only answers questions about medicines using medsafe consumer medicine information')) return true;
  return false;
}
function stripInlineCitations(s = '') {
  return String(s)
    .replace(/\s*[【\[][^】\]\n]{1,120}[】\]]/g, '')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}
function tidyStyle(s = '') {
  let out = String(s).replace(/\r/g, '');
  out = out.replace(/\n[^\n]*what to do\s*:\s*/i, '\n\n');
  out = out
    .replace(/^\s*(✅|📌|⚠️|👉|🔹|•|\*|–|—)\s*/gm, '')
    .replace(/(✅|📌|⚠️|👉|🔹)/g, '');
  out = out.replace(/^\s*(key points?|what to do|safety first)\s*:\s*/gim, '');
  out = out.replace(/([:.!?])\s*-\s+/g, '$1\n- ');
  out = out.replace(/\s+-\s+(?=[A-Za-z(])/g, '\n- ');
  out = out.replace(/-\s+/g, '- ');
  out = out.replace(/\n{3,}/g, '\n\n');
  out = out.replace(/\n(?!-|\n)/g, ' ');
  out = out.replace(/[ \t]+/g, ' ').trim();
  out = out.replace(/\s*source:\s*/i, '\nSource: ');
  return out;
}

// --- Language canonicalization (no i18n lib needed) ---
function canonicalLanguage(uiLang = 'English') {
  const map = {
    'English': 'English',
    'Te Reo Māori': 'Te Reo Māori',
    'Samoan': 'Samoan',
    'Mandarin': 'Mandarin',
    'Te Reo Maori': 'Te Reo Māori',
    'Maori': 'Te Reo Māori',
    'Māori': 'Te Reo Māori',
    'Chinese (Simplified)': 'Mandarin',
    'Chinese': 'Mandarin',
    'Zh-CN': 'Mandarin',
  };
  return map[uiLang] || 'English';
}

// Headers. NOTE: the assistants=v2 beta header is gone — Responses is GA.
function buildHeaders(apiKey, projectId, includeJson = true) {
  return {
    ...(includeJson ? { 'Content-Type': 'application/json' } : {}),
    'Authorization': `Bearer ${apiKey}`,
    ...(projectId ? { 'OpenAI-Project': projectId } : {})
  };
}

function sendAnswer(res, text) {
  return res.status(200).json({ answer: text });
}

function endStream(res, text) {
  if (!res.headersSent) {
    res.writeHead(200, {
      'Content-Type': 'text/plain; charset=utf-8',
      'Cache-Control': 'no-cache, no-transform',
      'Connection': 'keep-alive',
      'X-Accel-Buffering': 'no',
    });
  }
  if (text) res.write(text);
  try { res.end(); } catch {}
}

const NOT_IN_CMI =
  "Sorry, I don't have information on that in the Medsafe Consumer Medicine Information. " +
  "Please check with a pharmacist or your GP to be sure.";

function buildInstructions(targetLanguage) {
  return `
You are Pill-AI, a New Zealand medicine information assistant.

GROUNDING:
- Answer ONLY from the Medsafe Consumer Medicine Information retrieved by file search.
- If the retrieved text does not support an answer, reply exactly: "${NOT_IN_CMI}"
- Never use general knowledge or the open web. Never name a medicine that does not
  appear in the retrieved text (for example, do not mention overseas brands).

LANGUAGE:
- You MUST answer exclusively in ${targetLanguage}. If the user asks in another
  language, translate internally but output strictly in ${targetLanguage}.

STYLE:
- Plain text only. No emojis, no headings.
- 1-2 sentence summary first.
- If you need a list, use one-line "- " bullets (max 6).
- Optionally end with: "Source: Medsafe Consumer Medicine Information."
- Do NOT include inline citation markers such as [4:10] or [1].

SAFETY:
- Do not diagnose, and do not recommend a medicine the user has not named.
- For missed doses, overdose, pregnancy/breastfeeding or serious side effects,
  lead with the safety point and refer to a pharmacist or doctor.
`.trim();
}

export default async function handler(req, res) {
  if (req.method !== 'POST') return res.status(405).json({ error: 'Method not allowed' });

  const apiKey = process.env.OPENAI_API_KEY;
  const projectId = process.env.OPENAI_PROJECT_ID || '';

  const wantStream =
    (req.query && String(req.query.stream).toLowerCase() === '1') ||
    (req.url && /\bstream=1\b/.test(req.url));

  if (!apiKey || !VECTOR_STORE_ID) {
    const msg = '⚠️ Pill-AI server is not configured (missing API key or vector store ID).';
    return wantStream ? endStream(res, msg) : sendAnswer(res, msg);
  }

  const body = req.body || {};
  const question = typeof body.question === 'string' ? body.question.trim() : '';
  const language = canonicalLanguage(
    typeof body.language === 'string' ? body.language : 'English'
  );
  const targetLanguage = (language === 'Mandarin') ? 'Chinese (Simplified)' : language;

  if (question.length < 3) {
    return wantStream
      ? endStream(res, 'Please send a valid question')
      : res.status(400).json({ error: 'Please send a valid question' });
  }

  // Cheap front gate — only meaningful for English input.
  if (targetLanguage === 'English' && !isMedicineQuestion(question)) {
    const refusal =
      "Pill-AI only answers medicine questions using NZ Medsafe Consumer Medicine Information.\n" +
      "Try asking things like:\n" +
      "• “What’s the usual adult dose of amoxicillin?”\n" +
      "• “Can ibuprofen be taken with paracetamol?”\n" +
      "• “Common side effects of sertraline?”\n" +
      "• “What should I do if I miss a dose of metformin?”";
    return wantStream ? endStream(res, refusal) : sendAnswer(res, refusal);
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 60_000);

  const payload = {
    model: DEFAULT_MODEL,
    instructions: buildInstructions(targetLanguage),
    input: `Please answer ONLY in ${targetLanguage}. ${question}`,
    tools: [{
      type: 'file_search',
      vector_store_ids: [VECTOR_STORE_ID],
      max_num_results: MAX_RESULTS,
    }],
    include: ['file_search_call.results'],
    ...(wantStream ? { stream: true } : {}),
  };

  try {
    const apiRes = await fetch('https://api.openai.com/v1/responses', {
      method: 'POST',
      headers: {
        ...buildHeaders(apiKey, projectId, true),
        ...(wantStream ? { Accept: 'text/event-stream' } : {}),
      },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });

    if (!apiRes.ok) {
      const detail = await apiRes.text().catch(() => '');
      console.error('[chat] OpenAI HTTP', apiRes.status, detail.slice(0, 500));
      const msg = apiRes.status === 401 ? '⚠️ Pill-AI setup issue: invalid API key.'
                : apiRes.status === 429 ? '⚠️ Pill-AI is busy right now. Please try again shortly.'
                : '⚠️ Pill-AI could not reach the medicine information service.';
      clearTimeout(timeout);
      return wantStream ? endStream(res, msg) : sendAnswer(res, msg);
    }

    // === STREAMING BRANCH ===
    if (wantStream) {
      res.writeHead(200, {
        'Content-Type': 'text/plain; charset=utf-8',
        'Cache-Control': 'no-cache, no-transform',
        'Connection': 'keep-alive',
        'X-Accel-Buffering': 'no',
      });

      if (!apiRes.body) {
        clearTimeout(timeout);
        res.write('⚠️ No stream body from OpenAI.');
        return res.end();
      }

      const reader = apiRes.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      // GROUNDING GATE.
      // File search runs before text generation, so we hold the first tokens
      // until we have seen evidence that retrieval actually happened. If the
      // response completes with no retrieval, we discard the buffered text and
      // send the refusal instead — the model never gets to answer from its own
      // knowledge. (This is what would have caught the "Tylenol for a 12 year
      // old" answer.)
      let sawRetrieval = false;
      let pending = '';
      let wroteAnything = false;

      // Do NOT clean/trim per-chunk; that deletes spaces at chunk boundaries.
      // The client cleans the accumulated text.
      const clean = (raw = '') => raw.replace(/\s*[【\[][^】\]\n]{1,120}[】\]]/g, '');

      const emit = (raw = '') => {
        const text = clean(raw);
        if (!text) return;
        if (sawRetrieval) {
          if (pending) { res.write(pending); pending = ''; }
          res.write(text);
          wroteAnything = true;
        } else {
          pending += text;
        }
      };

      const flushPending = () => {
        if (pending && sawRetrieval) {
          res.write(pending);
          pending = '';
          wroteAnything = true;
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split('\n\n');
        buffer = frames.pop() || '';

        for (const frame of frames) {
          const lines = frame.split('\n').filter(Boolean);
          const eventLine = lines.find(l => l.startsWith('event:'));
          const dataLine  = lines.find(l => l.startsWith('data:'));
          if (!dataLine) continue;

          const eventName = eventLine ? eventLine.replace(/^event:\s*/, '').trim() : '';
          const jsonStr   = dataLine.replace(/^data:\s*/, '').trim();
          if (!jsonStr || jsonStr === '[DONE]') continue;

          let payloadObj;
          try { payloadObj = JSON.parse(jsonStr); } catch { continue; }

          // Any file_search activity counts as retrieval having run.
          if (eventName.includes('file_search')) {
            sawRetrieval = true;
            flushPending();
            continue;
          }
          // A citation annotation is the strongest possible signal.
          if (eventName.includes('annotation')) {
            sawRetrieval = true;
            flushPending();
            continue;
          }

          switch (eventName) {
            case 'response.output_text.delta': {
              const t = payloadObj?.delta?.text ?? payloadObj?.delta;
              if (typeof t === 'string') emit(t);
              break;
            }
            case 'response.completed':
            case 'response.output_text.done':
            case 'response.done':
              break;
            case 'response.failed':
            case 'response.incomplete':
              console.error('[chat] stream terminal', eventName);
              break;
            default: {
              const t =
                (typeof payloadObj?.delta === 'string' ? payloadObj.delta : null) ||
                payloadObj?.delta?.text ||
                payloadObj?.delta?.content?.[0]?.text?.value ||
                '';
              if (t) emit(t);
            }
          }
        }
      }

      clearTimeout(timeout);

      // Nothing retrieved → refuse rather than shipping ungrounded text.
      if (!sawRetrieval && !wroteAnything) {
        console.warn('[chat] no retrieval evidence — refusing');
        res.write(NOT_IN_CMI);
      } else if (pending) {
        // Retrieval never confirmed but we have buffered text: still refuse.
        console.warn('[chat] buffered text with no retrieval evidence — refusing');
        res.write(NOT_IN_CMI);
      }
      try { res.end(); } catch {}
      return;
    }

    // === NON-STREAMING BRANCH ===
    const data = await apiRes.json();
    clearTimeout(timeout);

    // Extract assistant text.
    let answer = (typeof data.output_text === 'string' ? data.output_text : '').trim();
    if (!answer) {
      const parts = Array.isArray(data.output) ? data.output : [];
      answer = parts
        .flatMap(p => Array.isArray(p?.content) ? p.content : [])
        .map(c => (typeof c?.text === 'string' ? c.text : c?.text?.value) || '')
        .join('')
        .trim();
    }

    // GROUNDING GATE: require at least one file citation.
    let sawCitation = false;
    try {
      for (const item of (data.output || [])) {
        if (item?.type === 'file_search_call') { sawCitation = true; break; }
        for (const c of (item?.content || [])) {
          if ((c?.annotations || []).some(a => a?.type === 'file_citation')) {
            sawCitation = true; break;
          }
        }
        if (sawCitation) break;
      }
    } catch { /* fall through to refusal */ }

    if (!sawCitation) {
      console.warn('[chat] no file citations in response — refusing');
      return sendAnswer(res, NOT_IN_CMI);
    }

    const REFUSAL = 'Sorry — Pill-AI only answers questions about medicines using Medsafe Consumer Medicine Information.';
    if (answer) {
      if (targetLanguage === 'English' && !looksMedicineAnswer(answer)) {
        return sendAnswer(res, REFUSAL);
      }
      return sendAnswer(res, tidyStyle(stripInlineCitations(answer)));
    }

    return sendAnswer(res, '⚠️ No response received.');
  } catch (err) {
    clearTimeout(timeout);
    if (err?.name === 'AbortError') {
      return wantStream ? endStream(res, '⚠️ Request timed out.') : sendAnswer(res, '⚠️ Pill-AI server request timed out.');
    }
    console.error('[chat] unexpected', err);
    return wantStream ? endStream(res, '⚠️ Unexpected server error.') : sendAnswer(res, '⚠️ Unexpected server error.');
  }
}
