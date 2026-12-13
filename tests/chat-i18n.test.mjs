// Chat chrome translations: every language has every string, safety lines
// keep the phone numbers, and unknown languages fall back to English.
import test from 'node:test';
import assert from 'node:assert/strict';
import { chatStrings, _packsForTest, CHAT_LANGS, LANG_TAG } from '../src/i18n/chat.js';

const en = _packsForTest.English;

test('every language has every key the English pack has', () => {
  for (const lang of CHAT_LANGS) {
    const pack = _packsForTest[lang];
    assert.ok(pack, lang);
    for (const k of Object.keys(en)) {
      if (lang === 'English') continue;
      assert.ok(pack[k] !== undefined, `${lang} is missing ${k}`);
      if (typeof en[k] === 'string' && k !== 'englishOnlyNote' && k !== 'askInEnglishHint') {
        assert.ok(pack[k].length > 0, `${lang}.${k} is empty`);
      }
    }
    for (const k of Object.keys(en.intents)) assert.ok(pack.intents[k], `${lang} intent ${k}`);
    for (const k of Object.keys(en.forms)) assert.ok(pack.forms[k], `${lang} form ${k}`);
    assert.ok(LANG_TAG[lang], `${lang} has a language tag`);
  }
});

test('safety lines keep 111 and Healthline in every language', () => {
  for (const lang of CHAT_LANGS) {
    const s = chatStrings(lang);
    for (const k of ['disclaimer', 'error']) {
      assert.match(s(k), /111/, `${lang}.${k} has 111`);
      assert.match(s(k), /0800 611 116/, `${lang}.${k} has Healthline`);
    }
    assert.match(s('emergencyLine'), /111/, `${lang}.emergencyLine has 111`);
  }
});

test('non-English languages say the answer is in English', () => {
  for (const lang of CHAT_LANGS.filter((l) => l !== 'English')) {
    const s = chatStrings(lang);
    assert.equal(s.isEnglish, false);
    assert.ok(s('englishOnlyNote').length > 10, lang);
    assert.equal(s.english('disclaimer'), en.disclaimer);
  }
});

test('unknown language falls back to English', () => {
  const s = chatStrings('Klingon');
  assert.equal(s.isEnglish, true);
  assert.equal(s('chooseOne'), 'Choose one');
  assert.equal(s.intent('side_effects'), 'Side effects');
  assert.equal(s.form('nope'), 'nope');
  assert.match(s('checkedOn', '1 May 2026'), /1 May 2026/);
});
