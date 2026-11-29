import AsyncStorage from '@react-native-async-storage/async-storage';

import type { Difficulty } from '../api/types';

/** Non-secret preferences, like UserDefaults in the Swift app. Tokens live in SecureStore instead. */
export interface Prefs {
  onboardingComplete: boolean;
  consentAccepted: boolean;
  useMockServer: boolean;
  serverURL: string;
  difficulty: Difficulty;
  soundEffects: boolean;
  music: boolean;
  language: string | null;
}

export const defaultPrefs: Prefs = {
  onboardingComplete: false,
  consentAccepted: false,
  useMockServer: false,
  serverURL: process.env.EXPO_PUBLIC_API_URL ?? '',
  difficulty: 'hard',
  soundEffects: true,
  music: true,
  language: null,
};

const KEY = 'mobiclues.prefs';

export async function loadPrefs(): Promise<Prefs> {
  try {
    const raw = await AsyncStorage.getItem(KEY);
    if (!raw) return { ...defaultPrefs };
    return { ...defaultPrefs, ...(JSON.parse(raw) as Partial<Prefs>) };
  } catch {
    return { ...defaultPrefs };
  }
}

export async function savePrefs(prefs: Prefs): Promise<void> {
  try {
    await AsyncStorage.setItem(KEY, JSON.stringify(prefs));
  } catch {
    // Preferences are a convenience. Losing a write must not break play.
  }
}

export async function clearPrefs(): Promise<void> {
  await AsyncStorage.removeItem(KEY);
}

