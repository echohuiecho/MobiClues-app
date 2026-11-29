import AsyncStorage from '@react-native-async-storage/async-storage';
import { type ReactNode, useContext } from 'react';
import { Platform } from 'react-native';

import { appAudio } from '../audio/audio';
import { makeTokenStore } from '../auth/tokenStore';
import { setLanguage, type Language } from '../i18n';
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
    this.inventory = new InventoryModel(env);
    this.chat = new ChatModel(env);
    this.trades = new TradesModel(env);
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

  async addAccount() {
    await this.env.addAccount();
    await this.refreshSignedInAccount();
  }

  async useAccount(id: string) {
    await this.env.useAccount(id);
    await this.refreshSignedInAccount();
  }

  private async refreshSignedInAccount() {
    this.play.leaveAccount();
    this.inventory.clear();
    await this.inventory.reload();
    await this.trades.reload();
    await this.chat.reload(null, null, new Set());
    await this.play.restoreActiveSession();
  }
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
  setLanguage((prefs.language as Language | null) ?? null);
  appAudio.configure(prefs.soundEffects, prefs.music);
  const outbox = await Outbox.open(Platform.OS === 'web' ? new KeyValueStateFile(AsyncStorage) : new DeviceStateFile());
  const env = new AppEnvironment(launchConfiguration(), makeTokenStore(), outbox, prefs);
  const app = new AppModel(env);
  app.play.refreshOutbox();
  if (env.effectiveMock) {
    await env.authenticate();
  } else if (env.prefs.serverURL) {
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
