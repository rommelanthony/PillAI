// Translated screens: every language has every string, placeholders and
// phone numbers survive, and unknown languages fall back to English.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync } from 'node:fs';
import { UI_LANGS, makeStrings, currentLanguage } from '../src/i18n/lang.js';

// Each screen's pack file is added by its own feature branch.
const files = readdirSync(new URL('../src/i18n/', import.meta.url))
  .filter((f) => ['health.js', 'scan.js', 'checker.js'].includes(f));
const screens = [];
for (const f of files) {
  const mod = await import(`../src/i18n/${f}`);
  const packs = Object.entries(mod).find(([k]) => k.endsWith('_PACKS'))[1];
  const safety = Object.entries(mod).find(([k]) => k.endsWith('_SAFETY_KEYS'))?.[1] || [];
  screens.push({ f, packs, safety });
}

const sample = (v) => (typeof v === 'function' ? v(...Array(v.length).fill(3).map((n, i) => (i === 1 ? 'Panadol' : n))) : v);

test('at least one screen pack is present', () => {
  assert.ok(screens.length > 0);
});

for (const { f, packs, safety } of screens) {
  test(`${f}: every language has every key, with the same shape`, () => {
    const en = packs.English;
    for (const lang of UI_LANGS) {
      const pack = packs[lang];
      assert.ok(pack, `${f} has ${lang}`);
      for (const [k, v] of Object.entries(en)) {
        const p = pack[k];
        assert.notEqual(p, undefined, `${f} ${lang} is missing ${k}`);
        assert.equal(typeof p, typeof v, `${f} ${lang}.${k} type`);
        if (typeof v === 'function') assert.equal(p.length, v.length, `${f} ${lang}.${k} takes the same arguments`);
        if (Array.isArray(v)) assert.equal(p.length, v.length, `${f} ${lang}.${k} length`);
        if (v && typeof v === 'object' && !Array.isArray(v)) {
          for (const sub of Object.keys(v)) assert.ok(p[sub], `${f} ${lang}.${k}.${sub}`);
        }
        if (typeof v === 'string' && v.length) assert.ok(p.length > 0, `${f} ${lang}.${k} is empty`);
      }
    }
  });

  test(`${f}: phone numbers and names survive translation`, () => {
    const en = packs.English;
    for (const lang of UI_LANGS) {
      for (const [k, v] of Object.entries(en)) {
        const a = String(sample(v));
        const b = String(sample(packs[lang][k]));
        for (const keep of ['111', '0800 611 116', 'Pill-AI', 'Panadol', 'Medsafe', 'Pharmac']) {
          const word = new RegExp(`(^|[^A-Za-z])${keep.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![A-Za-z])`);
          if (word.test(a)) assert.ok(b.includes(keep), `${f} ${lang}.${k} keeps "${keep}"`);
        }
      }
    }
  });

  test(`${f}: safety lines come back in the language and in English`, () => {
    const get = makeStrings(packs);
    for (const k of safety) {
      assert.deepEqual(get('English').both(k), [packs.English[k]]);
      for (const lang of UI_LANGS.filter((l) => l !== 'English')) {
        const parts = get(lang).both(k);
        assert.equal(parts.length, 2, `${f} ${lang}.${k}`);
        assert.equal(parts[1], typeof packs.English[k] === 'function' ? packs.English[k]() : packs.English[k]);
      }
    }
  });

  test(`${f}: an unknown language falls back to English`, () => {
    const get = makeStrings(packs)('Klingon');
    assert.equal(get.isEnglish, true);
    assert.equal(get.tag, 'en-NZ');
  });
}

test('with no saved language (or no localStorage) the UI is English', () => {
  assert.equal(currentLanguage(), 'English');
});
