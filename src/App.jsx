import EarnCard from './EarnCard.jsx';
import React, { useState, useEffect, useRef } from 'react';
import './App.css';
import logo from './assets/pill-ai-logo.png'; // ✅ Updated image import
import ChatReply from './components/ChatReply.jsx';
import { chatStrings, CHAT_LANGS, LANG_TAG } from './i18n/chat.js';
import { betaSession, APP_VERSION } from './beta.js';
import { useSwipeable } from 'react-swipeable';
import { LearnCard } from './LearnCard.jsx';
import { MyMedsCard } from './MyMedsCard.jsx';
import { NUDGE_MS, buildNudgeTitle, buildNudgeBody } from './notifications/nudgeCopy';
import {
  scheduleReminder, cancelReminder, cancelRemindersByPrefix, syncReminders,
  ensureReminderPermission, isNativeApp, onReminderTap, registerReminderActions,
} from './notifications/api';
import CheerTab from './cheer/CheerTab.jsx';
import { notifySquad } from './cheer/api.js';
import HowToPillAI from './components/HowToPillAI.jsx';
import PrivacyPolicy from './components/PrivacyPolicy.jsx';
import FAQ from './components/FAQ.jsx';
import InstallAppButton from './InstallAppButton';
import TextSizeButton from './ui/TextSizeButton';
import Welcome from './ui/Welcome';
import { needsWelcome } from './ui/firstRun';
import IosInstallHint from './IosInstallHint';
import { recordDoseTaken, dayKey } from './gamification/actions';
import { apiUrl } from './apiBase';
import { addMyMed } from './myMeds';
import ScanLabel from './scan/ScanLabel.jsx';
import MyMedsPanel from './health/MyMedsPanel.jsx';
import { logDoseByName } from './health/store';
import { syncHealthReminders, handleDoseAction, DOSE_ACTIONS } from './health/reminders';



// 🚨 Overdue bookkeeping
const getOverdueMap = () => {
  try { return JSON.parse(localStorage.getItem('overdueMap') || '{}'); }
  catch { return {}; }
};
const setOverdueMap = (m) => localStorage.setItem('overdueMap', JSON.stringify(m));

const getDoseSchedule = () => {
  try { return JSON.parse(localStorage.getItem('doseSchedule') || '[]'); }
  catch { return []; }
};
const getTakenSet = () => new Set(JSON.parse(localStorage.getItem('takenTimestamps') || '[]'));

let overdueCheckInFlight = false;

// 💊 TrackCard Component

// Question starters shown under an empty chat box. The label is in the
// user's language; the text typed in is English because answers are matched
// in English. The user finishes the sentence with their medicine's name.
const SUGGESTED_STARTS = [
  ['missed_dose', 'I missed a dose of '],
  ['side_effects', 'What are the side effects of '],
  ['dose', 'How do I take '],
  ['alcohol', 'Can I drink alcohol with '],
];

function App() {
  const [loading, setLoading] = useState(false);
    // The chosen language is remembered on this phone only (no account).
    const [language, setLanguageState] = useState(() => {
      try {
        const saved = localStorage.getItem('pillai.language');
        return CHAT_LANGS.includes(saved) ? saved : 'English';
      } catch { return 'English'; }
    });
    const setLanguage = (lang) => {
      const next = CHAT_LANGS.includes(lang) ? lang : 'English';
      setLanguageState(next);
      try { localStorage.setItem('pillai.language', next); } catch { /* private mode */ }
      // Translated screens outside the chat (src/i18n/useUiLanguage.js) follow along.
      try { window.dispatchEvent(new Event('pillai:language')); } catch { /* no DOM */ }
    };
    const [question, setQuestion] = useState('');
    const [reply, setReply] = useState(null);         // last /api/ask reply
    const chatHistoryRef = useRef([]);                 // recent user questions (no answers kept)
    const lastContextRef = useRef(null);               // what the last reply was about (keys only, no text)
    const [answer, setAnswer] = useState('');
    const [medsTaken, setMedsTaken] = useState(0);
    const [takenTimestamps, setTakenTimestamps] = useState([]);
    const [nextDoseTime, setNextDoseTime] = useState(null);
    const [timeRemaining, setTimeRemaining] = useState('');
    const [isLongTerm, setIsLongTerm] = useState(false);
    const [durationDays, setDurationDays] = useState(7); // Default 7 days
    const [reminderDrug, setReminderDrug] = useState('');
    const [showReminderForm, setShowReminderForm] = useState(false);
    const [timesPerDay, setTimesPerDay] = useState(1);
    const [dailyTimes, setDailyTimes] = useState(['']);
    const [isCourseComplete, setIsCourseComplete] = useState(false);
    const [isListening, setIsListening] = useState(false);
    const [activeTab, setActiveTab] = useState('ask'); // Options: ask, track, voice, learn, earn, support
    // ?join=ABC123 opens the Cheer tab with a friend's invite code filled in.
    const [cheerJoinCode] = useState(() => {
      try { return (new URLSearchParams(window.location.search).get('join') || '').toUpperCase().slice(0, 6); }
      catch { return ''; }
    });
    const [slideDir, setSlideDir] = useState('right'); // 'left' or 'right'
    // 🔔 In‑app toast state
    const [toast, setToast] = useState(null);           // { title, body } or null
    const [toastVisible, setToastVisible] = useState(false);
    const [showWelcome, setShowWelcome] = useState(() => needsWelcome());
    const [openModal, setOpenModal] = useState(null); // 'instructions' | 'privacy' | 'faq' | null



// /api/ask language codes. Answers are English-only until translations are
// reviewed; the server says so in the reply.
const ASK_LANG = { English: 'en', Samoan: 'sm', Mandarin: 'zh', 'Te Reo Māori': 'mi', 'Te Reo Maori': 'mi' };

// ----- i18n helpers -----
const NORMALIZE_LANG = (uiLang) => {
  const map = {
    English: 'English',
    Samoan: 'Samoan',
    Mandarin: 'Chinese (Simplified)', // adjust to what your backend expects
    'Te Reo Māori': 'Māori',          // many models expect "Māori" (or "Te Reo Maori")
    'Te Reo Maori': 'Māori',
  };
  return map[uiLang] || uiLang;
};

const labels = {
  English: {
    tabChat: 'Chat',
    tabTrack: 'Track',
    tabVoice: 'Voice',
    tabLearn: 'Learn',
    tabEarn: 'Earn',
    tabSupport: 'Cheer',
    languageLabel: 'Language:',
    medicinesChat: 'MEDICINES CHAT',
    askPlaceholder: '💡 Ask a medication related question',
    send: 'Send',
    stop: 'Stop',
    listening: 'Listening…',   // ← add
    thinking: 'Thinking…',     // ← add
    tapToAsk: 'Tap to Ask',
    setReminder: '➕ Set Med Reminder',
    trackYourMedication: '📈 Track Your Medication',
    nextDoseNotSet: 'Next dose: not set',
    overdue: (mins) => `Overdue: ${mins} min ago`,
    nextDoseIn: (time) => `Next dose in: ${time}`,
    medsTaken: 'Meds Taken',
    cancelReminders: 'Cancel Reminders',
    voiceAssistant: 'Voice Assistant',
    howto: 'How-to',
    privacy: 'Privacy',
    faq: 'FAQ',
    greatJob: 'Great job!',
    completedAll: "You've completed all your scheduled doses. Keep up the good work!",
  },
  'Te Reo Māori': {
    tabChat: 'Kōrero',
    tabTrack: 'Turuki',
    tabVoice: 'Reo',
    tabLearn: 'Ako',
    tabEarn: 'Whiwhi',
    tabSupport: 'Tautoko',
    languageLabel: 'Reo:',
    medicinesChat: 'KŌRERORERO RONGOĀ',
    askPlaceholder: '💡 Pātai mō ngā rongoā',
    send: 'Tukua',
   stop: 'Katia',
    listening: 'E whakarongo ana…',  // ← add
    thinking: 'E whakaaro ana…',     // ← add
    tapToAsk: 'Pāwhiritia kia pātai',
    setReminder: '➕ Tautuhia he Whakamaumahara',
    trackYourMedication: '📈 Aroturuki i ō Rongoā',
    nextDoseNotSet: 'Te horopeta e whai ake nei: kāore anō kia tautuhia',
    overdue: (mins) => `Whakaroa: ${mins} meneti ki muri`,
    nextDoseIn: (time) => `Te horopeta e whai ake nei i: ${time}`,
    medsTaken: 'Kua Tangohia ngā Rongoā',
    cancelReminders: 'Whakakore Whakamaumahara',
    voiceAssistant: 'Kaitautoko Reo',
    howto: 'Me pēhea',
    privacy: 'Tūmataiti',
    faq: 'Ngā Pātai Auau',
    greatJob: 'Tino pai!',
    completedAll: 'Kua oti katoa ō horopeta kua whakaritea. Kia kaha tonu!',
  },
  Samoan: {
    tabChat: 'Talanoa',
    tabTrack: 'Siaki',
    tabVoice: 'Leo',
    tabLearn: 'Ao',
    tabEarn: 'Maua',
    tabSupport: 'Lagolago',
    languageLabel: 'Gagana:',
    medicinesChat: 'TALANOAGA O VAILAʻAU',
    askPlaceholder: '💡 Fesili e uiga i vailaʻau',
    send: 'Auina',
stop: 'Taofi',
    listening: 'Fa‘alogo…',         // ← add
    thinking: 'O lo‘o mafaufau…',    // ← add
    tapToAsk: 'Kiliki e fesili',
    setReminder: '➕ Seti Manatua',
    trackYourMedication: '📈 Siaki au Vailaʻau',
    nextDoseNotSet: 'Taimi e sosoo ai: e leʻi setiina',
    overdue: (mins) => `Faʻatuai: ${mins} minute talu ai`,
    nextDoseIn: (time) => `Taimi e sosoo ai i totonu o: ${time}`,
    medsTaken: 'Ua Inu Vailaʻau',
    cancelReminders: 'Soloia Manatua',
    voiceAssistant: 'Fesoasoani Leo',
    howto: 'Faʻaaogā',
    privacy: 'Tūmataiti',
    faq: 'FAQ',
    greatJob: 'Matagofie!',
    completedAll: 'Ua maeʻa uma au horopeta faatulagaina. Faʻaauau pea!',
  },
  Mandarin: {
    tabChat: '聊天',
    tabTrack: '追踪',
    tabVoice: '语音',
    tabLearn: '学习',
    tabEarn: '奖励',
    tabSupport: '支持',
    languageLabel: '语言：',
    medicinesChat: '用药咨询',
    askPlaceholder: '💡 请输入与用药相关的问题',
    send: '发送',
 stop: '停止',
    listening: '正在聆听…',          // ← add
    thinking: '正在思考…',            // ← add
    tapToAsk: '点击提问',
    setReminder: '➕ 设置提醒',
    trackYourMedication: '📈 用药追踪',
    nextDoseNotSet: '下一次用药：未设置',
    overdue: (mins) => `已超时：${mins} 分钟前`,
    nextDoseIn: (time) => `距离下一次用药：${time}`,
    medsTaken: '已服药',
    cancelReminders: '取消提醒',
    voiceAssistant: '语音助手',
    howto: '使用说明',
    privacy: '隐私',
    faq: '常见问题',
    greatJob: '太棒了！',
    completedAll: '你已完成所有预定剂量，继续保持！',
  },
};

const t = (key, ...args) => {
  const pack = labels[language] || labels.English;
  const v = pack[key] ?? labels.English[key] ?? key;
  return typeof v === 'function' ? v(...args) : v;
};

const BCP47 = {
  English: 'en-US',          // or 'en-NZ' if you prefer
'Te Reo Māori': 'mi-NZ', // more reliable on some browsers
  Samoan: 'sm',
  Mandarin: 'zh-CN',
};


    const toastTimerRef = useRef(null);
    // Guards so we attach each foreground listener exactly once
        const swListenerAttachedRef = useRef(false);
        const chatAbortRef = useRef(null); // aborts an in-flight chat stream
        const answerBoxRef = useRef(null);

        // NEW: textarea ref + autosize
const questionRef = useRef(null);

function autosizeTextarea(el) {
  if (!el) return;
  el.style.height = 'auto';
  el.style.height = el.scrollHeight + 'px';
}

// Keep it sized when the text or UI language changes
useEffect(() => { autosizeTextarea(questionRef.current); }, [question, language]);
// Screen readers and fonts follow the chosen language.
useEffect(() => { try { document.documentElement.lang = LANG_TAG[language] || 'en-NZ'; } catch { /* no DOM */ } }, [language]);

        // 🔔 Gentle periodic beep while the model is thinking
const thinkingBeepRef = useRef({ ctx: null, intervalId: null });

function playSingleBeep() {
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    const ctx = thinkingBeepRef.current.ctx || new AC();
    thinkingBeepRef.current.ctx = ctx;
    if (ctx.state === 'suspended') ctx.resume();

    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.value = 880;   // A5
    gain.gain.value = 0.002;     // very soft
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    setTimeout(() => { osc.stop(); osc.disconnect(); gain.disconnect(); }, 120);
  } catch {}
}
function startThinkingBeep() {
  if (thinkingBeepRef.current.intervalId) return;
  playSingleBeep();                             // beep immediately
  thinkingBeepRef.current.intervalId = setInterval(playSingleBeep, 3000);
}
function stopThinkingBeep() {
  try { clearInterval(thinkingBeepRef.current.intervalId); } catch {}
  thinkingBeepRef.current.intervalId = null;
  try { thinkingBeepRef.current.ctx?.close(); } catch {}
  thinkingBeepRef.current.ctx = null;
}

     // === modal helpers (must be inside App so they can access setOpenModal) ===
function openModalAndSetHash(kind) {
  setOpenModal(kind);
  const map = { instructions: 'howto', privacy: 'privacy', faq: 'faq' };
  const hash = map[kind] || '';
  if (hash) {
    // setting location.hash guarantees a 'hashchange' event
    location.hash = hash;
  }
}

function closeModalAndClearHash() {
  setOpenModal(null);
  if (location.hash) {
    // clear the fragment without a full reload
    history.replaceState({}, '', location.pathname + location.search);
    // ensure effect runs once more and leaves modal closed
    setTimeout(() => setOpenModal(null), 0);
  }
}

    // Helper to show a toast for a few seconds
    const TOAST_HIDE_MS = 6000;
    function showToast(title, body) {
    setToast({ title, body });
    setToastVisible(true);
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToastVisible(false), TOAST_HIDE_MS);
    }

// (Foreground FCM push removed: reminders are local notifications now.)

useEffect(() => {
  if (!cheerJoinCode) return;
  setActiveTab('support');
  try { window.history.replaceState({}, '', window.location.origin + window.location.pathname); } catch {}
}, [cheerJoinCode]);

useEffect(() => {
  const applyFromHash = () => {
    const h = (location.hash || '').slice(1);
    if (h === 'howto') setOpenModal('instructions');
    else if (h === 'privacy') setOpenModal('privacy');
    else if (h === 'faq') setOpenModal('faq');
    else setOpenModal(null);
  };

  // run once for direct loads like /#howto
  applyFromHash();

  // listen to BOTH events
  window.addEventListener('hashchange', applyFromHash);
  window.addEventListener('popstate', applyFromHash);

  return () => {
    window.removeEventListener('hashchange', applyFromHash);
    window.removeEventListener('popstate', applyFromHash);
  };
}, []);

useEffect(() => {
  if (activeTab === 'voice' && !isListening && loading) {
    startThinkingBeep();
  } else {
    stopThinkingBeep();
  }
  return () => stopThinkingBeep();
}, [activeTab, isListening, loading]);

useEffect(() => {
  const onKey = (e) => {
    if (e.key === 'Escape') { closeModalAndClearHash(); return; }
    // don’t trigger when typing in inputs/textareas
    const t = e.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;

    const k = e.key.toLowerCase();
    if (k === 'h') openModalAndSetHash('instructions');    // h = How-to
    if (k === 'p') openModalAndSetHash('privacy');          // p = Privacy
    if (e.key === '?' || (e.shiftKey && e.key === '/')) {   // ? = FAQ
      e.preventDefault();
      openModalAndSetHash('faq');
    }
  };
  window.addEventListener('keydown', onKey);
  return () => window.removeEventListener('keydown', onKey);
}, []);

const goToTab = (newTab, dir) => {
  if (dir) {
    // when caller knows swipe direction (left/right)
    setSlideDir(dir);
  } else {
    // when clicking tab buttons (no wrap); pick best direction
    const oldIndex = tabOrder.indexOf(activeTab);
    const newIndex = tabOrder.indexOf(newTab);
    const len = tabOrder.length;
    const forward  = (newIndex - oldIndex + len) % len;   // moving right
    const backward = (oldIndex - newIndex + len) % len;   // moving left
    setSlideDir(forward <= backward ? 'right' : 'left');
  }
  setActiveTab(newTab);
};


    const tabOrder = ['ask', 'track', 'voice', 'learn', 'earn', 'support'];
    // 👇 add these helpers right after tabOrder
    const nextTabOf = (cur) => {
    const i = tabOrder.indexOf(cur);
    return tabOrder[(i + 1) % tabOrder.length];
    };
    const prevTabOf = (cur) => {
    const i = tabOrder.indexOf(cur);
    return tabOrder[(i - 1 + tabOrder.length) % tabOrder.length];
    };

    const handlers = useSwipeable({
    // left swipe moves to the next tab (wraps); animate as sliding right
    onSwipedLeft: () => goToTab(nextTabOf(activeTab), 'right'),
    // right swipe moves to the previous tab (wraps); animate as sliding left
    onSwipedRight: () => goToTab(prevTabOf(activeTab), 'left'),
    preventDefaultTouchmoveEvent: true,
    trackMouse: true,
    });


    const hasReminder =
        reminderDrug &&
        (isLongTerm || (durationDays && durationDays > 0)) &&
        timesPerDay > 0;

        function extractMedicineName(answer) {
        if (!answer) return '';
        const match = answer.match(/\b([A-Z][a-z]+(?:\s[A-Z][a-z]+)?)\b/);
        return match ? match[0] : '';
        }

        // 📅 Extract "for X days" / "X days" / "X weeks" / long-term phrases
function extractDuration(text) {
  if (!text || typeof text !== 'string') {
    return { isLongTerm: false, days: null };
  }

  if (/\blong[-\s]?term\b/i.test(text) || /\bindefinite\b/i.test(text)) {
    return { isLongTerm: true, days: null };
  }

  const wk = text.match(/\b(\d+)\s*weeks?\b/i);
  if (wk) return { isLongTerm: false, days: parseInt(wk[1], 10) * 7 };

  const d1 = text.match(/\bfor\s+(\d+)\s*days?\b/i);
  if (d1) return { isLongTerm: false, days: parseInt(d1[1], 10) };

  const d2 = text.match(/\b(\d+)\s*days?\b/i);
  if (d2) return { isLongTerm: false, days: parseInt(d2[1], 10) };

  return { isLongTerm: false, days: null };
}

// --- Client-side cleaners used for streamed text ---
function stripInlineCitationsUI(s = '') {
  return String(s)
    // remove bracketed inline citations like  or [1]
    .replace(/\s*[【\[][^】\]\n]{1,120}[】\]]/g, '')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function tidyStyleUI(s = '') {
  let out = String(s).replace(/\r/g, '');

  // remove bullets/emojis at line starts
  out = out
    .replace(/^\s*(✅|📌|⚠️|👉|🔹|•|\*|–|—)\s*/gm, '')
    .replace(/(✅|📌|⚠️|👉|🔹)/g, '');

  // normalize "- " bullets and spacing
  out = out.replace(/([:.!?])\s*-\s+/g, '$1\n- ');
  out = out.replace(/\s+-\s+(?=[A-Za-z(])/g, '\n- ');
  out = out.replace(/-\s+/g, '- ');
  out = out.replace(/\n{3,}/g, '\n\n');
  out = out.replace(/\n(?!-|\n)/g, ' ');
  out = out.replace(/[ \t]+/g, ' ').trim();
  out = out.replace(/\s*source:\s*/i, '\nSource: ');

  return out;
}


    // ✅ Only allow Meds Taken button if within 30 min of next dose
function isDoseWindowOpen() {
  if (!nextDoseTime) return false;
  const doseDate = nextDoseTime instanceof Date ? nextDoseTime : new Date(nextDoseTime);
  const now = Date.now();
  const diffMins = Math.abs((doseDate.getTime() - now) / 60000); // 60000 ms per minute
  const key = doseDate.toISOString(); // matches how takenTimestamps are stored
  return diffMins <= 30 && !takenTimestamps.includes(key);
}

// ✅ Find past-due, not-yet-taken doses and fire an "Overdue" push now
async function checkAndHandleOverdueDoses() {
  const schedule = getDoseSchedule();            // array of ISO strings (main reminder times)
  if (!Array.isArray(schedule) || schedule.length === 0) return;

  const takenSet = getTakenSet();                // ISO strings you already store
  const overdueMap = getOverdueMap();            // doseISO -> true (already alerted)
  const now = Date.now();

  // Only consider overdue in the last 24h to avoid spamming very old entries
  const cutoff = now - 24 * 60 * 60 * 1000;

  // Find main dose timestamps that are past, not taken, and not already overdue-notified
  const overdueList = schedule
    .filter(ts => {
      const t = new Date(ts).getTime();
      return t <= now && t >= cutoff && !takenSet.has(ts) && !overdueMap[ts];
    })
    .sort((a, b) => new Date(a) - new Date(b));

  if (overdueList.length === 0) return;

  // The overdue nudge itself is scheduled on the phone when the reminder is
  // saved (tag dose:<ISO>:n2) and cancelled when the dose is marked taken, so
  // nothing is sent from here. This only tells a linked Cheer Squad (if on).
  for (const mainISO of overdueList) {
    try {
// 🆕 also notify supporters (MVP)
try {
  // Only if they turned on sharing in the Cheer tab; no medicine or time is sent.
  await notifySquad('NUDGE_REQUEST');
} catch (e) {
  console.warn('NUDGE_REQUEST write failed:', e);
}

// Mark this dose as alerted so we don't duplicate
overdueMap[mainISO] = true;

    } catch (err) {
      console.error('❌ Failed to schedule overdue notification for', mainISO, err);
    }
  }
  setOverdueMap(overdueMap);
}

async function handleVoiceQuery(transcript) {
  const q = (transcript || '').trim();
  if (!q) return;
 await streamAnswerForText(q, { speak: true }); // ← speak only for Voice tab
}

// Asks /api/ask. Every reply is a pharmacist-reviewed leaflet answer or a
// fixed safety message; there is no live AI text. `extra` carries the user's
// tap on a button (which form, which medicine, which topic).
async function streamAnswerForText(initialQuestion, options = {}, extra = {}) {
  const speak = !!options.speak;
  const userQ = (initialQuestion || question || '').trim();
  if (!userQ && !extra.medicine_key) return;

  try { chatAbortRef.current?.abort(); } catch {}
  try { window.speechSynthesis?.cancel(); } catch {}
  const controller = new AbortController();
  chatAbortRef.current = controller;

  if (initialQuestion) setQuestion(initialQuestion);
  setShowReminderForm(false);
  setLoading(true);
  setAnswer('');
  setReply(null);

  const payload = {
    question: userQ,
    lang: ASK_LANG[language] || 'en',
    history: chatHistoryRef.current.slice(-4),
    ...(lastContextRef.current ? { context: lastContextRef.current } : {}),
    ...extra,
    session: betaSession(),
    app_version: APP_VERSION,
  };

  try {
    const res = await fetch(apiUrl('/api/ask'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: controller.signal,
      cache: 'no-store',
    });
    const r = await res.json();
    setReply({ ...r, _question: userQ });
    // Keys only, so "what about the liquid?" or "yes" can follow on.
    lastContextRef.current = {
      medicine_key: r.medicine_key || null, intent: r.intent || null,
      form_group: r.form_group || null, suggested_key: r.suggested_key || null,
    };
    setAnswer(r.text || '');
    // Remember what was asked, so "and the side effects?" works next time.
    if (!extra.medicine_key && !extra.form_group && !extra.intent) {
      chatHistoryRef.current = [...chatHistoryRef.current, { role: 'user', text: userQ }].slice(-6);
    }
    if (speak && r.text) {
      const spoken = r.text.split('\n').filter((l) => !l.startsWith('[UNREVIEWED')).join('\n');
      setTimeout(() => speakAnswer(spoken), 0);
    }
  } catch (err) {
    if (err?.name !== 'AbortError') {
      console.error(err);
      const cs = chatStrings(language);
      // Always include the English, so the 111 line can't be lost in translation.
      const msg = cs.isEnglish ? cs('error') : `${cs('error')}\n\n${cs.english('error')}`;
      setReply({ route: 'unavailable', text: msg, options: [] });
      setAnswer(msg);
    }
  } finally {
    setLoading(false);
    if (chatAbortRef.current === controller) chatAbortRef.current = null;
  }
}

function handleReplyOption(opt) {
  const prev = reply || {};
  streamAnswerForText(prev._question || question, {}, {
    medicine_key: opt.medicine_key || prev.medicine_key || undefined,
    intent: opt.intent || prev.intent || undefined,
    form_group: opt.form_group || undefined,
  });
}


async function submitQuestionStreaming(e) {
  e.preventDefault();
  const q = (question || '').trim();
  if (!q) return;           // ignore empty submits
  await streamAnswerForText('');  // use current `question` state
}

function speakAnswer(text) {
  const utterance = new SpeechSynthesisUtterance(text);
  // Answers are English (pharmacist-checked translations aren't ready), so
  // read them with an English voice. A Māori or Mandarin voice reading
  // English medicine text is hard to follow.
  const lang = 'en-NZ';
  utterance.lang = lang;

  // Try to pick a matching voice if available
  const chooseVoice = () => {
    const voices = speechSynthesis.getVoices?.() || [];
    const exact = voices.find(v => v.lang?.toLowerCase() === lang.toLowerCase());
    const prefix = voices.find(v => v.lang?.toLowerCase().startsWith(lang.split('-')[0].toLowerCase()));
 utterance.voice = exact || prefix || null;
// subtle ping when TTS begins
utterance.onstart = () => { try { playSingleBeep(); } catch {} };
speechSynthesis.speak(utterance);
  };

  // Some browsers load voices asynchronously
  if (!speechSynthesis.getVoices || speechSynthesis.getVoices().length > 0) {
    chooseVoice();
  } else {
    const handler = () => { try { chooseVoice(); } finally { speechSynthesis.removeEventListener('voiceschanged', handler); } };
    speechSynthesis.addEventListener('voiceschanged', handler);
  }
}

    // 🔁 Restore progress from localStorage
    useEffect(() => {
        const saved = localStorage.getItem('medsTaken');
        const reminder = JSON.parse(localStorage.getItem("activeReminder"));
        if (saved && reminder && reminder.days && reminder.timesPerDay) {
            const totalDoses = reminder.days * reminder.timesPerDay;
            const taken = Number(saved);
            setMedsTaken(taken);
            const takenList = JSON.parse(localStorage.getItem("takenTimestamps")) || [];
            setTakenTimestamps(takenList);
            if (taken >= totalDoses) {
                setIsCourseComplete(true);
            }
        }
    }, []);

    // 🎯 Tell the Cheer Squad at 25/50/75/100% of a course (only if the person
    // turned sharing on in the Cheer tab; the medicine is never sent).
useEffect(() => {
  const total = (durationDays || 0) * (timesPerDay || 0);
  if (!total) return;

  const progress = Math.floor((medsTaken / total) * 100);
  // Remembered per course, so a new reminder starts from 0 again.
  const course = localStorage.getItem('activeReminder') || '';
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem('lastCheerMilestone') || '{}') || {}; } catch {}
  const last = saved.course === course ? Number(saved.last || 0) : 0;
  const nextMilestone = [100, 75, 50, 25].find(m => progress >= m && m > last);
  if (!nextMilestone) return;

  localStorage.setItem('lastCheerMilestone', JSON.stringify({ course, last: nextMilestone }));
  notifySquad('CHEER_REQUEST', { milestone: nextMilestone })
    .catch(err => console.warn('CHEER_REQUEST failed:', err?.message || err));
}, [medsTaken, durationDays, timesPerDay]);

    // Next dose = the earliest saved dose that isn't taken and isn't more than
    // 30 minutes past. Doses that just went off stay current, so opening the
    // app from a reminder still shows Meds Taken. (This used to rebuild the
    // times from scratch and skip any dose already past, so after a reminder
    // fired and the app reopened, the dose could no longer be marked taken.)
    useEffect(() => {
        const reminder = JSON.parse(localStorage.getItem("activeReminder"));
        if (!reminder || !reminder.days || !reminder.timesPerDay) return;

        const schedule = JSON.parse(localStorage.getItem('doseSchedule') || '[]');
        const taken = new Set(JSON.parse(localStorage.getItem('takenTimestamps') || '[]'));
        const from = Date.now() - 30 * 60 * 1000;
        const next = schedule
            .filter((ts) => !taken.has(ts))
            .map((ts) => new Date(ts))
            .filter((d) => d.getTime() > from)
            .sort((x, y) => x - y)[0];
        if (next) setNextDoseTime(next);
    }, [dailyTimes]);

// [PILL-AI] Live countdown
useEffect(() => {
  if (!nextDoseTime) return;

  const tick = () => {
    const target = nextDoseTime instanceof Date ? nextDoseTime : new Date(nextDoseTime);
    const diff = target.getTime() - Date.now();

    if (diff <= 0) {
      setTimeRemaining('due now');
      return;
    }

    const totalMin = Math.floor(diff / 60000);
    const hrs = Math.floor(totalMin / 60);
    const mins = totalMin % 60;
    setTimeRemaining(`${hrs > 0 ? `${hrs}h ` : ''}${mins}m`);
  };

  tick(); // set immediately
  const id = setInterval(tick, 1000);
  return () => clearInterval(id);
}, [nextDoseTime]);

// [PILL-AI] When a dose just became overdue, schedule the overdue push immediately
useEffect(() => {
  if (!nextDoseTime) return;

  const t = (nextDoseTime instanceof Date ? nextDoseTime : new Date(nextDoseTime)).getTime();
  const now = Date.now();

  // If we just crossed into overdue (within last 2 minutes), run the check now.
  if (t <= now && (now - t) < 2 * 60 * 1000) {
    checkAndHandleOverdueDoses(); // deduped by overdueMap, safe to call
  }
}, [timeRemaining, nextDoseTime]);

// [PILL-AI] If the current nextDoseTime is past, jump to the next scheduled dose
useEffect(() => {
  if (!nextDoseTime) return;

  const t = (nextDoseTime instanceof Date ? nextDoseTime : new Date(nextDoseTime)).getTime();
  const now = Date.now();

  // If it's in the past but within the 30-min window, keep this dose active.
  const withinGrace = t <= now && (now - t) <= 30 * 60 * 1000;
  if (withinGrace) return;

  // If it's older than the 30-min window, advance to the next future dose.
  if (t <= now) {
    const schedule = JSON.parse(localStorage.getItem('doseSchedule') || '[]');
    const next = schedule
      .map(ts => new Date(ts))
      .filter(d => d.getTime() > now)
      .sort((a, b) => a - b)[0];

    if (next) {
      setNextDoseTime(next);
      localStorage.setItem('nextDoseTime', next.toISOString());
    } else {
      setNextDoseTime(null);
      localStorage.removeItem('nextDoseTime');
    }
  }
}, [nextDoseTime, timeRemaining]);

    // 🧠 Restore reminder info from localStorage on load
    useEffect(() => {
        setTimeout(() => {
            const stored = localStorage.getItem("activeReminder");
            if (stored) {
                const { medicine, days, timesPerDay, dailyTimes: storedTimes } = JSON.parse(stored);
                console.log("🔄 Restoring reminder from localStorage:", { medicine, days, timesPerDay, storedTimes });
                setReminderDrug(medicine);
                setDurationDays(days);
                setTimesPerDay(timesPerDay);
                if (storedTimes && Array.isArray(storedTimes)) {
                    setDailyTimes(storedTimes);
                } else {
                    setDailyTimes(Array(timesPerDay).fill(''));
                }
            }
        }, 300);
    }, []);

    // [PILL-AI] Restore nextDoseTime on load (or compute from doseSchedule)
useEffect(() => {
  const saved = localStorage.getItem('nextDoseTime');
  if (saved) {
    setNextDoseTime(new Date(saved)); // keep as Date object
    return;
  }
  const schedule = JSON.parse(localStorage.getItem('doseSchedule') || '[]');
  if (Array.isArray(schedule) && schedule.length) {
    const next = schedule
      .map(ts => new Date(ts))
      .filter(d => d.getTime() > Date.now())
      .sort((a, b) => a - b)[0];
    if (next) setNextDoseTime(next);
  }
}, []);


// REMOVED — patient safety.
// This effect used extractMedicineName(answer), which is a regex for the first
// capitalised word in the answer text. For "Please check with your pharmacist…"
// it returns "Please", and that value became the user's medication reminder
// title, the overdue push notification, and the quiz subject. extractDuration()
// likewise rewrote the course length from any "for 3 days" phrase in the answer,
// changing the progress denominator.
//
// The reminder must only ever be set from an explicit user action, using the
// resolved medicine from med-intent.js — never inferred from answer prose.

    // Reminders live on the phone: top up what the OS has scheduled, open the
    // Track tab when a reminder is tapped, and show an in-app toast when a web
    // reminder fires while the page is open.
    useEffect(() => {
        // Also reschedules My medicines dose times and repeat nudges, then syncs.
        syncHealthReminders();
        registerReminderActions(DOSE_ACTIONS);
        const offTap = onReminderTap(async (tag, actionId) => {
            if ((actionId === 'taken' || actionId === 'snooze') && await handleDoseAction(tag, actionId)) {
                showToast(actionId === 'taken' ? '✅ Dose logged' : '⏰ Snoozed', actionId === 'taken' ? 'Ticked off in My medicines.' : 'We’ll remind you again in 10 minutes.');
                return;
            }
            goToTab('track');
        });
        const onFire = (e) => {
            if (document.visibilityState === 'visible') showToast(e.detail?.title || 'Reminder', e.detail?.body || '');
        };
        window.addEventListener('pillai:reminder', onFire);
        return () => { offTap(); window.removeEventListener('pillai:reminder', onFire); };
    }, []);

// 📡 SW → Page messages (push handled by SW and forwarded via postMessage)
useEffect(() => {
  if (swListenerAttachedRef.current) return; // already attached
  const onSwMessage = (evt) => {
    const msg = evt?.data;
    if (!msg || !msg.type) return;

    console.log('[FG] SW message:', msg);

    if (msg.type === 'REMINDER') {
      const p = msg.payload || {};
      const title = p.title || 'Reminder';
      const body  = p.body  || '';
      if (document.visibilityState === 'visible') {
        console.log('[FG] Showing toast from SW→page');
        showToast(title, body);
      } else {
        console.log('[FG] Skipped toast (tab not visible)');
      }
    
} else if (msg.type === 'REMINDER_CLICK') {
  console.log('[FG] SW notification clicked; tag=', msg.tag);

  // Switch to Track tab (uses your tab animation logic)
  goToTab('track');

  // Scroll to the progress section after the tab renders
  setTimeout(() => {
    const el =
      document.getElementById('progress-section') ||
      document.querySelector('.progress-section');
    el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, 0);
}


  };

  try {
    navigator.serviceWorker?.addEventListener('message', onSwMessage);
    swListenerAttachedRef.current = true;
  } catch (e) {
    console.warn('[PILL-AI] Could not attach SW→page listener:', e);
  }

  return () => {
    try { navigator.serviceWorker?.removeEventListener('message', onSwMessage); } catch {}
    swListenerAttachedRef.current = false;
  };
}, []);

    // Live mirror of the values the recognition callbacks need.
    // The effect below runs once with [] deps, so its handlers close over
    // render-0 state. Previously that meant every voice question was sent with
    // language: 'English' regardless of the picker, and the `activeTab` check
    // never fired. Reading through refs keeps the handlers current without
    // re-creating the SpeechRecognition instance.
    // No dependency array: this re-points the ref after every render, so the
    // handlers below always see the current language, tab, and the current
    // handleVoiceQuery (which is what actually closes over `language` when it
    // builds the request).
    const voiceStateRef = useRef({ language: 'English', activeTab: 'ask', run: null });
    useEffect(() => {
        voiceStateRef.current = { language, activeTab, run: handleVoiceQuery };
    });

    useEffect(() => {
        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

        if (!SpeechRecognition) {
            console.warn("🛑 Speech Recognition not supported in this browser");
            return;
        }

        const recognition = new SpeechRecognition();
        recognition.lang = BCP47[voiceStateRef.current.language] || 'en-US';
        recognition.interimResults = false;
        recognition.maxAlternatives = 1;

        recognition.onstart = () => {
            setIsListening(true);
            stopThinkingBeep();
        };

        recognition.onend = () => {
            setIsListening(false);
        };

        // Previously absent entirely: a denied microphone silently returned the
        // button to "Tap to Ask" with no explanation.
        // TODO(i18n): these strings are English-only, like most of the app
        // outside the 22 translated chrome keys.
        recognition.onerror = (event) => {
            const code = event?.error || 'unknown';
            console.warn('🎙️ Speech recognition error:', code);
            setIsListening(false);
            stopThinkingBeep();

            let message;
            switch (code) {
                case 'not-allowed':
                case 'service-not-allowed':
                    message = 'Pill-AI needs microphone access to hear your question. Allow the microphone for this site in your browser settings, then tap and try again.';
                    break;
                case 'no-speech':
                    message = "I didn't hear anything. Tap the button and speak clearly.";
                    break;
                case 'audio-capture':
                    message = 'No microphone was found. Check that one is connected, or type your question instead.';
                    break;
                case 'network':
                    message = 'Speech recognition needs an internet connection. Check your connection and try again.';
                    break;
                case 'aborted':
                    return; // user cancelled — say nothing
                default:
                    message = 'Sorry, I could not hear that. Please try again, or type your question.';
            }
            setAnswer(message);
        };

        recognition.onresult = (event) => {
            const transcript = event.results[0][0].transcript;
            const { activeTab: tabNow, run } = voiceStateRef.current;

            // start the gentle "thinking" beep immediately
            try { if (tabNow === 'voice') startThinkingBeep(); } catch {}

            // Call through the ref, not the captured render-0 closure.
            (run || handleVoiceQuery)(transcript);
        };

        // Store in window for global access
        window.recognition = recognition;

        return () => {
            try { recognition.abort(); } catch {}
            if (window.recognition === recognition) delete window.recognition;
        };
    }, []);

    useEffect(() => {
        if (window.recognition) {
            try { window.recognition.lang = BCP47[language] || 'en-US'; } catch {}
        }
    }, [language]);

    // ▶️ Run overdue catch-up on load
useEffect(() => {
  checkAndHandleOverdueDoses();
}, []);

// ⏱️ Re-check every minute (tab may be open but sleeping)
useEffect(() => {
  const id = setInterval(() => {
    checkAndHandleOverdueDoses();
  }, 60 * 1000);
  return () => clearInterval(id);
}, []);

// 👀 Also re-check whenever the tab becomes active/visible
useEffect(() => {
  const onVis = () => {
    if (document.visibilityState === 'visible') {
      checkAndHandleOverdueDoses();
    }
  };
  document.addEventListener('visibilitychange', onVis);
  return () => document.removeEventListener('visibilitychange', onVis);
}, []);

const nextDoseMs = nextDoseTime
  ? (nextDoseTime instanceof Date ? nextDoseTime.getTime() : new Date(nextDoseTime).getTime())
  : null;

    return (
        <div className="main-wrapper">
            <div className="app-container">
 <header className="header">
  <img src={logo} alt="Pill-AI Logo" className="logo" />
  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
    <div className="language-selector">
      <label htmlFor="language" style={{ fontWeight: "bold", display: "block", marginBottom: "4px" }}>
        🌐 {t('languageLabel')}
      </label>
      <select id="language" value={language} onChange={(e) => setLanguage(e.target.value)}>
        <option value="English">English</option>
        <option value="Te Reo Māori">Te Reo Māori</option>
        <option value="Samoan">Samoan</option>
        <option value="Mandarin">Mandarin</option>
      </select>
    </div>

    <TextSizeButton />

    {/* 👉 Install entry point in the header */}
    <InstallAppButton />
  </div>
</header>
<IosInstallHint />
{showWelcome && (
  <Welcome
    language={language}
    setLanguage={setLanguage}
    onDone={(where) => { setShowWelcome(false); goToTab(where); }}
  />
)}

        {/* 🔔 In‑app toast (appears when the page is visible) */}
        {toast && (
        <div
            role="status"
            aria-live="polite"
            style={{
            position: 'fixed',
            left: '50%',
            top: '12px',
            transform: 'translateX(-50%)',
            minWidth: '260px',
            maxWidth: '90vw',
            padding: '12px 14px',
            borderRadius: '10px',
            background: 'rgba(0,0,0,0.85)',
            color: 'white',
            boxShadow: '0 6px 18px rgba(0,0,0,0.25)',
            opacity: toastVisible ? 1 : 0,
            transition: 'opacity 200ms ease',
            zIndex: 9999
            }}
        >
            <div style={{ fontWeight: 700, marginBottom: 4 }}>
            {toast.title || 'Reminder'}
            </div>
            <div style={{ fontSize: 14 }}>
            {toast.body || ''}
            </div>
        </div>
        )}

                <div className="tab-bar">
                     <button className={activeTab === 'ask' ? 'tab active' : 'tab'} onClick={() => goToTab('ask')}>💬 {t('tabChat')}</button>
                        <button className={activeTab === 'track' ? 'tab active' : 'tab'} onClick={() => goToTab('track')}>💊 {t('tabTrack')}</button>
                        <button className={activeTab === 'voice' ? 'tab active' : 'tab'} onClick={() => goToTab('voice')}>🎙️ {t('tabVoice')}</button>
                        <button className={activeTab === 'learn' ? 'tab active' : 'tab'} onClick={() => goToTab('learn')}>📘 {t('tabLearn')}</button>
                        <button className={activeTab === 'earn' ? 'tab active' : 'tab'} onClick={() => goToTab('earn')}>🏆 {t('tabEarn')}</button>
                        <button className={activeTab === 'support' ? 'tab active' : 'tab'} onClick={() => goToTab('support')}>🤝 {t('tabSupport')}</button>
                </div>
            
            <div className="card-viewport">
            <div {...handlers} className={`swipe-wrapper slide-${slideDir}`} key={activeTab}>
                {/* keep ALL your existing tab conditionals here */}
            {activeTab === 'ask' && (
                
<form
  className="card ask-card"
  onSubmit={submitQuestionStreaming}
>

                    <h2 className="card-title">💬 {t('medicinesChat')}</h2>

                    <div className="form-group">
  <textarea
    ref={questionRef}
    className="question-input question-textarea"
    placeholder={t('askPlaceholder')}
    value={question}
    onChange={(e) => setQuestion(e.target.value)}
    rows={1}
    aria-label="Ask a medication question"
    lang={LANG_TAG[language] || 'en-NZ'}
    onInput={(e) => autosizeTextarea(e.currentTarget)}
    onKeyDown={(e) => {
      // Enter = new line; Ctrl/Cmd+Enter = submit
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        submitQuestionStreaming(e);
      }
    }}
  />
</div>

{language !== 'English' && (
  <p className="ask-language-hint" lang={LANG_TAG[language]}>{chatStrings(language)('askInEnglishHint')}</p>
)}

{!reply && !loading && !question.trim() && (
  <div className="suggest-chips" role="group" aria-label={chatStrings(language)('suggestLabel')}>
    <span className="suggest-label">{chatStrings(language)('suggestLabel')}:</span>
    {SUGGESTED_STARTS.map(([intent, stem]) => (
      <button
        key={intent}
        type="button"
        className="reply-option"
        onClick={() => {
          setQuestion(stem);
          requestAnimationFrame(() => {
            const el = questionRef.current;
            if (el) { el.focus(); el.setSelectionRange(stem.length, stem.length); autosizeTextarea(el); }
          });
        }}
      >{chatStrings(language).intent(intent)}</button>
    ))}
  </div>
)}

<button className="send-button" type="submit" disabled={loading}>
  {loading ? t('thinking') : t('send')}
</button>

{loading && (
  <button
    type="button"
    className="cancel-button small"
    onClick={() => {
      try { chatAbortRef.current?.abort(); } catch {}
    }}
    style={{ marginLeft: 8 }}
  >
    ⛔ {t('stop')}
  </button>
)}

<ChatReply reply={reply} onOption={handleReplyOption} disabled={loading} language={language} />


                </form>
                )}
                {activeTab === 'track' && (
                <div className="card track-card">
                {showReminderForm && (
                    <div className="reminder-form">
                        <h3>⏰ Set a Medication Reminder</h3>

                        <ScanLabel onConfirm={(label) => {
                            // Fill the form from the checked label. Reminder times
                            // still come from the user.
                            setReminderDrug(label.medicine);
                            if (label.timesPerDay >= 1 && label.timesPerDay <= 4 && Number.isInteger(label.timesPerDay)) {
                                setTimesPerDay(label.timesPerDay);
                                setDailyTimes(Array(label.timesPerDay).fill(''));
                            }
                            if (label.daysOfSupply != null) {
                                if (label.daysOfSupply > 20 || (label.repeats ?? 0) > 0) setIsLongTerm(true);
                                else if (label.daysOfSupply >= 1) { setIsLongTerm(false); setDurationDays(label.daysOfSupply); }
                            }
                        }} />

                        <div className="form-group">
                            <label>💊 Medicine Name:</label>
                            <input
                                type="text"
                                placeholder="e.g. Amoxicillin"
                                value={reminderDrug}
                                onChange={(e) => setReminderDrug(e.target.value)}
                            />
                        </div>

                        <div className="form-group">
  <label className="inline-check one-line">
    <input
      type="checkbox"
      checked={isLongTerm}
      onChange={() => setIsLongTerm(!isLongTerm)}
    />
    <span className="check-label">
      <span className="check-emoji" aria-hidden="true">📆</span>
      Long Term 
    </span>
  </label>
</div>

                        {!isLongTerm && (
                            <div className="form-group">
                                <label>📅 Duration (days):</label>
                                <input
                                    type="number"
                                    min="1"
                                    max="20"
                                    value={durationDays}
                                    onChange={(e) => setDurationDays(Number(e.target.value))}
                                />
                            </div>
                        )}

                        <div className="form-group">
                            <label>🔁 Times per Day:</label>
                            <select
                                value={timesPerDay}
                                onChange={(e) => {
                                    const newTimes = parseInt(e.target.value);
                                    setTimesPerDay(newTimes);
                                    setDailyTimes(Array(newTimes).fill(''));
                                }}
                            >
                                {[1, 2, 3, 4].map((num) => (
                                    <option key={num} value={num}>{num}</option>
                                ))}
                            </select>
                        </div>

                        {dailyTimes.map((time, idx) => (
                            <div className="form-group" key={idx}>
                                <label>🕒 Time {idx + 1}:</label>
                                <input
                                    type="time"
                                    value={time}
                                    onChange={(e) => {
                                        const updated = [...dailyTimes];
                                        updated[idx] = e.target.value;
                                        setDailyTimes(updated);
                                    }}
                                />
                            </div>
                        ))}

                        <button
                            className="send-button"
                            onClick={async () => {
                                console.log("💾 Saving reminder:", {
                                    reminderDrug,
                                    isLongTerm,
                                    durationDays: isLongTerm ? 'Long Term' : durationDays,
                                    timesPerDay,
                                    dailyTimes,
                                });

                                // 🧠 Save reminder info locally for progress tracking
                                const reminderInfo = {
                                    medicine: reminderDrug,
                                    days: isLongTerm ? 30 : durationDays,
                                    timesPerDay: timesPerDay
                                };
                                localStorage.setItem("activeReminder", JSON.stringify({
                                    ...reminderInfo,
                                    dailyTimes
                                }));
                                addMyMed(reminderDrug); // the Learn quiz asks about the patient's own medicines

                                // 🧹 Reset medsTaken progress
                                setMedsTaken(0);
                                setIsCourseComplete(false); // 🔄 Reset progress bar visibility for new reminder
                                localStorage.removeItem("medsTaken");

                                const allowed = await ensureReminderPermission();
                                if (!allowed) {
                                    alert("Your progress is saved, but reminders are switched off. Allow notifications for Pill-AI in your phone's settings to get reminders.");
                                }

                                // A new reminder replaces the old one (My medicines reminders are kept).
                                await cancelRemindersByPrefix('dose:');


                                const now = new Date();
                                const daysToSchedule = isLongTerm ? 30 : durationDays;

                                const remindersToSchedule = [];
                                const mainReminders = [];
                                try {
                                    for (let dayOffset = 0; dayOffset < daysToSchedule; dayOffset++) {
                                        for (const time of dailyTimes) {
                                            if (!time) continue;
                                            const [hour, minute] = time.split(":").map(Number);
                                            const scheduled = new Date(now);
                                            scheduled.setDate(scheduled.getDate() + dayOffset);
                                            scheduled.setHours(hour, minute, 0, 0);
                                        
    if (scheduled > now) {
  const mainISO = scheduled.toISOString(); // 👈 capture main ISO once

  // MAIN reminder
const main = {
  title: `🕒 Pill Reminder: ${reminderDrug}`,
  body: `Take ${reminderDrug} at ${time}`,
  sendAt: mainISO,
  tag: `dose:${mainISO}:t0`
};
remindersToSchedule.push(main);
mainReminders.push(main);

  // NUDGE if the dose isn't marked taken (cancelled by Meds Taken)
remindersToSchedule.push({
  title: buildNudgeTitle(reminderDrug),
  body: buildNudgeBody(reminderDrug),
  sendAt: new Date(scheduled.getTime() + NUDGE_MS).toISOString(),
  tag: `dose:${mainISO}:n2`
});
}
    }
  }                                      
                                   // POST ALL reminders (main + nudge) via helper
  for (const r of remindersToSchedule) {
      await scheduleReminder(r);
  }
  await syncReminders();

  // 🧠 Store ONLY main dose times for the app's logic
  const doseTimestamps = mainReminders.map(r => r.sendAt);
  localStorage.setItem("doseSchedule", JSON.stringify(doseTimestamps));

  // ⏱️ [PILL-AI] Set initial next dose for the countdown
try {
  const upcoming = doseTimestamps
    .map(ts => new Date(ts))
    .filter(d => d.getTime() > Date.now())
    .sort((a, b) => a - b)[0] || null;

  if (upcoming) {
    setNextDoseTime(upcoming);              // keep as Date object
    setTimeRemaining('');                   // will be recalculated by the countdown effect
    localStorage.setItem('nextDoseTime', upcoming.toISOString());
  } else {
    setNextDoseTime(null);
    localStorage.removeItem('nextDoseTime');
  }
} catch (e) {
  console.warn('[PILL-AI] Could not initialize nextDoseTime:', e);
}


  console.log("🧠 Stored dose timestamps (main only):", doseTimestamps);

  alert(allowed
    ? `✅ ${mainReminders.length} reminders set for ${reminderDrug}` +
      (isNativeApp() ? '' : '. On the web, reminders only appear while Pill-AI is open. Install the Pill-AI app to get them when it is closed.')
    : `✅ ${mainReminders.length} doses saved for ${reminderDrug} (reminders off)`);
  setShowReminderForm(false);
} catch (err) {
  console.error("❌ Reminder scheduling error:", err);
  alert("❌ Error while saving reminder");
}


                                setShowReminderForm(false); // ✅ Add this line here

                            }}
                        >
                            Save Reminder
                        </button>

                        <p className="warning">
                            ⚠️ <strong>Pill-AI is a prototype for testing purposes only and MUST NOT be relied upon for health advice.</strong>
                            Please contact your doctor or pharmacist if you have any questions about your health or medications.
                        </p>
                    </div>
                )}

                {/* ✅ Progress Tracking UI */}
                <div id="progress-section" className="progress-section">
                    <h3> {t('trackYourMedication')}</h3>

                    {!showReminderForm && (
                        <button
                            className="send-button"
                            onClick={() => {
                                // ✅ Clear previous values
                                setReminderDrug('');
                                setIsLongTerm(false);
                                setDurationDays(7);
                                setTimesPerDay(1);
                                setDailyTimes(['']);
                                setShowReminderForm(true); // Show the form
                            }}
                            style={{ marginBottom: '10px' }}
                        >
                            {t('setReminder')}
                        </button>
                    )}

                    {hasReminder && !isCourseComplete && (
                        <>
                            <progress max="100" value={((medsTaken || 0) / ((durationDays || 1) * (timesPerDay || 1))) * 100}></progress>
                            <p>{Math.floor((medsTaken / (durationDays * timesPerDay)) * 100)}% of your meds journey completed</p>
                        </>
                    )}

                    {isDoseWindowOpen() ? (
                        <div>
                            <button
                                className="send-button"
                                onClick={async () => {
                                    if (isCourseComplete || !nextDoseTime) return;

// Cancel this dose's reminder and its overdue nudge (both tagged dose:<ISO>:*)
try {
  await cancelReminder({ timestamp: nextDoseTime.toISOString() });
  await syncReminders();
} catch (err) {
  console.error("❌ Failed to cancel this dose's reminders:", err);
}

                                    const takenList = [...takenTimestamps, nextDoseTime.toISOString()];
                                    const updated = medsTaken + 1;
                                    const total = durationDays * timesPerDay;

                                    setTakenTimestamps(takenList);
                                    setMedsTaken(updated);
                                    localStorage.setItem("medsTaken", updated);
                                    localStorage.setItem("takenTimestamps", JSON.stringify(takenList));

                                    // 💾 Remove current dose from doseSchedule
                                    const schedule = JSON.parse(localStorage.getItem("doseSchedule")) || [];
                                    const updatedSchedule = schedule.filter(ts => ts !== nextDoseTime.toISOString());
                                    localStorage.setItem("doseSchedule", JSON.stringify(updatedSchedule));

                                    // 📅 My medicines: log the dose for streaks, the calendar and the refill count
                                    try {
                                      const active = JSON.parse(localStorage.getItem('activeReminder') || '{}');
                                      logDoseByName(active.medicine || reminderDrug, active.timesPerDay || timesPerDay, new Date());
                                      window.dispatchEvent(new Event('pillai:health'));
                                    } catch (err) {
                                      console.warn('Dose log failed:', err);
                                    }

                                    // 🏆 XP: on-time dose, then full day and streak milestones
                                    try {
                                      const todayKey = dayKey();
                                      const remainingToday = updatedSchedule
                                        .filter(ts => dayKey(new Date(ts)) === todayKey).length;
                                      recordDoseTaken(nextDoseTime.toISOString(), remainingToday);
                                    } catch (err) {
                                      console.warn('XP award failed:', err);
                                    }

                                    // ⏭️ Set nextDoseTime to next future dose
                                    const now = new Date().getTime();
                                    const next = updatedSchedule
                                        .map(ts => new Date(ts))
                                        .sort((a, b) => a - b)
                                        .find(d => d.getTime() > now);

                                    if (next) {
  setNextDoseTime(next);
  localStorage.setItem('nextDoseTime', next.toISOString());
} else {
  setNextDoseTime(null);
  localStorage.removeItem('nextDoseTime');
}

                                    // ✅ Check if course is done
                                    if (updated >= total) {
                                        setIsCourseComplete(true);
                                    }
                                }}
                            >
                                ✅ {t('medsTaken')}
                            </button>

                            {/* 🔒 Reset button removed for production
<button
    className="cancel-button"
    onClick={() => {
        if (window.confirm("Reset your progress?")) {
            setMedsTaken(0);
            setTakenTimestamps([]);
            localStorage.setItem("medsTaken", 0);
            localStorage.setItem("takenTimestamps", JSON.stringify([]));
        }
    }}
>
    🔁 Reset Progress (Testing Only)
</button>
*/}
                        </div>
                    ) : (
<div>
{nextDoseMs === null ? (
  <p>⏳ {t('nextDoseNotSet')}</p>
) : nextDoseMs < Date.now() ? (
<p>⏰ {t('overdue', Math.max(0, Math.floor((Date.now() - nextDoseMs) / 60000)))}</p>
) : (
<p>⏳ {t('nextDoseIn', timeRemaining)}</p>
)}

  <button
    className="cancel-button small"
    onClick={async () => {
      try {
        await cancelRemindersByPrefix('dose:'); // keeps My medicines reminders

        localStorage.removeItem("activeReminder");
        localStorage.removeItem("doseSchedule");
        localStorage.removeItem("takenTimestamps");
        localStorage.removeItem("medsTaken");

        setShowReminderForm(false);
        setReminderDrug("");
        setIsLongTerm(false);
        setDurationDays(7);
        setTimesPerDay(1);
        setDailyTimes([""]);
        setMedsTaken(0);
        setTakenTimestamps([]);
        setIsCourseComplete(false);
        setNextDoseTime(null);
        setTimeRemaining("");

        alert("🗑️ All reminders cancelled");
      } catch (err) {
        console.error("❌ Error cancelling reminders:", err);
        alert("❌ Failed to cancel reminders");
      }
    }}
  >
    🗑️ {t('cancelReminders')}
  </button>
</div>

                    )}
                </div>
               
                
                {isCourseComplete && (
                    <div className="progress-section">
                        <h3>🎉 {t('greatJob')}</h3>
                        <p>{t('completedAll')}</p>
                    </div>
                )}

                <MyMedsPanel />
                  </div>
                )}
                {activeTab === 'track' && <MyMedsCard refreshKey={reminderDrug} />}

                {activeTab === 'voice' && (
                <div className="card voice-card">
                    <h3>🎙️ {t('voiceAssistant')}</h3>

                    <div className="mic-row">
<button
  className="mic-button"
  onClick={() => {
    if (window.recognition) {
      window.recognition.start();
    } else {
      alert("🎤 Voice recognition not supported in this browser.");
    }
  }}
  aria-label="Start listening"
  aria-busy={(isListening || loading) ? 'true' : 'false'}
  disabled={isListening || loading}                        // ⛔ prevent re-triggers
>
  🔊🎤 {isListening ? t('listening') : (loading ? t('thinking') : t('tapToAsk'))}
</button>

             <button
  className="mic-button stop"
  onClick={() => {
    try { window.recognition?.stop(); } catch {}
    try { window.speechSynthesis?.cancel(); } catch {}
    try { chatAbortRef.current?.abort(); } catch {}        // ⬅️ stop answer stream
    stopThinkingBeep();                                    // ⬅️ stop the beep now
  }}
  aria-label="Stop listening"
>
  ⛔ {t('stop')}
</button>      
                    </div>
                </div>
                )}

                {activeTab === 'learn' && (
                <div className="card learn-card">
                    <LearnCard
                    hasReminder={hasReminder}
                    reminderDrug={reminderDrug}
                    setActiveTab={setActiveTab}
                    />
                </div>
                )}


                {activeTab === 'earn' && <EarnCard />}

 {activeTab === 'support' && (
  <div className="card support-card">
    <h3>🤝 Cheer</h3>

    <CheerTab initialCode={cheerJoinCode} />
  </div>
)}

 </div> {/* closes swipe-wrapper */}
        </div> {/* closes card-viewport */}
        {/* === Footer: modal links === */}

<footer className="app-footer">
  <button
    type="button"                                 // 👈 prevent implicit submit
    className="footer-btn"
    onClick={() => openModalAndSetHash('instructions')}
    aria-label="How to use Pill-AI"
    title="How to use Pill-AI"
  >
    📖 {t('howto')}
  </button>

  <button
    type="button"                                 // 👈 prevent implicit submit
    className="footer-btn"
    onClick={() => openModalAndSetHash('privacy')}
    aria-label="Privacy policy"
    title="Privacy policy"
  >
    🛡️ {t('privacy')}
  </button>

  <button
    type="button"                                 // 👈 prevent implicit submit
    className="footer-btn"
    onClick={() => openModalAndSetHash('faq')}
    aria-label="Frequently Asked Questions"
    title="Frequently Asked Questions"
  >
    ❓ {t('faq')}
  </button>
</footer>

{/* === Modals === */}
<HowToPillAI
  isOpen={openModal === 'instructions'}
  onClose={() => closeModalAndClearHash()}
  language={language}
/>

<PrivacyPolicy
  isOpen={openModal === 'privacy'}
  onClose={() => closeModalAndClearHash()}
  language={language}
/>

<FAQ
  isOpen={openModal === 'faq'}
  onClose={() => closeModalAndClearHash()}
  language={language}
/>


      </div> {/* closes app-container */}
    </div>
    );
  }
export default App;