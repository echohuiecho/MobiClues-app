import AsyncStorage from '@react-native-async-storage/async-storage';
import { DEFAULT_LANGUAGE, type Language } from '../i18n';

/** Non-secret preferences, like UserDefaults in the Swift app. Tokens live in SecureStore instead. */
export interface Prefs {
  onboardingComplete: boolean;
  consentAccepted: boolean;
  useMockServer: boolean;
  serverURL: string;
  teachingAnnotationsByAccount: Record<string, boolean>;
  soundEffects: boolean;
  music: boolean;
  language: Language | null;
}

export const defaultPrefs: Prefs = {
  onboardingComplete: false,
  consentAccepted: false,
  useMockServer: false,
  serverURL: process.env.EXPO_PUBLIC_API_URL ?? '',
  teachingAnnotationsByAccount: {},
  soundEffects: true,
  music: true,
  language: DEFAULT_LANGUAGE,
};

const KEY = 'mobiclues.prefs';

export async function loadPrefs(): Promise<Prefs> {
  try {
    const raw = await AsyncStorage.getItem(KEY);
    if (!raw) return { ...defaultPrefs };
    const stored = JSON.parse(raw) as Partial<Prefs> & { difficulty?: unknown };
    delete stored.difficulty;
    return { ...defaultPrefs, ...stored };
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

