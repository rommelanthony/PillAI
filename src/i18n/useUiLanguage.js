// The UI language, kept in step with the chat language toggle.
import { useEffect, useState } from 'react';
import { currentLanguage, LANG_EVENT, LANG_STORAGE_KEY } from './lang.js';

/** The UI language, kept in step with the chat language toggle. */
export function useUiLanguage() {
  const [lang, setLang] = useState(currentLanguage);
  useEffect(() => {
    const update = () => setLang(currentLanguage());
    const onStorage = (e) => { if (!e.key || e.key === LANG_STORAGE_KEY) update(); };
    window.addEventListener(LANG_EVENT, update);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener(LANG_EVENT, update);
      window.removeEventListener('storage', onStorage);
    };
  }, []);
  return lang;
}
