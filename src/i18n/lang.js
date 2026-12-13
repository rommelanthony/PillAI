// Shared plumbing for translated screens (My medicines, label scanning, the
// medicine checker). Pure JS, no React, so tests can import it.
//
// The chosen language is the one the chat toggle saves ("pillai.language").
// App fires the window event "pillai:language" when it changes.
//
// REVIEW STATUS: every non-English string built with makeStrings() is a first
// draft that a native speaker has not checked yet. See docs/chat-language.md.

export const UI_LANGS = ['English', 'Te Reo Māori', 'Samoan', 'Mandarin'];
export const UI_LANG_TAG = { English: 'en-NZ', 'Te Reo Māori': 'mi', Samoan: 'sm', Mandarin: 'zh-Hans' };
export const LANG_STORAGE_KEY = 'pillai.language';
export const LANG_EVENT = 'pillai:language';

/** The language saved on this phone, or English. */
export function currentLanguage() {
  try {
    const saved = localStorage.getItem(LANG_STORAGE_KEY);
    return UI_LANGS.includes(saved) ? saved : 'English';
  } catch {
    return 'English';
  }
}

/**
 * Build a lookup from { English: {...}, 'Te Reo Māori': {...}, ... }.
 * s(key, ...args) gives the string in `language`, falling back to English.
 * s.en(key, ...args) always gives English (for safety lines shown twice).
 * s.both(key, ...args) gives [translated, english] or [english] for English.
 */
export function makeStrings(packs) {
  const en = packs.English;
  return (language) => {
    const pack = packs[language] || en;
    const resolve = (p, key, args) => {
      const v = p[key] ?? en[key];
      return typeof v === 'function' ? v(...args) : v;
    };
    const s = (key, ...args) => resolve(pack, key, args);
    s.en = (key, ...args) => resolve(en, key, args);
    s.isEnglish = pack === en;
    s.both = (key, ...args) => (s.isEnglish ? [s.en(key, ...args)] : [s(key, ...args), s.en(key, ...args)]);
    s.tag = UI_LANG_TAG[language] || 'en-NZ';
    // Intl may not know mi or sm; fall back to NZ English date formats.
    s.locales = [s.tag, 'en-NZ'];
    return s;
  };
}
