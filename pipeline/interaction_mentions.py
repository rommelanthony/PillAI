"""
interaction_mentions.py - find where one Medsafe leaflet names another medicine.

Pure text code, no database and no model: gen_interactions.py feeds it the
leaflet text and the medicine name list. What it returns are CANDIDATES for a
pharmacist, never answers:

  - only text inside a leaflet's "other medicines" passage is looked at
    ("Taking other medicines", "Some medicines may interfere with ...",
    "... interacts with ..."), so a name in a storage or ingredients line
    is never reported;
  - the quote is the leaflet's own words: the passage's lead-in sentence plus
    the one line (bullet or sentence) that names the medicine, whitespace
    collapsed. quote_in_text() proves that before anything is stored;
  - a name only matches as whole words, and generic English words that are
    also brand names are never matched on their own;
  - drug classes ("NSAIDs", "medicines for depression") are matched only
    through interaction_classes.json entries a pharmacist has approved.

Leaflets do not list every interaction (Coumadin's says so outright), so the
app never says "no interaction" when nothing is found here.
"""
import hashlib
import re
import unicodedata

# Words that start an "other medicines" passage.
START = re.compile(
    r'taking other medicines|other medicines\b|may interfere with|interfere with|'
    r'\binteract(?:s|ions?)?\b|affect how .{0,60}?works|may be affected by|'
    r'should not be (?:taken|used) with|do not (?:take|use) .{0,40}? with|'
    # contraindication lists: "Do not take MOTILIUM if: ... an antibiotic,
    # such as erythromycin" (missed before 14 Dec, the most serious kind)
    r'\b(?:do|must) not (?:take|use|have|be given)\b[^\n]{0,60}?\bif\b',
    re.I)
# A line that clearly starts something else ends the passage.
STOP_LINE = re.compile(
    r'^(?:if you have not told|how (?:to|much|long|do i|should)|when to (?:take|use)|'
    r'while you are (?:using|taking)|things (?:you must|to be careful)|'
    r'what (?:is|are) .{0,40}used for|side effects|storage|product description|'
    r'pregnan|breast-?feeding|driving or using|use in children|'
    r'\d+\.\s+(?:how|what|are there|while|side|storage|product|before)|'
    r'what should i know|using |taking [a-z]+ for the first time|before you start to (?:take|use) (?:it|\w+)\s*$)', re.I)
MAX_LINES = 160  # long lists (voriconazole: 120+ lines) must not be cut off
BULLET = re.compile(r'^\s*(?:[−–•●▪◦·*]|-\s|o\s|o$|\d+[.)]\s)')

SALTS = set(('hydrochloride hcl sodium potassium calcium magnesium phosphate sulfate sulphate '
             'maleate fumarate tartrate succinate monohydrate dihydrate trihydrate hemihydrate besylate besilate '
             'mesylate mesilate citrate acetate hyclate bromide hydrobromide nitrate lactate gluconate '
             'dipropionate propionate valerate disodium dihydrochloride embonate pamoate oxalate '
             'carbonate bicarbonate chloride').split())  # lithium-carbonate -> "lithium"

# Never a medicine name on its own here: the chat engine's stop list
# (api/_lib/engine.js STOP: brands that are English words, junk corpus names)
# plus words every "other medicines" passage uses. "beta" matched
# betamethasone in "beta blockers" before it was listed.
STOP = set("""a an and are as at be been but by can could did do does doing done for from get gets
got had has have having he her him his how i if in into is it its me my no not of on or our please she should
so than that the their them then there these they this those to too up us was we were what whats when where
which who why will with would you your yours take taking taken took use used using uses side effect effects
dose doses dosage tablet tablets pill pills capsule capsules medicine medicines medication medications meds
drug drugs day daily week weekly time times morning night tell know need want feel make makes made help ok
okay safe normal usual usually liquid syrup cream inhaler injection drops eye ear available investigate
vaccine vaccines infection infections migraine headache pain cold flu cough fever beta equine plus forte
original extra strength junior adult adults child children baby kids hydrochloride sodium potassium calcium
phosphate sulfate sulphate acid salt water oral solution suspension film coated blood pressure heart sugar
diabetes asthma sleep sleeping anxiety depression antibiotic antibiotics antidepressant painkiller
painkillers blue white pink red yellow green orange big small new old other some include including such
alcohol food foods vitamin vitamins supplement supplements herbal remedies juice doctor pharmacist relief
allergy hayfever antacid antacids laxative laxatives contraceptive contraceptives steroid steroids
hormone hormones medicianz glucose intestine lactose galactose""".split())  # Medicianz: a maker's prefix

MIN_LEN = 4


def normalize(s):
    """Same idea as api/_lib/text.js normalize(): lower case, accents and
    trademark signs dropped, everything else that isn't a letter or digit is a space."""
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r'[™®©]', ' ', s)
    s = re.sub(r"[’‘`]", "'", s)
    s = re.sub(r"'s\b", '', s)
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def squash(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def qhash(s):
    return hashlib.sha256(squash(s).encode('utf-8')).hexdigest()[:24]


def base_key(key):
    parts = (key or '').split('-')
    while len(parts) > 1 and parts[-1] in SALTS:
        parts.pop()
    return '-'.join(parts)


# ── passages ────────────────────────────────────────────────────────────────
def passages(text):
    """Yield (lead_in, [items]) for every "other medicines" passage.
    lead_in: the sentence that opened the passage (up to the first bullet).
    items:   each bullet, or each sentence when the passage has no bullets."""
    lines = [l.rstrip() for l in (text or '').splitlines()]
    i = 0
    while i < len(lines):
        # "allergic to ... other medicines such as penicillin" is an allergy
        # line, not an interaction.
        near = ' '.join(lines[max(0, i - 2):i + 1])
        if not START.search(lines[i]) or re.search(r'allerg', near, re.I):
            i += 1
            continue
        block = [lines[i]]
        j = i + 1
        while j < len(lines) and j - i < MAX_LINES:
            ln = lines[j]
            if ln.strip() and STOP_LINE.match(ln.strip()):
                break
            # a new lead-in ("Some medicines may interfere with ...") starts
            # its own passage, so it isn't glued onto the last bullet
            prev = next((b.strip() for b in reversed(block) if b.strip()), '')
            if (ln.strip() and not BULLET.match(ln) and START.search(ln)
                    and re.search(r'[.:;!?]$', prev) and any(BULLET.match(b) for b in block)):
                break
            block.append(ln)
            j += 1
        lead, items = split_items(block)
        if items:
            yield lead, items
        i = j


def split_items(block):
    """Lead-in text before the first bullet, then one item per bullet (wrapped
    lines joined). Without bullets, one item per sentence."""
    lead, items, cur, seen_bullet = [], [], None, False
    for ln in block:
        if not ln.strip():
            continue
        if BULLET.match(ln):
            seen_bullet = True
            if cur is not None:
                items.append(squash(' '.join(cur)))
            rest = BULLET.sub('', ln, count=1).strip()
            cur = [rest] if rest else []
        elif seen_bullet:
            t = ln.strip()
            prev = cur[-1] if cur else ''
            # A capitalised line after a finished sentence is not this
            # bullet's wrapped text: it starts a paragraph of its own.
            new_para = t[:1].isupper() and re.search(r'[.!?]$', prev)
            if cur and new_para:
                items.append(squash(' '.join(cur)))
                cur = [t]  # a new paragraph: its own item
            elif cur is not None:
                cur.append(t)
            else:
                cur = [t]
        else:
            lead.append(ln.strip())
    if cur:
        items.append(squash(' '.join(cur)))
    lead_text = squash(' '.join(lead))
    if not seen_bullet:
        sentences = [squash(s) for s in re.split(r'(?<=[.!?])\s+', lead_text) if squash(s)]
        return '', sentences
    # a bullet that runs on into the next paragraph: cut at the first sentence
    # end followed by a capital, which is where the leaflet moved on.
    out = []
    for it in items:
        m = re.search(r'[.;]\s+(?=[A-Z][a-z])', it)
        out.append(it[:m.start() + 1] if m and m.start() > 15 else it)
    last = [s for s in re.split(r'(?<=[.!?])\s+', lead_text) if s.strip()]
    lead_sentence = ' '.join(last[-2:]) if last else ''
    return lead_sentence, [o for o in out if o]


# ── names ───────────────────────────────────────────────────────────────────
class Names:
    """Medicine name lexicon: normalized name -> set of medicine ids.

    medicines: [(id, key, generic_name)]; names: [(medicine_id, name, kind)];
    classes: [{'phrase': ..., 'members': [base keys], 'approved': bool}]"""

    def __init__(self, medicines, names, classes=()):
        self.key_of = {int(i): k for i, k, _ in medicines}
        self.index = {}
        for mid, key, generic in medicines:
            self._add(generic, mid)
            self._add((key or '').replace('-', ' '), mid)
            self._add(base_key(key or '').replace('-', ' '), mid)
        for mid, name, kind in names:
            if int(mid) not in self.key_of:
                continue
            first = (name or '').split(',')[0]
            self._add(first, mid)
            self._add(re.sub(r'\([^)]*\)', ' ', first), mid)
        self.max_tokens = max((len(k.split()) for k in self.index), default=1)
        by_base = {}
        for mid, key in self.key_of.items():
            by_base.setdefault(base_key(key), set()).add(mid)
        self.classes = []
        for c in classes:
            if not c.get('approved'):
                continue
            ids = set()
            for m in c.get('members', []):
                ids |= by_base.get(m, set())
            if ids:
                self.classes.append((re.compile(c['phrase'], re.I), c['phrase'], ids))

    def _add(self, raw, mid):
        k = normalize(raw)
        k = ' '.join(t for t in k.split() if not re.fullmatch(r'\d[\d.,/]*(?:mg|mcg|ml|g|iu)?|mg|mcg|ml', t))
        if len(k) < MIN_LEN or (' ' not in k and (k in STOP or k[0].isdigit())):
            return
        self.index.setdefault(k, set()).add(int(mid))

    def same_medicine(self, a, b):
        return base_key(self.key_of.get(a, '')) == base_key(self.key_of.get(b, ''))

    def find(self, item):
        """[(matched words, medicine ids, kind)] in one item, longest names first."""
        toks = normalize(item).split()
        used = [False] * len(toks)
        out = []
        for n in range(min(self.max_tokens, len(toks)), 0, -1):
            for i in range(len(toks) - n + 1):
                if any(used[i:i + n]):
                    continue
                k = ' '.join(toks[i:i + n])
                if k in self.index:
                    out.append((k, self.index[k], 'name'))
                    for x in range(i, i + n):
                        used[x] = True
        for rx, phrase, ids in self.classes:
            m = rx.search(item)
            if m:
                out.append((m.group(0), ids, 'class'))
        return out


# ── candidates ──────────────────────────────────────────────────────────────
def quote_in_text(quote, text):
    """Every part of the quote is in the leaflet text (whitespace collapsed)."""
    t = squash(text)
    return all(squash(p) in t for p in quote.split(' … ') if p.strip())


ALLERGY = re.compile(r'allergic\b|allerg(?:y|ies) to\b|have (?:had )?an? allerg|hypersensitiv', re.I)
# "medicines for nicotine dependence" names a condition, not nicotine.
NOT_THE_MEDICINE = re.compile(r'^\s*(?:dependence|addiction|withdrawal|replacement therapy)\b')


def candidates(text, leaflet_mid, names, filename=''):
    """[{other_medicine_id, quote, matched_term, match_kind}] for one leaflet.
    filename: the leaflet's file name. A term inside it is the leaflet's own
    product (Rexair's leaflet naming "Rexair" filed under another medicine)."""
    leaflet_mid = int(leaflet_mid)
    own = normalize(re.sub(r'\.pdf$', '', filename or '', flags=re.I)).replace(' ', '')
    found = {}
    for lead, items in passages(text):
        if ALLERGY.search(lead):
            continue  # "Do not take it if you have an allergy to: ..." lists allergies
        for it in items:
            if ALLERGY.search(it):
                continue  # "allergic to penicillin" is an allergy line, not an interaction
            norm_it = normalize(it)
            for term, ids, kind in names.find(it):
                if own and len(term) >= 4 and term.replace(' ', '') in own:
                    continue
                at = norm_it.find(term)
                if kind == 'name' and at >= 0 and NOT_THE_MEDICINE.match(norm_it[at + len(term):]):
                    continue
                for oid in ids:
                    if oid == leaflet_mid or names.same_medicine(oid, leaflet_mid):
                        continue
                    quote = f'{lead} … {it}' if lead else it
                    key = (oid, qhash(quote))
                    if key in found:
                        continue
                    if not quote_in_text(quote, text):
                        continue  # never store words the leaflet doesn't have
                    found[key] = dict(other_medicine_id=oid, quote=quote, matched_term=term, match_kind=kind)
    # a name match beats a class match for the same medicine and line
    named = {(r['other_medicine_id'], r['quote']) for r in found.values() if r['match_kind'] == 'name'}
    return [r for r in found.values()
            if r['match_kind'] == 'name' or (r['other_medicine_id'], r['quote']) not in named]
