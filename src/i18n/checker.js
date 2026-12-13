// Medicine checker and change alerts text (src/MyMedsCard.jsx). UI chrome
// only. Results, leaflet quotes and alert text come from the server in
// pharmacist-reviewed English and are not translated.
//
// REVIEW STATUS: mi, sm and zh are unreviewed first drafts. CHECKER_SAFETY_KEYS
// are always shown in English as well.
import { makeStrings } from './lang.js';

const en = {
  title: 'Medicine checker and updates',
  keptLocal: 'Kept only on this phone.',
  updatesTitle: 'Updates about your medicines',
  pharmacNotice: 'Pharmac notice',
  medsafeLeaflet: 'Medsafe leaflet',
  gotIt: 'Got it',
  matchedOnPhone: 'Matched on your phone. Pill-AI doesn’t see your medicines.',
  removeAria: (name) => `Remove ${name}`,
  empty: 'No medicines yet. Set a reminder or add one below.',
  alsoChecked: (list) => `Also checked, from My medicines: ${list}`,
  addPlaceholder: 'Add a medicine, e.g. Panadol',
  add: 'Add',
  checking: 'Checking…',
  checkButton: 'Check my medicines together',
  namesSentNote: 'Your medicine names are sent only for this check and aren’t saved.',
  unavailable: 'The medicine checker isn’t available right now. Please ask your pharmacist.', // SAFETY
  resultsInEnglish: '',
  status_same_medicine: 'Same medicine', // SAFETY
  status_mentioned: 'Leaflet mentions this', // SAFETY
  status_known_risk: 'Pharmacist-checked warning', // SAFETY
  status_pending: 'Not checked yet',
  status_no_leaflet: 'No leaflet to check',
  status_not_found: 'Not named in the leaflets',
  leafletSays: (leaflet) => `The ${leaflet} leaflet says:`,
  readLeaflet: 'Read the Medsafe leaflet',
  leaflets: 'Leaflets:',
};

const mi = {
  title: 'Kaitirotiro rongoā me ngā whakahounga',
  keptLocal: 'Ka noho ki tēnei waea anake.',
  updatesTitle: 'Ngā whakahounga mō ō rongoā',
  pharmacNotice: 'Pānui a Pharmac',
  medsafeLeaflet: 'Pukapuka a Medsafe',
  gotIt: 'Kua mārama',
  matchedOnPhone: 'I whakaritea ki tō waea. Kāore a Pill-AI e kite i ō rongoā.',
  removeAria: (name) => `Tangohia te ${name}`,
  empty: 'Kāore anō he rongoā. Tautuhia he whakamaumahara, tāpiritia rānei tētahi ki raro.',
  alsoChecked: (list) => `I tirohia hoki, mai i Aku rongoā: ${list}`,
  addPlaceholder: 'Tāpiri rongoā, hei tauira: Panadol',
  add: 'Tāpiri',
  checking: 'E tirotiro ana…',
  checkButton: 'Tirohia ōku rongoā ngātahi',
  namesSentNote: 'Ka tukuna ngā ingoa o ō rongoā mō tēnei tirotiro anake, ā, kāore e tiakina.',
  unavailable: 'Kāore te kaitirotiro rongoā e wātea ana ināianei. Pātai atu ki tō kai whakarite rongoā.',
  resultsInEnglish: 'Kei te reo Pākehā ngā hua i raro iho. Nō ngā pukapuka a Medsafe, ā, kāore anō kia whakamāoritia.',
  status_same_medicine: 'He rongoā ōrite',
  status_mentioned: 'Ka whakahuatia tēnei e te pukapuka',
  status_known_risk: 'He whakatūpato kua tirohia e tētahi kai whakarite rongoā',
  status_pending: 'Kāore anō kia tirohia',
  status_no_leaflet: 'Kāore he pukapuka hei tirotiro',
  status_not_found: 'Kāore i whakahuatia i ngā pukapuka',
  leafletSays: (leaflet) => `E ai ki te pukapuka ${leaflet}:`,
  readLeaflet: 'Pānuitia te pukapuka a Medsafe',
  leaflets: 'Ngā pukapuka:',
};

const sm = {
  title: 'Siaki vailaʻau ma faafouga',
  keptLocal: 'E teu i lenei telefoni naʻo.',
  updatesTitle: 'Faafouga e uiga i au vailaʻau',
  pharmacNotice: 'Faasilasilaga a Pharmac',
  medsafeLeaflet: 'Pepa a Medsafe',
  gotIt: 'Ua malamalama',
  matchedOnPhone: 'Na faatusatusa i lau telefoni. E lē vaai Pill-AI i au vailaʻau.',
  removeAria: (name) => `Aveese le ${name}`,
  empty: 'E leai ni vailaʻau. Seti se faamanatu pe faaopoopo se tasi i lalo.',
  alsoChecked: (list) => `Na siakiina foʻi, mai Oʻu vailaʻau: ${list}`,
  addPlaceholder: 'Faaopoopo se vailaʻau, faataitaiga: Panadol',
  add: 'Faaopoopo',
  checking: 'O loʻo siaki…',
  checkButton: 'Siaki faatasi oʻu vailaʻau',
  namesSentNote: 'E lafo igoa o au vailaʻau mo lenei siaki naʻo, ma e lē teuina.',
  unavailable: 'E lē o avanoa le siaki vailaʻau i le taimi nei. Fesili i lau fomaʻi talavai.',
  resultsInEnglish: 'O tali o loʻo i lalo o loʻo i le gagana Peretania. E mai pepa a Medsafe ma e leʻi faaliliuina.',
  status_same_medicine: 'Vailaʻau e tasi',
  status_mentioned: 'O loʻo taʻua e le pepa',
  status_known_risk: 'Lapataiga ua siakiina e se fomaʻi talavai',
  status_pending: 'E leʻi siakiina',
  status_no_leaflet: 'E leai se pepa e siaki ai',
  status_not_found: 'E leʻi taʻua i pepa',
  leafletSays: (leaflet) => `Fai mai le pepa ${leaflet}:`,
  readLeaflet: 'Faitau le pepa a Medsafe',
  leaflets: 'Pepa:',
};

const zh = {
  title: '药品检查与更新',
  keptLocal: '只保存在这部手机上。',
  updatesTitle: '关于您药品的更新',
  pharmacNotice: 'Pharmac 通知',
  medsafeLeaflet: 'Medsafe 说明书',
  gotIt: '知道了',
  matchedOnPhone: '在您的手机上匹配。Pill-AI 看不到您用的药。',
  removeAria: (name) => `移除 ${name}`,
  empty: '还没有药品。请设置提醒，或在下面添加。',
  alsoChecked: (list) => `也一并检查（来自“我的药品”）：${list}`,
  addPlaceholder: '添加药品，例如：Panadol',
  add: '添加',
  checking: '正在检查…',
  checkButton: '一起检查我的药品',
  namesSentNote: '药名只为这次检查发送，不会保存。',
  unavailable: '药品检查现在无法使用。请咨询您的药剂师。',
  resultsInEnglish: '以下结果为英文，来自 Medsafe 说明书，尚未翻译。',
  status_same_medicine: '同一种药',
  status_mentioned: '说明书提到了这一点',
  status_known_risk: '经药剂师核实的警告',
  status_pending: '尚未审核',
  status_no_leaflet: '没有说明书可查',
  status_not_found: '说明书中未提及',
  leafletSays: (leaflet) => `${leaflet} 说明书写道：`,
  readLeaflet: '阅读 Medsafe 说明书',
  leaflets: '说明书：',
};

export const CHECKER_PACKS = { English: en, 'Te Reo Māori': mi, Samoan: sm, Mandarin: zh };
export const checkerStrings = makeStrings(CHECKER_PACKS);
export const CHECKER_SAFETY_KEYS = ['unavailable', 'status_same_medicine', 'status_mentioned', 'status_known_risk'];
