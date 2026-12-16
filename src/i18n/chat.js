// Chat chrome in the user's language: buttons, labels, notices and the
// safety lines around an answer. The ANSWER TEXT itself is never translated
// here. Answers are pharmacist-reviewed English from Medsafe leaflets and stay
// in English until a translated answer has been checked by a native speaker
// AND a pharmacist (see docs/chat-language.md).
//
// REVIEW STATUS: the mi, sm and zh strings below are first drafts and have not
// been checked by a native speaker yet. Safety lines (disclaimer, emergency,
// error) are always shown in English as well, so a weak translation can never
// hide them.

export const CHAT_LANGS = ['English', 'Te Reo Māori', 'Samoan', 'Mandarin'];

// Which strings have been checked by a native speaker. Flip to true per
// language once checked. Shown nowhere in the app; used by the PR checklist.
export const CHAT_STRINGS_REVIEWED = { English: true, 'Te Reo Māori': false, Samoan: false, Mandarin: false };

// The <html lang> / BCP 47 tag for each UI language.
export const LANG_TAG = { English: 'en-NZ', 'Te Reo Māori': 'mi', Samoan: 'sm', Mandarin: 'zh-Hans' };

const en = {
  emergencyLine: 'If this is an emergency, call 111 now.',
  englishOnlyNote: '',
  askInEnglishHint: '',
  chooseOne: 'Choose one',
  draftBanner: 'Unreviewed draft (test build only). Not checked by a pharmacist.',
  source: 'Source',
  leaflet: 'Medsafe consumer leaflet',
  dataSheet: 'Medsafe data sheet',
  brandNotice: 'Pharmac brand-change notice',
  dated: 'dated',
  retrieved: 'retrieved',
  checkedOn: (date) => `Checked by a New Zealand pharmacist on ${date}.`,
  checkedBadge: 'Checked by an NZ pharmacist',
  readAloud: 'Read aloud',
  stopReading: 'Stop reading',
  suggestLabel: 'Try asking about',
  dataSheetNote: 'There is no consumer leaflet for this medicine. This answer was written in plain words from the Medsafe data sheet, which is written for doctors and pharmacists.',
  healthifyLabel: 'Extra tips from Healthify (not part of the Medsafe leaflet)',
  uncheckedLink: ' (unchecked link, test build)',
  disclaimer: 'General information from the medicine leaflet, not advice for you personally. Ask your pharmacist or doctor, or call Healthline on 0800 611 116. In an emergency call 111.',
  error: 'Sorry, Pill-AI can’t answer right now. Please try again, or ask your pharmacist, or call Healthline on 0800 611 116. In an emergency call 111.',
  intents: {
    used_for: 'What it is used for',
    dose: 'How to take it',
    side_effects: 'Side effects',
    missed_dose: 'If I miss a dose',
    how_to_take: 'How to take it',
    first_week: 'The first week',
    alcohol: 'Alcohol',
    driving: 'Driving',
    stopping: 'Stopping safely',
    storage_travel: 'Storage and travel',
  },
  forms: {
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
  },
};

const mi = {
  emergencyLine: 'Mēnā he ohotata tēnei, waea atu ki 111 ināianei.',
  englishOnlyNote: 'Kei te reo Pākehā tēnei whakautu. Kāore anō kia oti te whakamāori me te tirotiro e tētahi kai whakarite rongoā.',
  askInEnglishHint: 'Ka pai ake ngā whakautu mēnā ka tuhia te ingoa o te rongoā ki te reo Pākehā (hei tauira: paracetamol).',
  chooseOne: 'Kōwhiria tētahi',
  draftBanner: 'He tauira kāore anō kia tirotirohia e tētahi kai whakarite rongoā.',
  source: 'Mātāpuna',
  leaflet: 'Pukapuka rongoā a Medsafe',
  dataSheet: 'Pepa raraunga a Medsafe',
  brandNotice: 'Pānui huringa waitohu a Pharmac',
  dated: 'te rā',
  retrieved: 'i tīkina',
  checkedOn: (date) => `I tirotirohia e tētahi kai whakarite rongoā o Aotearoa i te ${date}.`,
  checkedBadge: 'Kua tirohia e tētahi kai whakarite rongoā o Aotearoa',
  readAloud: 'Pānuitia',
  stopReading: 'Kāti te pānui',
  suggestLabel: 'Me pātai mō',
  dataSheetNote: 'Kāore he pukapuka mā te tūroro mō tēnei rongoā. I tuhia tēnei whakautu mai i te pepa raraunga a Medsafe, he mea tuhi mā ngā tākuta me ngā kai whakarite rongoā.',
  healthifyLabel: 'Ētahi atu tohutohu nā Healthify (ehara i te wāhanga o te pukapuka a Medsafe)',
  uncheckedLink: ' (hono kāore anō kia tirotirohia)',
  disclaimer: 'He mōhiohio whānui tēnei, ehara i te tohutohu mōu ake. Pātai atu ki tō kai whakarite rongoā, ki tō tākuta rānei, waea atu rānei ki a Healthline 0800 611 116. Mēnā he ohotata, waea atu ki 111.',
  error: 'Aroha mai, kāore e taea e Pill-AI te whakautu ināianei. Ngana anō, pātai rānei ki tō kai whakarite rongoā, waea atu rānei ki a Healthline 0800 611 116. Mēnā he ohotata, waea atu ki 111.',
  intents: {
    used_for: 'He aha tōna take',
    dose: 'Me pēhea te tango',
    side_effects: 'Ngā pānga taha',
    missed_dose: 'Mēnā ka hapa tētahi horopeta',
    how_to_take: 'Me pēhea te tango',
    first_week: 'Te wiki tuatahi',
    alcohol: 'Te waipiro',
    driving: 'Te taraiwa',
    stopping: 'Te whakamutu haumaru',
    storage_travel: 'Te penapena me te haere',
  },
  forms: {
    oral_solid: 'Pire, kapuhera rānei',
    oral_liquid: 'Wai (hirapa)',
    inhaled: 'Pūhā',
    nasal: 'Rehu ihu',
    sublingual: 'Ki raro i te arero',
    injection: 'Werohanga',
    topical: 'Kirīmi, kēra, papaki rānei',
    eye_ear: 'Topata kanohi, taringa rānei',
    rectal_vaginal: 'Rongoā kuhu',
    multiple: 'He maha ngā momo (kotahi te pukapuka)',
    other: 'He momo kē',
    unknown: 'He momo kē',
  },
};

const sm = {
  emergencyLine: 'Afai o se faalavelave faafuaseʻi lenei, telefoni loa i le 111.',
  englishOnlyNote: 'O lenei tali o loʻo i le gagana Peretania. E leʻi mafai ona maua ni faaliliuga ua siakiina e se fomaʻi talavai.',
  askInEnglishHint: 'E sili ona lelei tali pe a e tusia le igoa o le vailaʻau i le gagana Peretania (faataitaiga: paracetamol).',
  chooseOne: 'Filifili se tasi',
  draftBanner: 'O se ata faataitai e leʻi siakiina e se fomaʻi talavai.',
  source: 'Puna',
  leaflet: 'Pepa faamatalaga a Medsafe',
  dataSheet: 'Pepa faamaumauga a Medsafe',
  brandNotice: 'Faasilasilaga a Pharmac e uiga i le suiga o le ituaiga',
  dated: 'aso',
  retrieved: 'na aumai',
  checkedOn: (date) => `Na siakiina e se fomaʻi talavai i Niu Sila i le ${date}.`,
  checkedBadge: 'Ua siakiina e se fomaʻi talavai i Niu Sila',
  readAloud: 'Faitau leotele',
  stopReading: 'Taofi le faitau',
  suggestLabel: 'Fesili e uiga i',
  dataSheetNote: 'E leai se pepa faamatalaga mo tagata mamaʻi mo lenei vailaʻau. Na tusia lenei tali mai le pepa faamaumauga a Medsafe, lea na tusia mo fomaʻi ma fomaʻi talavai.',
  healthifyLabel: 'Isi fautuaga mai Healthify (e lē o se vaega o le pepa a Medsafe)',
  uncheckedLink: ' (soʻotaga e leʻi siakiina)',
  disclaimer: 'O faamatalaga lautele, ae lē o se fautuaga mo oe lava. Fesili i lau fomaʻi talavai poʻo lau fomaʻi, pe telefoni i le Healthline 0800 611 116. Pe a iai se faalavelave faafuaseʻi telefoni i le 111.',
  error: 'Faamalie atu, e lē mafai e Pill-AI ona tali i le taimi nei. Toe taumafai, pe fesili i lau fomaʻi talavai, pe telefoni i le Healthline 0800 611 116. Pe a iai se faalavelave faafuaseʻi telefoni i le 111.',
  intents: {
    used_for: 'O le ā lona aogā',
    dose: 'Faapefea ona inu',
    side_effects: 'Aafiaga itiiti',
    missed_dose: 'Pe a galo se inu',
    how_to_take: 'Faapefea ona inu',
    first_week: 'Le vaiaso muamua',
    alcohol: 'Ava malosi',
    driving: 'Aveina o taavale',
    stopping: 'Taofi ma le saogalemu',
    storage_travel: 'Teuina ma malaga',
  },
  forms: {
    oral_solid: 'Fualaau poʻo kapisulu',
    oral_liquid: 'Vai (sipi)',
    inhaled: 'Inhaler',
    nasal: 'Sapalai isu',
    sublingual: 'I lalo o le laulaufaiva',
    injection: 'Tui',
    topical: 'Kulimi, kele poʻo pati',
    eye_ear: 'Mataua mo mata poʻo taliga',
    rectal_vaginal: 'Vailaʻau e faaofi',
    multiple: 'Tele ituaiga (tasi le pepa)',
    other: 'Isi ituaiga',
    unknown: 'Isi ituaiga',
  },
};

const zh = {
  emergencyLine: '如果是紧急情况，请立即拨打 111。',
  englishOnlyNote: '此回答为英文。经药剂师审核的翻译尚未提供。',
  askInEnglishHint: '用英文输入药品名称效果更好（例如：paracetamol）。',
  chooseOne: '请选择一项',
  draftBanner: '未审核草稿（仅限测试版），尚未经药剂师检查。',
  source: '来源',
  leaflet: 'Medsafe 患者用药说明书',
  dataSheet: 'Medsafe 药品数据表',
  brandNotice: 'Pharmac 品牌变更通知',
  dated: '日期',
  retrieved: '获取于',
  checkedOn: (date) => `已由新西兰药剂师于 ${date} 审核。`,
  checkedBadge: '已由新西兰药剂师审核',
  readAloud: '朗读',
  stopReading: '停止朗读',
  suggestLabel: '可以问',
  dataSheetNote: '此药品没有患者用药说明书。本回答根据 Medsafe 药品数据表（供医生和药剂师使用）以通俗语言写成。',
  healthifyLabel: '来自 Healthify 的更多提示（不属于 Medsafe 说明书内容）',
  uncheckedLink: '（未审核链接，测试版）',
  disclaimer: '这是药品说明书中的一般信息，并非针对您个人的建议。请咨询您的药剂师或医生，或拨打 Healthline 0800 611 116。紧急情况请拨打 111。',
  error: '抱歉，Pill-AI 现在无法回答。请稍后再试，或咨询您的药剂师，或拨打 Healthline 0800 611 116。紧急情况请拨打 111。',
  intents: {
    used_for: '用途',
    dose: '服用方法',
    side_effects: '副作用',
    missed_dose: '漏服怎么办',
    how_to_take: '服用方法',
    first_week: '第一周',
    alcohol: '饮酒',
    driving: '驾驶',
    stopping: '安全停药',
    storage_travel: '储存与旅行',
  },
  forms: {
    oral_solid: '片剂或胶囊',
    oral_liquid: '口服液（糖浆或混悬液）',
    inhaled: '吸入器',
    nasal: '鼻喷雾',
    sublingual: '舌下含服',
    injection: '注射剂',
    topical: '乳膏、凝胶或贴剂',
    eye_ear: '滴眼液或滴耳液',
    rectal_vaginal: '栓剂',
    multiple: '多种剂型（同一说明书）',
    other: '其他剂型',
    unknown: '其他剂型',
  },
};

const PACKS = { English: en, 'Te Reo Māori': mi, Samoan: sm, Mandarin: zh };

/** Returns a lookup for the chat chrome in `language`, falling back to English. */
export function chatStrings(language) {
  const pack = PACKS[language] || en;
  const get = (key, ...args) => {
    const v = pack[key] || en[key];
    return typeof v === 'function' ? v(...args) : v;
  };
  get.intent = (k) => pack.intents[k] || en.intents[k] || k;
  get.form = (k) => pack.forms[k] || en.forms[k] || k;
  get.english = (key, ...args) => {
    const v = en[key];
    return typeof v === 'function' ? v(...args) : v;
  };
  get.isEnglish = pack === en;
  get.tag = LANG_TAG[language] || 'en-NZ';
  return get;
}

export const _packsForTest = PACKS;
