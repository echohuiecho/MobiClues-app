import AsyncStorage from '@react-native-async-storage/async-storage';
import { type ReactNode, useContext } from 'react';
import { Platform } from 'react-native';

import { appAudio } from '../audio/audio';
import { type AuthSession, supabaseConfig } from '../auth/session';
import { setLanguage } from '../i18n';
import { DeviceStateFile } from '../storage/deviceFiles';
import { KeyValueStateFile, Outbox } from '../storage/outbox';
import { loadPrefs } from '../storage/prefs';
import { ChatModel } from './chat';
import { AppContext } from './context';
import { AppEnvironment, type LaunchConfiguration } from './environment';
import { InventoryModel } from './inventory';
import { PlayModel } from './play';
import { TradesModel } from './trades';

/** Wires the feature models together. Ports AppModel.swift. */
export class AppModel {
  readonly play: PlayModel;
  readonly inventory: InventoryModel;
  readonly chat: ChatModel;
  readonly trades: TradesModel;

  constructor(readonly env: AppEnvironment) {
    this.play = new PlayModel(env);
    this.inventory = new InventoryModel(env, () => this.play.session?.id);
    this.chat = new ChatModel(env);
    this.trades = new TradesModel(env);
    this.play.onSessionChanged = () => { this.chat.clear(); this.inventory.clear(); };
    this.play.onTurnFinished = () => {
      void this.inventory.reload();
      void this.reloadChat();
    };
    this.play.onFusionRejected = () => this.inventory.clearSelection();
  }

  reloadChat() {
    return this.chat.reload(this.play.session, this.play.sessionStartedAt, this.play.tradeIdsAtStart);
  }

  async signOut() {
    await this.env.signOut();
    this.play.leaveAccount();
    this.inventory.clear();
    this.trades.clear();
    this.chat.clear();
  }

}

/** Supabase Auth from the build's public settings, or null when they're missing (mock-only). */
function makeSession(): AuthSession | null {
  const config = supabaseConfig();
  if (!config) return null;
  // Loaded lazily so tests and mock-only builds never load supabase-js.
  const { SupabaseSession } = require('../auth/supabaseSession') as typeof import('../auth/supabaseSession');
  return new SupabaseSession(config);
}

export function launchConfiguration(): LaunchConfiguration {
  return {
    forceMock: process.env.EXPO_PUBLIC_FORCE_MOCK === '1',
    mockAdmin: process.env.EXPO_PUBLIC_MOCK_ADMIN === '1',
  };
}

/** Builds the app the way MobiCluesApp.boot() does: prefs, keychain, outbox, then a short connect. */
export async function bootApp(): Promise<AppModel> {
  const prefs = await loadPrefs();
  setLanguage(prefs.language);
  appAudio.configure(prefs.soundEffects, prefs.music);
  const outbox = await Outbox.open(Platform.OS === 'web' ? new KeyValueStateFile(AsyncStorage) : new DeviceStateFile());
  const env = new AppEnvironment(launchConfiguration(), makeSession(), outbox, prefs);
  const app = new AppModel(env);
  app.play.refreshOutbox();
  if (!env.effectiveMock && env.prefs.serverURL) {
    // The opening screen waits only a moment. A missing server must not hold it.
    await Promise.race([env.connect(), new Promise((resolve) => setTimeout(resolve, 4000))]);
  }
  return app;
}

export function AppProvider({ app, children }: { app: AppModel; children: ReactNode }) {
  return <AppContext.Provider value={app}>{children}</AppContext.Provider>;
}

export function useApp(): AppModel {
  const app = useContext(AppContext);
  if (!app) throw new Error('useApp must be used inside AppProvider');
  return app;
}
