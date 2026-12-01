import type { ApiClient } from '../api/client';
import { validatedServerURL } from '../api/client';
import { LiveApiClient } from '../api/live';
import { MockApiClient } from '../api/mock';
import { describeError } from '../api/problem';
import { RequestLog } from '../api/requestLog';
import type { HealthStatus, ServerMeta, User } from '../api/types';
import { isCompatible } from '../api/types';
import { type AuthSession, SignInError } from '../auth/session';
import { t } from '../i18n';
import type { Outbox } from '../storage/outbox';
import type { Prefs } from '../storage/prefs';
import { savePrefs } from '../storage/prefs';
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
export const NO_SUPABASE =
  'This build has no Supabase settings. Set EXPO_PUBLIC_SUPABASE_URL and EXPO_PUBLIC_SUPABASE_ANON_KEY.';
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/**
 * Server choice, sign-in, and stored preferences. Ports AppEnvironment.swift.
 *
 * Live play signs in with email and password through Supabase Auth (`session`), then asks the
 * server who that is. Mock practice signs in with any email against the fixture server.
 */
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
    /** Supabase Auth, or null when the build has no Supabase settings (mock-only). */
    readonly session: AuthSession | null,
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
    if (!this.user) return t('Sign in with the email and password an admin gave you.');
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

  setLanguage(language: Prefs['language']) {
    this.updatePrefs({ language });
  }

  private get annotationAccount() {
    return JSON.stringify([this.client.kind, this.prefs.serverURL, this.user?.id]);
  }

  get showTeachingAnnotations() {
    return this.user?.role === 'admin' && this.prefs.teachingAnnotationsByAccount?.[this.annotationAccount] === true;
  }

  setTeachingAnnotations(enabled: boolean) {
    if (this.user?.role !== 'admin') return;
    this.updatePrefs({ teachingAnnotationsByAccount: { ...this.prefs.teachingAnnotationsByAccount, [this.annotationAccount]: enabled } });
  }

  setAudio(patch: Pick<Partial<Prefs>, 'soundEffects' | 'music'>) {
    this.updatePrefs(patch);
  }

  private makeLive(url: string): LiveApiClient | null {
    if (!this.session) return null;
    return new LiveApiClient({
      baseURL: url,
      session: this.session,
      log: this.log,
      onUnauthorized: () => {
        this.user = null;
        void this.session?.signOut();
        this.changed();
      },
    });
  }

  private replaceClient(next: ApiClient) {
    if (this.client !== next && this.client instanceof LiveApiClient) this.client.dispose();
    this.client = next;
  }

  async setUseMock(enabled: boolean): Promise<void> {
    if (this.launch.forceMock) return;
    this.liveClientReady = false;
    this.connectionReport = null;
    this.replaceClient(this.mock);
    this.user = null;
    this.lastConnectionError = null;
    this.updatePrefs({ useMockServer: enabled });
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
    if (!live) {
      this.disconnectLiveClient();
      this.lastConnectionError = t(NO_SUPABASE);
      this.changed();
      return;
    }
    const started = Date.now();
    try {
      const health = await live.health();
      const meta = await live.meta();
      this.replaceClient(live);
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
      live.dispose();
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
    const live = this.effectiveMock || !url ? null : this.makeLive(url);
    const target: ApiClient = live ?? this.mock;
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
    } finally {
      live?.dispose();
    }
    this.changed();
  }

  /** Email and password: Supabase Auth for live play, the fixture server for practice. */
  async login(email: string, password: string): Promise<void> {
    const address = email.trim().toLowerCase();
    if (!EMAIL.test(address) || !password) {
      this.lastConnectionError = t('Enter your email and password.');
      this.changed();
      return;
    }
    try {
      if (this.effectiveMock) {
        this.user = (await this.mock.login(address, password)).user;
      } else {
        if (!this.session) throw new SignInError(t(NO_SUPABASE));
        if (!this.canReachServer) await this.connect();
        if (!this.canReachServer) {
          this.lastConnectionError ??= t('The server could not be reached. Check the address under Server.');
          this.changed();
          return;
        }
        await this.session.signIn(address, password);
        try {
          this.user = await this.client.currentUser();
        } catch (error) {
          // Signed in to Supabase, but not a MobiClues player: don't keep the session.
          await this.session.signOut();
          throw error;
        }
      }
      if (this.prefs.consentAccepted) await this.client.recordConsent();
      this.lastConnectionError = null;
    } catch (error) {
      this.user = null;
      this.lastConnectionError = error instanceof SignInError ? t(error.message) : t(describeError(error));
    }
    this.changed();
  }

  /** On launch, a saved Supabase session brings the player back without a password. */
  async restoreSession(): Promise<void> {
    if (this.effectiveMock || !this.liveClientReady || !this.session) return;
    if (!(await this.session.token())) return;
    try {
      this.user = await this.client.currentUser();
    } catch {
      this.user = null;
      await this.session.signOut();
    }
    this.changed();
  }

  async signOut(): Promise<void> {
    if (!this.effectiveMock) await this.session?.signOut();
    this.user = null;
    this.lastConnectionError = null;
    this.changed();
  }

  async createPlayer(name: string, email: string, password: string): Promise<void> {
    await this.client.createPlayer(name.trim(), email.trim().toLowerCase(), password);
  }

  private disconnectLiveClient() {
    this.liveClientReady = false;
    this.connectionReport = null;
    this.replaceClient(this.mock);
  }
}
