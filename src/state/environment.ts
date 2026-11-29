import { randomUUID } from 'expo-crypto';

import type { ApiClient } from '../api/client';
import { validatedServerURL } from '../api/client';
import { LiveApiClient } from '../api/live';
import { MockApiClient } from '../api/mock';
import { describeError } from '../api/problem';
import { RequestLog } from '../api/requestLog';
import type { HealthStatus, ServerMeta, User } from '../api/types';
import { isCompatible } from '../api/types';
import type { TokenStore } from '../auth/tokenStore';
import { t } from '../i18n';
import type { Outbox } from '../storage/outbox';
import type { Prefs } from '../storage/prefs';
import { rememberAccount, savePrefs } from '../storage/prefs';
import { Observable } from './observable';

export interface ConnectionReport {
  health: HealthStatus;
  meta: ServerMeta;
  milliseconds: number;
  compatible: boolean;
}

export interface LaunchConfiguration {
  /** EXPO_PUBLIC_FORCE_MOCK=1 plays against fixtures and hides the live toggle. */
  forceMock: boolean;
  mockAdmin: boolean;
}

export const INVALID_ADDRESS = 'Enter a server address like http://192.168.1.20:8000.';

/** Server choice, sign-in, and stored preferences. Ports AppEnvironment.swift. */
export class AppEnvironment extends Observable {
  readonly log = new RequestLog();
  readonly mock: MockApiClient;
  client: ApiClient;
  user: User | null = null;
  connectionReport: ConnectionReport | null = null;
  lastConnectionError: string | null = null;
  liveClientReady = false;

  constructor(
    readonly launch: LaunchConfiguration,
    readonly tokens: TokenStore,
    readonly outbox: Outbox,
    public prefs: Prefs,
    private readonly persist: (prefs: Prefs) => Promise<void> = savePrefs,
  ) {
    super();
    this.mock = new MockApiClient();
    if (launch.mockAdmin) this.mock.grantAdmin();
    this.client = this.mock;
  }

  get effectiveMock(): boolean {
    return this.launch.forceMock || this.prefs.useMockServer;
  }

  get canReachServer(): boolean {
    return this.effectiveMock || this.liveClientReady;
  }

  /** Why a live action cannot run yet. Mock play stays open. */
  get accessBlock(): string | null {
    if (this.effectiveMock) return null;
    if (!this.liveClientReady) {
      return t('The server is not connected. Open Settings, enter its address, and connect.');
    }
    if (!this.user) return t('Sign in from Profile. An admin creates the name and password.');
    return null;
  }

  private updatePrefs(patch: Partial<Prefs>) {
    this.prefs = { ...this.prefs, ...patch };
    void this.persist(this.prefs);
    this.changed();
  }

  setConsent(accepted: boolean) {
    this.updatePrefs({ consentAccepted: accepted });
  }

  finishOnboarding() {
    this.updatePrefs({ onboardingComplete: true });
  }

  saveServerURL(value: string) {
    this.updatePrefs({ serverURL: value.trim() });
  }

  setLanguage(language: string | null) {
    this.updatePrefs({ language });
  }

  setDifficulty(difficulty: Prefs['difficulty']) {
    this.updatePrefs({ difficulty });
  }

  setAudio(patch: Pick<Partial<Prefs>, 'soundEffects' | 'music'>) {
    this.updatePrefs(patch);
  }

  private remember(user: User) {
    this.updatePrefs({
      deviceAccounts: rememberAccount(this.prefs.deviceAccounts, {
        id: user.device_id,
        displayName: user.display_name,
        friendCode: user.friend_code,
      }),
    });
  }

  private makeLive(url: string): LiveApiClient {
    return new LiveApiClient({
      baseURL: url,
      tokens: this.tokens,
      log: this.log,
      onUnauthorized: () => {
        this.user = null;
        this.changed();
      },
    });
  }

  /** Device sign-in, used by mock practice and the multi-account roster. */
  async authenticate(): Promise<void> {
    if (!this.canReachServer) return;
    try {
      const device = await this.tokens.deviceId();
      const stored = await this.tokens.displayName();
      const response = await this.client.authenticate(device, stored || 'Explorer');
      if (this.client.kind === 'mock') await this.tokens.saveToken(response.token);
      this.user = response.user;
      this.remember(response.user);
      if (this.prefs.consentAccepted) await this.client.recordConsent();
      this.lastConnectionError = null;
    } catch (error) {
      this.lastConnectionError = describeError(error);
    }
    this.changed();
  }

  async setUseMock(enabled: boolean): Promise<void> {
    if (this.launch.forceMock) return;
    this.liveClientReady = false;
    this.connectionReport = null;
    this.client = this.mock;
    this.user = null;
    this.updatePrefs({ useMockServer: enabled });
    if (enabled) {
      await this.authenticate();
    } else {
      this.lastConnectionError = null;
      this.changed();
    }
  }

  async connect(): Promise<void> {
    if (this.launch.forceMock) return;
    const url = validatedServerURL(this.prefs.serverURL);
    if (!url) {
      this.disconnectLiveClient();
      this.lastConnectionError = t(INVALID_ADDRESS);
      this.changed();
      return;
    }
    const live = this.makeLive(url);
    const started = Date.now();
    try {
      const health = await live.health();
      const meta = await live.meta();
      this.client = live;
      this.liveClientReady = true;
      this.connectionReport = {
        health,
        meta,
        milliseconds: Date.now() - started,
        compatible: isCompatible(meta.api_version),
      };
      this.lastConnectionError = null;
      if (this.prefs.useMockServer) this.updatePrefs({ useMockServer: false });
      await live.warmToken();
      await this.restoreSession();
    } catch (error) {
      this.disconnectLiveClient();
      this.lastConnectionError = describeError(error);
    }
    this.changed();
  }

  async testConnection(): Promise<void> {
    if (!this.effectiveMock && !validatedServerURL(this.prefs.serverURL)) {
      this.connectionReport = null;
      this.lastConnectionError = t(INVALID_ADDRESS);
      this.changed();
      return;
    }
    const url = validatedServerURL(this.prefs.serverURL);
    const target: ApiClient = this.effectiveMock || !url ? this.mock : this.makeLive(url);
    const started = Date.now();
    try {
      const health = await target.health();
      const meta = await target.meta();
      this.connectionReport = {
        health,
        meta,
        milliseconds: Date.now() - started,
        compatible: isCompatible(meta.api_version),
      };
      this.lastConnectionError = null;
    } catch (error) {
      this.connectionReport = null;
      this.lastConnectionError = describeError(error);
    }
    this.changed();
  }

  async login(name: string, password: string): Promise<void> {
    const trimmed = name.trim();
    if (!trimmed || !password) {
      this.lastConnectionError = t('Enter a name and a password.');
      this.changed();
      return;
    }
    if (!this.canReachServer) await this.connect();
    if (!this.canReachServer) {
      this.lastConnectionError ??= t('The server could not be reached. Check the address under Server.');
      this.changed();
      return;
    }
    try {
      const response = await this.client.login(trimmed, password);
      if (this.client.kind === 'mock') await this.tokens.saveToken(response.token);
      this.user = response.user;
      this.remember(response.user);
      if (this.prefs.consentAccepted) await this.client.recordConsent();
      this.lastConnectionError = null;
    } catch (error) {
      this.lastConnectionError = describeError(error);
    }
    this.changed();
  }

  /** On launch, `GET /v1/auth/me` with the stored token brings the player back without a password. */
  async restoreSession(): Promise<void> {
    if (!this.canReachServer) return;
    if (!(await this.tokens.token())) return;
    try {
      const current = await this.client.currentUser();
      this.user = current;
      this.remember(current);
    } catch {
      this.user = null;
      await this.tokens.clearToken();
    }
    this.changed();
  }

  async signOut(): Promise<void> {
    await this.tokens.clearToken();
    this.user = null;
    this.lastConnectionError = null;
    this.changed();
  }

  async addAccount(): Promise<void> {
    try {
      await this.tokens.replaceDeviceId(randomUUID());
      await this.tokens.saveDisplayName(`Explorer ${this.prefs.deviceAccounts.length + 1}`);
      await this.authenticate();
    } catch (error) {
      this.lastConnectionError = describeError(error);
      this.changed();
    }
  }

  async useAccount(id: string): Promise<void> {
    const account = this.prefs.deviceAccounts.find((a) => a.id === id);
    if (!account || account.id === this.user?.device_id) return;
    try {
      await this.tokens.replaceDeviceId(account.id);
      await this.tokens.saveDisplayName(account.displayName);
      await this.authenticate();
    } catch (error) {
      this.lastConnectionError = describeError(error);
      this.changed();
    }
  }

  async createPlayer(name: string, password: string): Promise<void> {
    await this.client.createPlayer(name.trim(), password);
  }

  private disconnectLiveClient() {
    this.liveClientReady = false;
    this.connectionReport = null;
    this.client = this.mock;
  }
}
