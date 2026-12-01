import AsyncStorage from '@react-native-async-storage/async-storage';

import { i18n, setLanguage } from '../i18n';
import { loadPrefs } from '../storage/prefs';

jest.mock('@react-native-async-storage/async-storage', () => ({
  getItem: jest.fn(),
}));
jest.mock('expo-localization', () => ({
  getLocales: () => [{ languageTag: 'zh-HK' }],
}));

it('opens in English on a Chinese-language device when no preference has been saved', async () => {
  expect(i18n.language).toBe('en');
  for (const saved of [null, '{}']) {
    jest.mocked(AsyncStorage.getItem).mockResolvedValueOnce(saved);
    const prefs = await loadPrefs();
    expect(prefs.language).toBe('en');
    setLanguage(prefs.language);
    expect(i18n.language).toBe('en');
  }
});

it.each([null, 'zh-Hant', 'en'] as const)('restores the saved language choice %s', async language => {
  jest.mocked(AsyncStorage.getItem).mockResolvedValueOnce(JSON.stringify({ language }));
  const prefs = await loadPrefs();
  expect(prefs.language).toBe(language);
  setLanguage(prefs.language);
  expect(i18n.language).toBe(language ?? 'zh-Hant');
});
