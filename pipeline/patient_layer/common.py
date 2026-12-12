"""
Shared pieces for the patient layer (12 Dec 2026):
  - the plain-language STYLE block (Year 8, "Key points:" first line)
  - readability score (Flesch-Kincaid grade, no external libs)
  - the grounding gate every new or rewritten body must pass before it is written

Grounding rules are the same as generate_answers.py: Medsafe leaflet text only,
no invented figures, no invented frequency words, nothing the leaflet insists on
may be dropped. Anything that fails the gate is NOT written; it is logged.
"""
import json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)

import dose_numbers            # check 18
import frequency_claims        # ungraded frequency words
import omission                # dropped directives / escalation

PLAIN_STYLE = """
PLAIN LANGUAGE — write for a Year 8 reader (about age 12-13):
- FIRST LINE: start with exactly "Key points: " followed by one or two short \
sentences that give the most important thing to know or do. If the leaflet \
gives a safety instruction (a limit, a warning, when to get help), it goes in \
the key points.
- Then a blank line, then the rest of the answer.
- Short sentences, mostly under 15 words. One idea per sentence.
- Common words. Say "doctor" not "physician", "swelling" not "oedema", "liver" \
not "hepatic", "tummy" or "stomach" not "abdominal". When a medical word has \
no everyday word, keep it and explain it in a few words.
- Use "you" and "your". Use active voice.
- Bullets start with "- ". At most 6 bullets. No headings, no markdown, no emojis.
- About 60-150 words. Go longer only to keep a safety instruction.
- Never drop or soften a limit, figure, warning or "get help now" instruction \
to make the text simpler. Keep every dose figure exactly as written, with its \
unit. Keep the medicine's own name.
- Never say what is missing ("no instructions are given", "the time is not \
given", "it does not say"). Leave out anything you have no text for.
- If the original says something in CAPITALS (for example ONCE A WEEK), keep \
the capitals."""

# ── readability ─────────────────────────────────────────────────────────────
_V = re.compile(r'[aeiouy]+')


def _syll(w):
    w = w.lower()
    if len(w) <= 3:
        return 1
    w = re.sub(r'(?:[^laeiouy]es|ed|[^laeiouy]e)$', '', w)
    w = re.sub(r'^y', '', w)
    return max(1, len(_V.findall(w)))


def fk_grade(text):
    t = re.sub(r'^Key points:\s*', '', text or '')
    # bullets are sentences
    sents = [s for s in re.split(r'[.!?]+\s|\n+', t) if re.search(r'[A-Za-z]', s)]
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", t)
    if not words or not sents:
        return 0.0
    syl = sum(_syll(w) for w in words)
    return round(0.39 * len(words) / len(sents) + 11.8 * syl / len(words) - 15.59, 1)


# ── the gate ────────────────────────────────────────────────────────────────
SAFETY = json.load(open(os.path.join(PIPE, 'safety_fixes.json'), encoding='utf-8'))['fixes']
SAFETY_BY_ID = {f['answer_id']: f for f in SAFETY}

LEAK = re.compile(r'\b(?:this|the) (?:section|leaflet|supplied|information provided|text)\b|'
                  r'not stated here|\bTGA\b|AUST R|13 ?11 ?26|'
                  r'\bno (?:\w+ )?(?:instructions?|information|advice|details?) (?:is|are|was|were) '
                  r'(?:given|provided|stated|included)|\b(?:is|are) not (?:given|provided|stated|mentioned)\b|'
                  r'\bthe information (?:does not|doesn.t)|\bdoes not (?:give|say|mention|state)\b', re.I)


def gate(body, section_text, document_text, intent, answer_id=None, old_body=None):
    """Return a list of problems. Empty list = safe to write (still unreviewed)."""
    probs = []
    if not body.startswith('Key points:'):
        probs.append('no "Key points:" first line')
    hard, _soft = dose_numbers.compare(body, section_text, document_text)
    if hard:
        probs.append('figure not in leaflet: ' + ', '.join(dose_numbers.fmt(c) for c, _ in hard))
    ung = frequency_claims.ungraded_source(body, section_text)
    if ung:
        probs.append('frequency word the leaflet does not grade: ' + ', '.join(ung))
    scope = intent if intent in ('dose', 'used_for', 'side_effects') else 'dose'
    if intent in ('dose', 'used_for', 'side_effects', 'how_to_take'):
        for name, quote in omission.dropped_directives(body, section_text, scope):
            probs.append(f'dropped directive: {name}')
    if omission.dropped_escalation(body, section_text) and intent in ('dose', 'side_effects'):
        probs.append('dropped escalation (leaflet says get urgent help)')
    if LEAK.search(body):
        probs.append('mentions the source / Australian detail')
    if old_body is not None:
        # a rewrite may not lose a figure the reviewed-style answer carried
        lost = dose_numbers.claims(old_body) - dose_numbers.claims(body)
        if lost:
            probs.append('rewrite lost figure(s): ' + ', '.join(dose_numbers.fmt(c) for c in sorted(lost)))
        for kw in ('0800 POISON', '111', 'CARM', 'ONCE A WEEK'):
            if kw in old_body and kw not in body:
                probs.append(f'rewrite lost "{kw}"')
    fix = SAFETY_BY_ID.get(answer_id)
    if fix:
        for pat in fix['require']:
            if not re.search(pat, body):
                probs.append(f'hand safety fix lost: {fix["label"]} /{pat}/')
    return probs


# ── OpenAI ──────────────────────────────────────────────────────────────────
_client = None


def chat(system, user, model, tries=3):
    global _client
    if _client is None:
        from openai import OpenAI
        import db
        _client = OpenAI(api_key=db.openai_key())
    for k in range(tries):
        try:
            r = _client.chat.completions.create(
                model=model, messages=[{'role': 'system', 'content': system},
                                       {'role': 'user', 'content': user}])
            return (r.choices[0].message.content or '').strip()
        except Exception as e:  # noqa
            if k == tries - 1:
                raise
            time.sleep(3 * (k + 1))
