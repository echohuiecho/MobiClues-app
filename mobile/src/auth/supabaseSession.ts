import 'react-native-url-polyfill/auto';

import { createClient, type SupabaseClient } from '@supabase/supabase-js';
import * as SecureStore from 'expo-secure-store';
import { AppState, Platform } from 'react-native';

import { type AuthSession, SignInError, type SupabaseConfig } from './session';

const CHUNK = 1800;
const OPTIONS: SecureStore.SecureStoreOptions = {
  keychainService: 'app.mobiclues.auth',
  keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK,
};

/**
 * Keychain / Keystore storage for the Supabase session. SecureStore warns above ~2 KB per value
 * and a session (access + refresh token + user) can be larger, so values are split into chunks.
 */
const chunkedSecureStore = {
  async getItem(key: string): Promise<string | null> {
    const count = await SecureStore.getItemAsync(`${key}.n`, OPTIONS);
    if (count === null) return null;
    const parts: string[] = [];
    for (let i = 0; i < Number(count); i += 1) {
      const part = await SecureStore.getItemAsync(`${key}.${i}`, OPTIONS);
      if (part === null) return null;
      parts.push(part);
    }
    return parts.join('');
  },
  async setItem(key: string, value: string): Promise<void> {
    await chunkedSecureStore.removeItem(key);
    const count = Math.ceil(value.length / CHUNK);
    for (let i = 0; i < count; i += 1) {
      await SecureStore.setItemAsync(`${key}.${i}`, value.slice(i * CHUNK, (i + 1) * CHUNK), OPTIONS);
    }
    await SecureStore.setItemAsync(`${key}.n`, String(count), OPTIONS);
  },
  async removeItem(key: string): Promise<void> {
    const count = await SecureStore.getItemAsync(`${key}.n`, OPTIONS);
    if (count !== null) {
      for (let i = 0; i < Number(count); i += 1) {
        await SecureStore.deleteItemAsync(`${key}.${i}`, OPTIONS);
      }
    }
    await SecureStore.deleteItemAsync(`${key}.n`, OPTIONS);
  },
};

function friendlyError(message: string): string {
  const text = message.toLowerCase();
  if (text.includes('invalid login credentials')) return 'That email or password is not recognised.';
  if (text.includes('email not confirmed')) return 'This account has not been confirmed yet. Ask an admin.';
  if (text.includes('network') || text.includes('fetch')) return 'Supabase could not be reached. Check the connection.';
  return message;
}

/** Supabase Auth with the project's public anon key. The service-role key never ships in the app. */
export class SupabaseSession implements AuthSession {
  readonly client: SupabaseClient;

  constructor(config: SupabaseConfig) {
    this.client = createClient(config.url, config.anonKey, {
      auth: {
        storage: Platform.OS === 'web' ? undefined : chunkedSecureStore,
        autoRefreshToken: true,
        persistSession: true,
        detectSessionInUrl: false,
      },
    });
    // Refresh tokens only while the app is in front, as Supabase recommends for React Native.
    if (Platform.OS !== 'web') {
      AppState.addEventListener('change', (state) => {
        if (state === 'active') void this.client.auth.startAutoRefresh();
        else void this.client.auth.stopAutoRefresh();
      });
    }
  }

  async token(): Promise<string | null> {
    const { data } = await this.client.auth.getSession();
    return data.session?.access_token ?? null;
  }

  async signIn(email: string, password: string): Promise<void> {
    const { error } = await this.client.auth.signInWithPassword({ email: email.trim(), password });
    if (error) throw new SignInError(friendlyError(error.message));
  }

  async signOut(): Promise<void> {
    // Local sign-out: forget this phone's session even if the network is down.
    await this.client.auth.signOut({ scope: 'local' });
  }

  onChange(listener: (token: string | null) => void): () => void {
    const { data } = this.client.auth.onAuthStateChange((_event, session) => {
      listener(session?.access_token ?? null);
    });
    return () => data.subscription.unsubscribe();
  }
}
