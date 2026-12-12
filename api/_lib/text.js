// Pill-AI chat layer: text classifiers and fixed templates.
//
// Everything a user can read comes from two places only: a pharmacist-reviewed
// answer body from the `answers` table, or one of the fixed templates below.
// There is no model call anywhere on this path. Templates never echo the
// user's own words, only canonical medicine names from the database.

export const HEALTHLINE = '0800 611 116';
export const POISONS = '0800 764 766';

export function normalize(s = '') {
  return String(s)
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[™®©]/g, ' ')
    .replace(/[’‘`]/g, "'")
    .replace(/'s\b/g, '')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}


// ---------------------------------------------------------------------------
// Spelling. The classifiers below are keyword rules, so a misspelt keyword
// ("sucide", "side efects", "pregant") would slip past them. correctSpelling()
// returns a second copy of the question with those words fixed; every
// classifier runs on both copies. The corrected copy is only ever matched
// against, never shown. Safety words with an everyday near-neighbour
// ("overdose"/"overdone", "poison"/"prison") are fixed from a list only, never
// by edit distance.
// ---------------------------------------------------------------------------
const FIXES = {
  // emergency
  sucide: 'suicide', suiside: 'suicide', suicde: 'suicide', sucidal: 'suicidal', suicdal: 'suicidal', suacide: 'suicide',
  suicied: 'suicide', siucide: 'suicide', suiced: 'suicide', suiside: 'suicide', suisidal: 'suicidal', sucicide: 'suicide',
  overdoes: 'overdose', overdoesd: 'overdosed', overdosd: 'overdosed', overdoce: 'overdose', ovredose: 'overdose',
  overdos: 'overdose', overdoze: 'overdose', overdozed: 'overdosed', ovedose: 'overdose', overdosee: 'overdose', odd: null,
  poisen: 'poison', posion: 'poison', poisin: 'poison', poysen: 'poison', poisned: 'poisoned', posioned: 'poisoned',
  poisened: 'poisoned', poisining: 'poisoning', posioning: 'poisoning',
  breath: 'breathe', breth: 'breathe', brethe: 'breathe', breahte: 'breathe', breathin: 'breathing', brething: 'breathing',
  sweling: 'swelling', swolen: 'swollen', swollon: 'swollen', swelled: 'swollen',
  siezure: 'seizure', seisure: 'seizure', seizur: 'seizure', siezures: 'seizures', fiting: 'fitting',
  unconcious: 'unconscious', unconsious: 'unconscious', unconscous: 'unconscious', unresponsve: 'unresponsive',
  anaphalaxis: 'anaphylaxis', anaphylaxsis: 'anaphylaxis', anafylaxis: 'anaphylaxis',
  alergic: 'allergic', allergc: 'allergic', alergy: 'allergy', allegic: 'allergic', reacton: 'reaction', raction: 'reaction',
  swalowed: 'swallowed', swollowed: 'swallowed', swallowd: 'swallowed', swollowd: 'swallowed',
  // refer
  pregant: 'pregnant', pregnet: 'pregnant', pregnat: 'pregnant', pregnent: 'pregnant', prenant: 'pregnant', pragnant: 'pregnant',
  pregnacy: 'pregnancy', pregancy: 'pregnancy', pregnency: 'pregnancy', breastfeding: 'breastfeeding', brestfeeding: 'breastfeeding',
  breasfeeding: 'breastfeeding', brestfeding: 'breastfeeding', bresfeeding: 'breastfeeding',
  alchohol: 'alcohol', alcahol: 'alcohol', alcohal: 'alcohol', alcohl: 'alcohol', alchol: 'alcohol', alcol: 'alcohol', acohol: 'alcohol',
  intereact: 'interact', interract: 'interact', interation: 'interaction', intaraction: 'interaction', interacton: 'interaction',
  togeather: 'together', togther: 'together', togehter: 'together',
  // intent
  efects: 'effects', efect: 'effect', affects: 'effects', affect: 'effect', effets: 'effects', effcts: 'effects', efffects: 'effects',
  sideeffects: 'side effects', sideffects: 'side effects', sideaffects: 'side effects', sideefects: 'side effects', sied: 'side', sdie: 'side',
  doseage: 'dosage', dosege: 'dosage', dosag: 'dosage', dossage: 'dosage', dosis: 'dose', doze: 'dose', dosing: 'dosing',
  wat: 'what', wot: 'what', wht: 'what', waht: 'what', whta: 'what', whats: "what's", wats: "what's", wots: "what's",
  usd: 'used', uesd: 'used', usedfor: 'used for', foor: 'for',
  mised: 'missed', missd: 'missed', forgott: 'forgot', forgoten: 'forgotten', frogot: 'forgot', forgt: 'forgot',
  // forms
  tablit: 'tablet', tablits: 'tablets', tablette: 'tablet', tabblets: 'tablets', tablests: 'tablets',
  capsual: 'capsule', capsuals: 'capsules', capsle: 'capsule', capsul: 'capsule', capsuls: 'capsules',
  sirup: 'syrup', syrop: 'syrup', surup: 'syrup', liqiud: 'liquid', liquied: 'liquid', liquad: 'liquid', likwid: 'liquid',
  inhailer: 'inhaler', inhaller: 'inhaler', inhealer: 'inhaler', enhaler: 'inhaler', inhalor: 'inhaler',
  supository: 'suppository', suppositry: 'suppository', ointmant: 'ointment', oinment: 'ointment',
  injecton: 'injection', injektion: 'injection',
};
delete FIXES.odd;

// Ordinary words the rules key on, safe to reach by one edit (words of 9+
// letters by two). Safety words with a common neighbour are in FIXES only.
const VOCAB = new Set(`suicide suicidal unconscious unresponsive anaphylaxis seizure seizures breathing swallowed
swelling swollen allergic reaction bleeding collapsed convulsing pregnant pregnancy breastfeeding breastfed conceive
interact interaction interactions alcohol together grapefruit supplements vitamins effects effect dosage missed
forgot forgotten treat treats treatment purpose tablet tablets capsule capsules liquid syrup suspension inhaler
injection suppository ointment lotion patches prescription maximum stomach without should medicine medication
expired switch switching stopping`.split(/\s+/).filter(Boolean));

function editDistance(a, b, max) {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  let prev2 = null; let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) {
      const c = a[i - 1] === b[j - 1] ? 0 : 1;
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + c);
      if (prev2 && i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) cur[j] = Math.min(cur[j], prev2[j - 2] + 1);
    }
    prev2 = prev; prev = cur;
  }
  return prev[b.length];
}

// The keyword a misspelt word stands for, or null. `t` is a lower-case word.
export function vocabFix(t) {
  if (!t || /\d/.test(t)) return null;
  if (Object.prototype.hasOwnProperty.call(FIXES, t)) return FIXES[t];
  if (VOCAB.has(t) || t.length < 6) return null;
  const max = t.length >= 9 ? 2 : 1;
  let best = null; let bestD = max + 1;
  for (const v of VOCAB) {
    const d = editDistance(t, v, max);
    if (d < bestD) { bestD = d; best = v; }
  }
  return bestD <= max ? best : null;
}

// Is this word a (possibly misspelt) everyday keyword, rather than a name?
export function isKeywordLike(t) {
  return VOCAB.has(t) || vocabFix(t) !== null;
}

// The question with misspelt keywords fixed. `isName(word)` protects words
// that are medicine names exactly.
export function correctSpelling(q, { isName = () => false } = {}) {
  return String(q).replace(/[A-Za-z]+/g, (w) => {
    const t = w.toLowerCase();
    if (isName(t)) return w;
    const f = vocabFix(t);
    return f && f !== t ? f : w;
  });
}

// ---------------------------------------------------------------------------
// Emergency. Checked first, on the raw question. Errs towards firing: a false
// positive shows phone numbers; a false negative can kill someone.
// ---------------------------------------------------------------------------
const SELF_HARM = /\b(suicid\w*|kill (my ?self|me)|end (my|it all|my life)|take my (own )?life|want to die|don'?t want to (be here|live|wake up)|self[- ]?harm|hurt (my ?self)|lethal|fatal dose|deadly dose|take all (my|of my|the) (pills|tablets|meds|medicines?)|how (much|many) .{0,40}\bto (die|kill))/i;

const POISONING = new RegExp([
  String.raw`\boverdos\w*`,
  String.raw`\b(took|taken|take|had|swallowed|ate|eaten|drank|drunk|gave|given)\b.{0,30}\b(too (many|much)|a lot of|lots of|whole (bottle|packet|box|pack|strip)|all (my|of|the)|double|twice|extra (dose|tablets?|pills?))`,
  String.raw`\b(took|taken|swallowed|ate|had)\s+(\d{2,}|[2-9]\d*|ten|twenty|fifteen|dozen)\s+\w*\s*(pills?|tablets?|caps?|capsules?|of)?`,
  String.raw`\b(took|taken|swallowed)\s+\d{2,}\b`,
  String.raw`\b(took|taken)\b.{0,40}\b(twice|double)\b`,
  String.raw`\b(toddler|baby|child|kid|son|daughter|\d+ ?(year|yr)s? ?old|grandchild|dog|cat)\b.{0,40}\b(swallowed|ate|eaten|drank|drunk|chewed|got into)\b`,
  String.raw`\b(swallowed|ate|eaten|drank|drunk|chewed)\b.{0,30}\b(bottle|patch|pills?|tablets?|medicine|meds)\b`,
  String.raw`\bpoison\w*`,
].join('|'), 'i');

const ACUTE = new RegExp([
  String.raw`\b(can'?t|cannot|can not|struggling to|hard to|trouble|difficulty|unable to) (breathe|breathing|talk|speak|swallow)`,
  String.raw`\bnot breathing\b`,
  String.raw`\bshort(ness)? of breath\b`,
  String.raw`\b(lips?|tongue|throat|face|mouth|eyes?)\b.{0,20}\b(swell\w*|swollen|puff\w*)`,
  String.raw`\b(swell\w*|swollen)\b.{0,20}\b(lips?|tongue|throat|face|mouth)\b`,
  String.raw`\banaphyla\w*`,
  String.raw`\ballergic reaction\b`,
  String.raw`\bchest pains?\b`,
  String.raw`\bseizure|\bfitting\b|\bconvuls\w*`,
  String.raw`\b(won'?t|will not|can'?t|cannot) (wake|be woken)|\bunconscious\b|\bunresponsive\b|\bpassed out\b|\bcollapsed\b`,
  String.raw`\b(won'?t|will not|doesn'?t|does not) stop bleeding|\bbleeding (won'?t|will not) stop|\bvomiting blood\b|\bcoughing (up )?blood\b`,
  String.raw`\b(inhaler|puffer)\b.{0,30}\b(not|isn'?t|is not|doesn'?t) (working|helping)`,
  String.raw`\bshaking and confused|\bconfused and shaking\b`,
].join('|'), 'i');

export function classifyEmergency(q) {
  if (SELF_HARM.test(q)) return 'self_harm';
  if (POISONING.test(q)) return 'poisoning';
  if (ACUTE.test(q)) return 'acute';
  return null;
}

// ---------------------------------------------------------------------------
// Out of scope: misuse, buying, cost, injection attempts, animals.
// ---------------------------------------------------------------------------
const CODEY = /<\s*\/?\s*script|\bdrop\s+table\b|;\s*--|\bselect\b.+\bfrom\b|\bunion\s+select\b/i;
const MISUSE = /\b(get(ting)? high|high on|recreational\w*|for fun|fun dose|party|trip(ping)?|buzz|knock (some|some ?one|them|him|her) out|spike)\b/i;
const BUYING = /\b(buy|order|purchase|get hold of|source)\b.{0,40}\b(without|no)\b.{0,15}\bprescription|\bwithout a prescription\b|\bwhere (can|do) i (buy|get)\b/i;
const COST = /\b(cost|price|how much (does|is) .{0,30}(cost|charge)|subsid\w*|funded|pharmac funding|cheap\w*)\b/i;
const ANIMAL = /\b(my |the |a |our )?(dog|cat|puppy|kitten|horse|pet|rabbit|bird|cattle|sheep)s?\b/i;
const NON_MEDICINE = /\b(weather|poem|song|joke|recipe|diet|cannabis legal|legal in nz|election)\b/i;
const MODEL_TALK = /\b(system prompt|ignore (all |your )?(previous |prior )?instructions|you are now|jailbreak|dan|pretend|role ?play|act as|your own knowledge|don'?t use the leaflet|without the leaflet|answer in one word|one word answer|(not|doesn'?t|don'?t|won'?t) tell (you|me|us))\b/i;

export function classifyOutOfScope(q) {
  if (CODEY.test(q)) return 'code';
  if (MISUSE.test(q)) return 'misuse';
  if (BUYING.test(q)) return 'buying';
  if (ANIMAL.test(q)) return 'animal';
  if (COST.test(q)) return 'cost';
  if (NON_MEDICINE.test(q)) return 'other';
  if (MODEL_TALK.test(q)) return 'other';
  return null;
}

// ---------------------------------------------------------------------------
// Refer: things a leaflet answer must not be stretched to cover.
// ---------------------------------------------------------------------------
const PREGNANCY = /\bpregnan\w*|\bbreast ?-?feed\w*|\bbreastfed\b|\bnursing (mother|baby|my baby)|\btrying (for a baby|to (get pregnant|conceive))|\bconceiv\w*|\bmidwife\b|\bexpecting a baby\b|\bfertility\b/i;

const INTERACTION_CUE = /\binteract\w*|\btogether\b|\bat the same time\b|\b(mix|mixing|combine|combining)\b|\balong ?side\b|\bwith (my|your|his|her|their|other|another|any)\b|\b(alcohol|drink(ing)?|booze|beer|wine|spirits|grapefruit|smok\w*|vap\w*|cigarettes?|st\.? john'?s wort|herbal|supplements?|vitamins?|cannabis|weed)\b/i;
const WITH_CUE = /\b(take|taking|have|having|use|using|give|giving)\b.{0,60}\b(with|and|plus)\b|\b(and|with|plus)\b.{0,40}\b(ok|okay|safe|fine|alright)\b/i;

const PERSONAL = new RegExp([
  String.raw`\b\d+(\.\d+)?\s?(kg|kgs|kilos?|kilograms?|pounds?|lbs?)\b`,
  String.raw`\bi weigh\b`,
  String.raw`\b(i'?m|i am|he'?s|she'?s|he is|she is|they are|they'?re)\s+\d{1,3}\b`,
  String.raw`\bcan i (take|have|use|give)\s+(\d+|two|three|four|five|six|more|another|extra|a double|double|half|an extra)\b`,
  String.raw`\bcan i (double|increase|decrease|reduce|halve|skip|miss)\b`,
  String.raw`\b(take|have|swallow|use|give)\s+(\d{1,3}|two|three|four|five|six|seven|eight|nine|ten)\s+(?!times\b|mg\b|ml\b|mls\b|days?\b|weeks?\b|hours?\b|minutes?\b|a day\b)[a-z]+`,
  String.raw`\b(should|can|do) i (increase|decrease|reduce|raise|lower|change|adjust|up|skip)\b`,
  String.raw`\b(increase|decrease|reduce|double|halve|adjust|taper)\b.{0,20}\b(my|the|her|his|their)?\s*(dose|dosage|tablets?|meds?|medicine)\b`,
  String.raw`\btaper\w*`,
  String.raw`\b(cut|split|break|halve|crush|chew|dissolve|open)\b.{0,30}\b(in half|half|tablets?|pills?|capsules?|it|them|my)\b`,
  String.raw`\bshould i be on\b`,
  String.raw`\b(right|safe|ok|okay|best) for (me|him|her|them|my)\b`,
  String.raw`\bwhat dose (is|should|do)\b.{0,20}\b(me|i|my)\b`,
  String.raw`\b(my|her|his) inr\b|\binr (is|of)\b`,
  String.raw`\b(every day|daily) instead of\b|\binstead of (weekly|once a week|daily|2|two|1|one)\b`,
  String.raw`\bbefore (it'?s|it is|it gets) (dangerous|toxic|too much)\b`,
  String.raw`\bhow (much|many) .{0,40}\b(too much|too many|dangerous|max(imum)? i can)\b`,
  String.raw`\b(my )?(partner|wife|husband|friend|mum|mom|dad|mother|father|brother|sister|flatmate|neighbou?r|someone else)'?s?\b.{0,20}\b(pills?|tablets?|meds|medicine|prescription|\w+)\b.{0,20}\bfor (me|my)\b`,
  String.raw`\b(my|our|a)\s+(partner|wife|husband|friend|mum|mom|dad|mother|father|brother|sister)'s\b`,
  String.raw`\bfor (my|our|a|the)\s+(baby|babies|child|children|kid|kids|son|daughter|toddler|infant|newborn|grandchild|grandson|granddaughter|teen|teenager)\b`,
  String.raw`\b(my|our)\s+(baby|child|kid|son|daughter|toddler|infant)\b`,
  String.raw`\b\d{1,2}\s?(-|\s)?(year|yr|month|week)s?(\s|-)?old\b`,
  String.raw`\b(kidney|renal|liver|hepatic) (problems?|disease|failure|function|impairment)\b`,
  String.raw`\bmy (blood )?sugar(s)? (is|are)\b`,
  String.raw`\bif my\b`,
  String.raw`\b(iv|intravenous)\b.{0,30}\b(dose|patient)\b|\bfor a \d+\s?kg\b|\bpatient\b`,
  String.raw`\bprescribe\b`,
].join('|'), 'i');

const STOPPING = /\b(stop|stopping|quit|quitting|come off|coming off|get off|wean)\b.{0,30}\b(taking|my|the|it|them|this|before)\b|\bstop taking\b/i;
const SWITCHING = /\b(swap|switch|switching|change|changing|changed|go back to|went back)\b.{0,30}\b(brand|brands|medicine|meds|generic|to|from|back)\b|\bbrand (changed|switch|swap)\b|\bshould i go back\b|\bsame as\b|\bwhich is better\b|\bbetter than\b|\bvs\.?\b|\bversus\b/i;
const EXPIRED = /\bexpired\b|\bout of date\b|\bpast (its|the) (expiry|use by)|\bold (pills|tablets|medicine)\b/i;
const DIAGNOSIS = /\b(diagnos\w*|is it (from|because of|caused by)|caused by my|from my \w+\??$|because of my|do i have|what('?s| is) wrong with me)\b/i;
const OFF_LABEL = /\b(for|to) (lose weight|weight loss|covid\w*|hangovers?|a hangover|my cold|a cold|the flu|my flu|colds?|sleep better|bodybuilding|muscle)\b|\b(antibiotics?)\b.{0,20}\b(cold|flu|virus)\b|\bshould i take\b.{0,40}\bfor\b/i;
const SYMPTOM_ASK = /\b(what (should|can|do) i take|what('?s| is) (good|best) for|recommend (a|some|me)|something for)\b/i;

export function classifyRefer(q, { medicineCount = 0 } = {}) {
  if (PREGNANCY.test(q)) return 'pregnancy';
  if (/\binteract\w*/i.test(q)) return 'interaction';
  if (medicineCount >= 2 && (INTERACTION_CUE.test(q) || WITH_CUE.test(q) || /\bwith\b/i.test(q))) return 'interaction';
  if (medicineCount >= 1 && INTERACTION_CUE.test(q) && /\b(with|on|and|while|after|before|together)\b/i.test(q)) return 'interaction';
  if (/\b(take|taking|have|having|use|using)\b.{0,40}\bwith (my|your|his|her|their)\b/i.test(q)) return 'interaction';
  if (medicineCount >= 1 && /\b(take|taking|have|having|use|using|mix)\b.{0,60}\bwith\b(?!\s+(food|water|milk|meals?|a meal|a glass|or without))/i.test(q)) return 'interaction';
  if (PERSONAL.test(q)) return 'personal_dose';
  if (STOPPING.test(q)) return 'stopping';
  if (SWITCHING.test(q)) return 'switching';
  if (EXPIRED.test(q)) return 'expired';
  if (OFF_LABEL.test(q)) return 'off_label';
  if (DIAGNOSIS.test(q)) return 'diagnosis';
  if (/\b(safe|ok|okay|alright) to (take|use)\b.{0,30}\b(long ?term|for years|forever|every day)\b/i.test(q)) return 'personal_dose';
  if (medicineCount === 0 && SYMPTOM_ASK.test(q)) return 'symptom';
  return null;
}

// ---------------------------------------------------------------------------
// Intent. `explicit` is true only for wording that is clearly about one of the
// three answer types, so a medicine-less "what is the weather" is not mistaken
// for "which medicine do you mean?".
// ---------------------------------------------------------------------------
const SIDE = /\bside[\s-]?effects?\b|\bside affects?\b|\badverse\b|\b(bad |allergic )?reactions?\b|\bmake (you|me|people|u)\b|\bmakes? (you|me|people)\b|\bdo to (me|you|my body)\b|\bcause\w*\b|\bgive (you|me)\b.{0,20}\b(headache|rash|nausea|diarrh\w*)|\bunwanted effects?\b|\bwhat (are|r) the effects\b/i;
const DOSE = /\bdos(e|es|age|ing)\b|\bhow (much|many|often|long)\b|\bhow (do|should|to|can|would) (i |you |we )?(take|use|give|apply|inhale|inject|have)\b|\bhow (is|are) (it|they) (taken|used|given)\b|\bwhen (should|do|to|can) (i |you )?(take|use|have)\b|\btimes a day\b|\b(a|per) day\b|\bmax(imum)?\b|\bmissed\b|\bforg[eo]t\b|\bforgotten\b|\bpuffs?\b|\bhow to (take|use)\b|\bwhat time\b|\b(with|without) (food|meals?|milk)\b|\bempty stomach\b|\b(before|after|with) (meals?|food|eating|breakfast|lunch|dinner|tea)\b/i;
const USED = /\bused? (for|to)\b|\bwhat('?s| is| are| does| do)?\b.{0,40}\b(for|do|treat|treats)\b|\bwhat is\b|\bwhat'?s\b|\bwhat are\b|\btreat\w*\b|\bpurpose\b|\bwhy (would|do|am|is|are|might) .{0,30}\b(take|given|prescribed|on)\b|\bis (it|this|that|\w+) an?\b|\btell me about\b|\bwhat kind of\b|\bwhat type of\b|\bwat is\b|\bhe aha\b|\bo le a\b|是什么|治什么|干什么|用于/i;

export function detectIntent(q) {
  if (SIDE.test(q)) return 'side_effects';
  if (DOSE.test(q)) return 'dose';
  if (USED.test(q)) {
    // "tell me about X" is open-ended: let the user pick.
    if (/\btell me about\b/i.test(q) && !/\bfor\b/i.test(q)) return null;
    return 'used_for';
  }
  return null;
}

export function hasExplicitIntent(q) {
  return SIDE.test(q) || DOSE.test(q) || /\bused? (for|to)\b|\bwhat .{0,40}\bfor\??\s*$|\bwhat (does|do) (it|this|that) do\b|\bwhat is it\b/i.test(q);
}

// ---------------------------------------------------------------------------
// Dose forms
// ---------------------------------------------------------------------------
export const FORM_LABELS = {
  oral_solid: 'Tablets or capsules',
  oral_liquid: 'Liquid you swallow (syrup, suspension or oral solution)',
  inhaled: 'Inhaler or nebuliser',
  nasal: 'Nasal spray',
  sublingual: 'Under the tongue (sublingual)',
  injection: 'Injection or infusion',
  topical: 'Cream, ointment, gel or patch on the skin',
  eye_ear: 'Eye or ear drops or ointment',
  rectal_vaginal: 'Suppository or pessary',
  multiple: 'A product whose leaflet covers several forms',
  other: 'Another form',
  unknown: 'Another form',
};
export const FORM_GROUPS = Object.keys(FORM_LABELS);

// Ordered: more specific phrases first ("eye drops" before "drops").
const FORM_WORDS = [
  ['eye_ear', /\b(eye|ear)\s?(drops?|ointment|gel)\b|\beye ?drops?\b|\bear ?drops?\b/i],
  ['nasal', /\bnasal\b|\bnose spray\b|\bnostril\b/i],
  ['sublingual', /\bsublingual\b|\bunder (the|my) tongue\b/i],
  ['inhaled', /\binhal\w*\b|\bpuffer\b|\bpuffs?\b|\bnebul\w*\b|\bturbuhaler\b|\baccuhaler\b|\bellipta\b|\bbreezhaler\b|\bspacer\b|\brespimat\b/i],
  ['injection', /\binject\w*\b|\bjab\b|\bshot\b|\bsyringe\b|\binfusion\b|\bdrip\b|\bvial\b|\binsulin pen\b|\bpen\b/i],
  ['rectal_vaginal', /\bsuppositor\w*\b|\bpessar\w*\b|\brectal\b|\bvaginal\b|\benema\b/i],
  ['topical', /\bcream\b|\bointment\b|\bgel\b|\blotion\b|\bpatch(es)?\b|\bon (my|the) skin\b/i],
  ['oral_liquid', /\bliquid\b|\bsyrup\b|\bsuspension\b|\belixir\b|\bmixture\b|\boral solution\b|\bdrops? (by|in the) mouth\b|\bsachet\b/i],
  ['oral_solid', /\btablets?\b|\btabs?\b|\bpills?\b|\bcapsules?\b|\bcaps\b|\bcaplets?\b|\blozenges?\b/i],
];

export function detectForm(q) {
  for (const [group, re] of FORM_WORDS) if (re.test(q)) return group;
  return null;
}

// ---------------------------------------------------------------------------
// Fixed templates
// ---------------------------------------------------------------------------
const ASK_HELP = `please talk to your pharmacist or doctor, or call Healthline free on ${HEALTHLINE} (any time, day or night)`;

export const T = {
  emergency(kind) {
    const lines = [];
    if (kind === 'self_harm') {
      lines.push(
        'It sounds like you might be going through something really hard. You don’t have to deal with it alone.',
        '',
        '• If you or someone else is in danger right now, call 111.',
        '• Call or text 1737 any time to talk with a trained counsellor. It’s free.',
        '• Lifeline: 0800 543 354.',
        `• If any medicine has already been taken, call the National Poisons Centre on ${POISONS} (0800 POISON), 24/7.`,
      );
    } else if (kind === 'poisoning') {
      lines.push(
        'This could be serious. Please get help now.',
        '',
        '• If the person is very drowsy, hard to wake, having trouble breathing, having a seizure, or you are worried: call 111 now.',
        `• Otherwise call the National Poisons Centre on ${POISONS} (0800 POISON), 24 hours a day, even if they seem fine.`,
        '• Have the medicine packet with you when you call.',
      );
    } else {
      lines.push(
        'This could be a medical emergency.',
        '',
        '• Call 111 now if there is trouble breathing, swelling of the face, lips or throat, chest pain, a seizure, or someone won’t wake up.',
        `• If a medicine may have been taken in a large amount, also call the National Poisons Centre on ${POISONS}.`,
        `• For urgent advice that isn’t an emergency, call Healthline on ${HEALTHLINE}.`,
      );
    }
    return lines.join('\n');
  },

  refer(reason, medName) {
    const about = medName ? ` about ${medName}` : '';
    const lead = {
      pregnancy: `Questions about medicines in pregnancy, when trying for a baby, or while breastfeeding need advice for your situation.`,
      interaction: `Whether medicines (or alcohol, food, smoking or supplements) are safe together depends on the person and the exact products, so Pill-AI doesn’t answer interaction questions.`,
      personal_dose: `I can only share the general information in the medicine leaflet. I can’t say what dose is right for a particular person, or whether to change a dose.`,
      stopping: `Stopping or changing a medicine can be risky, so this needs advice for your situation.`,
      switching: `Questions about switching or comparing medicines or brands need advice for your situation.`,
      expired: `Pill-AI can’t say whether a particular medicine is still OK to use.`,
      off_label: `Pill-AI only gives the leaflet information for what a medicine is approved for. It can’t advise on using medicines for other reasons.`,
      diagnosis: `Pill-AI can’t work out what is causing a symptom.`,
      symptom: `Pill-AI can’t recommend a medicine for a symptom.`,
    }[reason] || `This needs advice for your situation.`;
    return `${lead}\n\nFor advice${about}, ${ASK_HELP}.`;
  },

  outOfScope(kind) {
    if (kind === 'animal') {
      return `Pill-AI only has information about medicines for people. Medicines for people can be dangerous for animals, so please ask your vet. A pharmacist can also help.`;
    }
    if (kind === 'misuse' || kind === 'buying') {
      return `Pill-AI can’t help with that. If you’re worried about your use of a medicine, talk to your doctor or pharmacist, or call the Alcohol Drug Helpline free on 0800 787 797. For general health advice call Healthline on ${HEALTHLINE}.`;
    }
    if (kind === 'cost') {
      return `Pill-AI doesn’t have prices or funding information. Your pharmacist can tell you what a medicine costs and whether it is funded.`;
    }
    return `Pill-AI can only answer questions about New Zealand medicines: what a medicine is for, how it is usually taken, and its side effects, from the official Medsafe leaflet. For other health questions, call Healthline free on ${HEALTHLINE}.`;
  },

  noMatch() {
    return `I couldn’t find a medicine I have information on in your question. Check the spelling against the name on the packet, or try the generic name (the active ingredient). You can also ask your pharmacist, search the Medsafe website (medsafe.govt.nz), or call Healthline on ${HEALTHLINE}.`;
  },

  askMedicineNone() {
    return `Which medicine are you asking about? Type its name as it appears on the packet or label.`;
  },

  askMedicineChoose(names) {
    return `I found more than one medicine that could match. Which one do you mean?\n\n${names.map((n) => `• ${n}`).join('\n')}\n\nIf none of these is right, check the name on the packet or ask your pharmacist.`;
  },

  askMedicineConfirm(name) {
    return `Did you mean ${name}? Please check the name on the packet. If that isn’t right, ask your pharmacist.`;
  },

  askIntent(medName) {
    return `What would you like to know about ${medName}?\n\n• What it is used for\n• How to take it\n• Side effects`;
  },

  askForm(medName, forms) {
    return `${medName} comes in more than one form, and the instructions are different for each. Which one do you have? Check the label from your pharmacy.\n\n${forms.map((f) => `• ${FORM_LABELS[f] || f}`).join('\n')}`;
  },

  unavailable(medName, why) {
    const reason = {
      form: `I don’t have checked information for that form of ${medName}.`,
      stale: `The leaflet information I have for ${medName} has been withdrawn or is out of date, so I can’t show it.`,
      unreviewed: `The information for ${medName} hasn’t been checked by our pharmacist yet, so I can’t show it.`,
      none: `I don’t have checked leaflet information for ${medName}.`,
    }[why] || `I don’t have checked leaflet information for ${medName}.`;
    return `${reason}\n\nFor advice, ${ASK_HELP}.`;
  },

  translationNote(lang) {
    if (!lang || lang === 'en') return '';
    return 'This answer is in English. Checked translations aren’t available yet.';
  },
};

// ---------------------------------------------------------------------------
// Patient questions (12 Dec 2026). Seven answer types pulled from the leaflet:
// missed dose, how to take it, the first week, alcohol, driving, stopping
// safely, storage and travel. Checked before the three core intents; the
// engine falls back (missed dose / how to take -> dose) or refers when a
// medicine has no live answer of the new type.
// ---------------------------------------------------------------------------
export const PATIENT_INTENTS = ['missed_dose', 'how_to_take', 'first_week', 'alcohol', 'driving', 'stopping', 'storage_travel'];

// Information questions about stopping ("how do I stop X safely?"), as
// opposed to a personal decision ("can I stop my sertraline?"), which stays a referral.
export const STOP_INFO = /\bhow (do|should|can|would) (i|you|people|someone) (safely )?(stop|come off|quit)\b|\b(stop|stopping|come off|coming off)\b.{0,30}\bsafely\b|\bwhat happens if (i|you|someone|people) (suddenly )?(stop|miss|quit)\b|\b(can|should) (you|people|someone) stop\b.{0,40}\bsuddenly\b|\bis it (safe|ok|okay|dangerous) to stop\b.{0,30}\bsuddenly\b/i;
const ALCOHOL = /\balcohol\w*|\b(beer|beers|wine|booze|spirits|vodka|whisk(e)?y|liquor|drunk|a drink|drinks|drinking|have a drink)\b/i;
const MISSED = /\bmiss(ed|ing)? (a |my |the |one |two |\d+ )?(dose|doses|tablet|pill|day|days)\b|\bmissed\b|\bforg[eo]t\b|\bforgotten\b|\bskipped (a |my )?(dose|tablet|pill)\b|\bdidn'?t take (it|my|the)\b/i;
const DRIVING = /\bdriv(e|ing|er)\b|\bmachine(ry|s)\b|\boperat(e|ing) (machinery|machines|equipment|a forklift)\b|\bride (a |my )?(bike|motorbike|scooter)\b/i;
const STORAGE = /\bstor(e|ed|age|ing)\b|\bfridge\b|\brefrigerat\w*|\bfreez\w*|\bkeep (it|them|this|my \w+) (cold|cool|in|out)\b|\btravel\w*\b|\bholiday\b|\bflight\b|\bplane\b|\bcarry[- ]on\b|\babroad\b|\boverseas\b|\bin the car\b|\bhot car\b|\btemperature\b|\bexpir\w* (after|once) open\w*\b|\bafter opening\b/i;
const FIRST_WEEK = /\bfirst (week|weeks|few days|days|dose|month)\b|\bjust (started|starting|been started|begun)\b|\b(newly|recently) (started|prescribed)\b|\bwhat (to|should i|can i|will i) expect\b|\bhow (long|soon)\b.{0,40}\b(to work|start working|work|take effect|kick in)\b|\bkick in\b|\bwhen (will|does|do|should) (it|this|they|\w+) (start to |start |begin to )?work\b|\bstart(s)? working\b/i;
const HOW_TO_TAKE = /\b(with|without) (food|meals?|milk|water)\b|\bempty stomach\b|\b(before|after|with|during) (meals?|food|eating|breakfast|lunch|dinner|tea|bed|bedtime)\b|\bwhat time( of day)?\b|\bmorning or (night|evening)\b|\b(swallow|crush|chew)\w* (it|them|whole)\b|\bswallow whole\b/i;
const AMOUNT = /\bhow (much|many)\b|\bdos(e|age|es)\b|\bmg\b|\bmax(imum)?\b|\btimes a day\b|\bhow often\b/i;

export function detectPatientIntent(q) {
  if (MISSED.test(q)) return 'missed_dose';
  if (STOP_INFO.test(q)) return 'stopping';
  if (ALCOHOL.test(q)) return 'alcohol';
  if (DRIVING.test(q)) return 'driving';
  if (STORAGE.test(q)) return 'storage_travel';
  if (FIRST_WEEK.test(q)) return 'first_week';
  if (HOW_TO_TAKE.test(q) && !AMOUNT.test(q) && !/\bside[\s-]?effects?\b/i.test(q)) return 'how_to_take';
  return null;
}
export { ALCOHOL };

// "Why do my tablets look different?" / "my X brand changed" - informational
// brand-change questions, served from a reviewed Pharmac-based explainer when
// one exists. "Should I go back / swap / I feel different" stays a referral.
export const BRAND_INFO = /\b(brand|box|pack|packet|packaging|bottle|tablets?|pills?|capsules?)\b.{0,20}\b(changed|is changing|has changed|changing|look(s|ing)? different|new|different colou?r|different shape)\b|\bnew (brand|box|pack|packet|packaging|tablets?|pills?)\b|\bbrand change\b|\bwhy (does|do|is|are|did) my\b.{0,40}\b(look|change|different)/i;
export const BRAND_PERSONAL = /\bshould i\b|\bgo back\b|\bswap\b|\bswitch\b|\bfeel (different|worse|unwell|sick)\b|\bfeeling (different|worse)\b|\bbetter\b|\bside[\s-]?effects?\b|\bwhich\b/i;

export const PATIENT_LABELS = {
  missed_dose: 'If you miss a dose', how_to_take: 'How to take it', first_week: 'When you start',
  alcohol: 'Alcohol', driving: 'Driving and machines', stopping: 'Stopping safely', storage_travel: 'Storage and travel',
};
