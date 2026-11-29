#!/usr/bin/env node
// Converts the Swift app's Localizable.xcstrings into i18next JSON files.
// Usage: node scripts/convert-xcstrings.mjs <path/to/Localizable.xcstrings>
// Keys stay as the English source text. Format specifiers (%@, %lld, %1$@, %.1f) become {{0}}, {{1}}, ...
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const source = process.argv[2] ?? join(here, '..', '..', '..', 'MobiClues', 'MobiClues', 'ios', 'MobiClues', 'Localizable.xcstrings');
const outDir = join(here, '..', 'src', 'i18n', 'locales');

const SPEC = /%(?:(\d+)\$)?(?:\.\d+)?(?:lld|ld|d|@|f|lf|u|llu)/g;

function convert(text) {
  let next = 0;
  return text.replace(SPEC, (_m, position) => {
    const index = position ? Number(position) - 1 : next;
    next += 1;
    return `{{${index}}}`;
  });
}

const catalog = JSON.parse(readFileSync(source, 'utf8'));
const languages = new Set([catalog.sourceLanguage ?? 'en']);
for (const entry of Object.values(catalog.strings)) {
  for (const lang of Object.keys(entry.localizations ?? {})) languages.add(lang);
}

const tables = Object.fromEntries([...languages].map((lang) => [lang, {}]));
for (const [rawKey, entry] of Object.entries(catalog.strings)) {
  if (!rawKey.trim()) continue;
  const key = convert(rawKey);
  for (const lang of languages) {
    const unit = entry.localizations?.[lang]?.stringUnit;
    if (unit?.value) {
      tables[lang][key] = convert(unit.value);
    } else if (lang === catalog.sourceLanguage) {
      tables[lang][key] = key;
    }
  }
}

mkdirSync(outDir, { recursive: true });
for (const [lang, table] of Object.entries(tables)) {
  const sorted = Object.fromEntries(Object.entries(table).sort(([a], [b]) => a.localeCompare(b)));
  writeFileSync(join(outDir, `${lang}.json`), `${JSON.stringify(sorted, null, 2)}\n`);
  console.log(`${lang}: ${Object.keys(sorted).length} strings`);
}
