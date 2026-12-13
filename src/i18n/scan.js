// "Scan pharmacy label" text (src/scan/ScanLabel.jsx). UI chrome only: what
// was read from the label (medicine name, directions) is shown as written.
//
// REVIEW STATUS: mi, sm and zh are unreviewed first drafts. SCAN_SAFETY_KEYS
// are always shown in English as well, because a wrong dose detail matters.
import { makeStrings } from './lang.js';

const en = {
  fields: {
    medicine: 'Medicine',
    strength: 'Strength',
    directions: 'Directions',
    unitsPerDose: 'How many each time',
    timesPerDay: 'Times per day',
    quantity: 'Quantity supplied',
    repeats: 'Repeats left',
    dispensedDate: 'Date dispensed',
  },
  placeholders: {
    medicine: 'Name on the label',
    strength: 'e.g. 500 mg',
    directions: 'As written on the label',
    unitsPerDose: 'e.g. 1',
    quantity: 'e.g. 60',
    repeats: 'e.g. 2',
  },
  hints: {
    found: 'Read from the label. Check it matches.',
    choose: 'We read more than one possibility. Pick the one on your label.',
    missing: "We couldn't read this clearly. Type it from the label, or leave it blank if it isn't there.",
  },
  needed: '(needed)',
  notOnLabelOption: 'Not on label',
  onlyWhenNeeded: 'Only when needed',
  notEveryDay: 'Not every day',
  matches: 'Matches my label',
  notOnMyLabel: 'Not on my label',
  scanButton: 'Scan pharmacy label',
  reading: 'Reading label…',
  scanNote: "Reads the sticker your pharmacy put on the box. The photo stays on your phone and is deleted once it's read.",
  readFail: "We couldn't read that label. Try again in good light with the label flat, or type the details in.",
  scanFail: "Scanning didn't work this time. You can type the details in instead.",
  reviewAria: 'Check what we read from your label',
  reviewHeading: 'Check each detail against your label', // SAFETY
  reviewNote: "Tick each one when it matches. Change anything that's wrong. Leave a box empty if it isn't on the label.", // SAFETY
  useDetails: 'Use these details',
  scanAgain: 'Scan again',
  cancel: 'Cancel',
};

const mi = {
  fields: {
    medicine: 'Rongoā',
    strength: 'Kaha',
    directions: 'Tohutohu',
    unitsPerDose: 'E hia i ia wā',
    timesPerDay: 'E hia ngā wā i te rā',
    quantity: 'Te nui i hoatu',
    repeats: 'Rongoā tāpiri e toe ana',
    dispensedDate: 'Te rā i hoatu ai',
  },
  placeholders: {
    medicine: 'Te ingoa kei te tohu',
    strength: 'hei tauira: 500 mg',
    directions: 'Pērā i te tuhinga kei te tohu',
    unitsPerDose: 'hei tauira: 1',
    quantity: 'hei tauira: 60',
    repeats: 'hei tauira: 2',
  },
  hints: {
    found: 'I pānuitia mai i te tohu. Tirohia mēnā e ōrite ana.',
    choose: 'He maha ngā kōwhiringa i pānuitia e mātou. Kōwhiria te mea kei tō tohu.',
    missing: 'Kāore i mārama te pānui. Tuhia mai i te tohu, waiho kau rānei mēnā kāore i reira.',
  },
  needed: '(me whakakī)',
  notOnLabelOption: 'Kāore i te tohu',
  onlyWhenNeeded: 'Ina hiahiatia anake',
  notEveryDay: 'Ehara i ia rā',
  matches: 'E ōrite ana ki tōku tohu',
  notOnMyLabel: 'Kāore i tōku tohu',
  scanButton: 'Matawai i te tohu o te toa rongoā',
  reading: 'E pānui ana i te tohu…',
  scanNote: 'Ka pānuitia te tohu i whakapiria e tō toa rongoā ki te pouaka. Ka noho te whakaahua ki tō waea, ā, ka mukua ina oti te pānui.',
  readFail: 'Kāore i taea e mātou te pānui i taua tohu. Ngana anō i te wāhi mārama, kia papatahi te tohu, tuhia rānei ngā taipitopito.',
  scanFail: 'Kāore i angitu te matawai i tēnei wā. Ka taea e koe te tuhi i ngā taipitopito.',
  reviewAria: 'Tirohia ngā mea i pānuitia e mātou i tō tohu',
  reviewHeading: 'Tirohia ia taipitopito ki tō tohu',
  reviewNote: 'Tohua ia mea ina ōrite. Whakatikahia ngā mea hē. Waiho kau tētahi pouaka mēnā kāore i te tohu.',
  useDetails: 'Whakamahia ēnei taipitopito',
  scanAgain: 'Matawai anō',
  cancel: 'Whakakore',
};

const sm = {
  fields: {
    medicine: 'Vailaʻau',
    strength: 'Malosi',
    directions: 'Faatonuga',
    unitsPerDose: 'E fia i taimi taʻitasi',
    timesPerDay: 'Taimi i le aso',
    quantity: 'Aofaʻi na tuuina mai',
    repeats: 'Toe faatumu o totoe',
    dispensedDate: 'Aso na tuuina mai ai',
  },
  placeholders: {
    medicine: 'Igoa i luga o le pepa',
    strength: 'faataitaiga: 500 mg',
    directions: 'E pei ona tusia i le pepa',
    unitsPerDose: 'faataitaiga: 1',
    quantity: 'faataitaiga: 60',
    repeats: 'faataitaiga: 2',
  },
  hints: {
    found: 'Na faitau mai le pepa. Siaki pe tutusa.',
    choose: 'Na matou faitauina ni mea se tele. Filifili le mea o loʻo i lau pepa.',
    missing: 'Na lē manino ona matou faitauina. Tusi mai le pepa, pe tuu avanoa pe a leai.',
  },
  needed: '(manaʻomia)',
  notOnLabelOption: 'E leai i le pepa',
  onlyWhenNeeded: 'Naʻo pe a manaʻomia',
  notEveryDay: 'E lē o aso uma',
  matches: 'E tutusa ma laʻu pepa',
  notOnMyLabel: 'E leai i laʻu pepa',
  scanButton: 'Sikena le pepa a le fale talavai',
  reading: 'O loʻo faitau le pepa…',
  scanNote: 'E faitau le pepa na faapipii e lau fale talavai i le pusa. E nofo le ata i lau telefoni ma tapeese pe a uma ona faitau.',
  readFail: 'Na lē mafai ona matou faitauina lena pepa. Toe taumafai i se mea malamalama ma ia laugatasi le pepa, pe tusi mai faamatalaga.',
  scanFail: 'E leʻi aoga le sikena i lenei taimi. E mafai ona e tusia faamatalaga.',
  reviewAria: 'Siaki mea na matou faitauina mai lau pepa',
  reviewHeading: 'Siaki faamatalaga taʻitasi ma lau pepa',
  reviewNote: 'Faailoga taʻitasi pe a tutusa. Suia soʻo se mea e sese. Tuu avanoa se pusa pe a leai i le pepa.',
  useDetails: 'Faaaoga nei faamatalaga',
  scanAgain: 'Toe sikena',
  cancel: 'Faaleaoga',
};

const zh = {
  fields: {
    medicine: '药品',
    strength: '规格',
    directions: '用法',
    unitsPerDose: '每次几片/几剂',
    timesPerDay: '每天几次',
    quantity: '配药数量',
    repeats: '剩余续配次数',
    dispensedDate: '配药日期',
  },
  placeholders: {
    medicine: '标签上的药名',
    strength: '例如：500 mg',
    directions: '照标签原文填写',
    unitsPerDose: '例如：1',
    quantity: '例如：60',
    repeats: '例如：2',
  },
  hints: {
    found: '从标签读取。请核对是否一致。',
    choose: '读到了不止一种可能。请选择与标签相同的那个。',
    missing: '没能看清楚。请照标签填写；如果标签上没有，就留空。',
  },
  needed: '（必填）',
  notOnLabelOption: '标签上没有',
  onlyWhenNeeded: '仅在需要时',
  notEveryDay: '不是每天',
  matches: '与我的标签一致',
  notOnMyLabel: '我的标签上没有',
  scanButton: '扫描药房标签',
  reading: '正在读取标签…',
  scanNote: '读取药房贴在药盒上的标签。照片只留在您的手机上，读取后即删除。',
  readFail: '没能读取这个标签。请在光线好的地方把标签放平再试，或手动填写。',
  scanFail: '这次扫描没有成功。您可以改为手动填写。',
  reviewAria: '核对我们从标签读取的内容',
  reviewHeading: '请逐项与标签核对',
  reviewNote: '每项一致后打勾。有错就改。标签上没有的项目请留空。',
  useDetails: '使用这些信息',
  scanAgain: '重新扫描',
  cancel: '取消',
};

export const SCAN_PACKS = { English: en, 'Te Reo Māori': mi, Samoan: sm, Mandarin: zh };
export const scanStrings = makeStrings(SCAN_PACKS);
export const SCAN_SAFETY_KEYS = ['reviewHeading', 'reviewNote'];
