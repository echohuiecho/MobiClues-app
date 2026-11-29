import type { TokenStore } from '../auth/tokenStore';
import type { ApiClient } from './client';
import { endpointURL } from './client';
import type { IdempotencyKey } from './idempotency';
import { captureForm, jpegFileForm } from './multipart';
import { Problem } from './problem';
import { RequestLog } from './requestLog';
import { delayFor, type RetryPolicy, shouldRetry, sleep, standardRetry, TransportError } from './retry';
import type { components } from './schema';
import type {
  AdminArtifact,
  ArtifactDraftRequest,
  ArtifactPatch,
  AuthResponse,
  Difficulty,
  GuessResult,
  HealthStatus,
  Item,
  ItemDetail,
  Message,
  Page,
  Reveal,
  SanitizedPhoto,
  ServerMeta,
  Session,
  TradableItem,
  Trade,
  TradeAction,
  TradeOffer,
  TradeStatus,
  TurnResult,
  User,
} from './types';

type S = components['schemas'];

interface SendOptions {
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  query?: Record<string, string | null | undefined>;
  json?: unknown;
  form?: () => Promise<FormData>;
  key?: IdempotencyKey;
  /** The session version this turn was built on, sent as `If-Match`. */
  match?: number;
  timeoutMs?: number;
  authorize?: boolean;
  retry?: boolean;
}

export interface LiveClientOptions {
  baseURL: string;
  tokens: TokenStore;
  log?: RequestLog;
  retryPolicy?: RetryPolicy;
  fetchImpl?: typeof fetch;
  /** Called after any authorised call returns 401, so the app can return to sign-in. */
  onUnauthorized?: () => void;
}

function unauthorized(): Problem {
  return Problem.make('UNAUTHORIZED', 401, 'Sign in again');
}

export class LiveApiClient implements ApiClient {
  readonly kind = 'live' as const;
  readonly baseURL: string;
  private readonly tokens: TokenStore;
  readonly log: RequestLog;
  private readonly policy: RetryPolicy;
  private readonly fetchImpl: typeof fetch;
  private readonly onUnauthorized?: () => void;
  private cachedToken: string | null = null;

  constructor(options: LiveClientOptions) {
    this.baseURL = options.baseURL;
    this.tokens = options.tokens;
    this.log = options.log ?? new RequestLog();
    this.policy = options.retryPolicy ?? standardRetry;
    this.fetchImpl = options.fetchImpl ?? ((input, init) => fetch(input, init));
    this.onUnauthorized = options.onUnauthorized;
  }

  health(): Promise<HealthStatus> {
    return this.send('/healthz', { method: 'GET', timeoutMs: 5000, authorize: false, retry: false });
  }

  meta(): Promise<ServerMeta> {
    return this.send('/v1/meta', { method: 'GET', timeoutMs: 5000, authorize: false, retry: false });
  }

  async authenticate(deviceId: string, displayName: string): Promise<AuthResponse> {
    const body: S['AuthRequest'] = { device_id: deviceId, display_name: displayName };
    const response = await this.send<AuthResponse>('/v1/auth/device', { method: 'POST', json: body, authorize: false });
    await this.saveToken(response.token);
    await this.tokens.saveDisplayName(displayName);
    return response;
  }

  async login(name: string, password: string): Promise<AuthResponse> {
    const body: S['LoginRequest'] = { display_name: name, password };
    const response = await this.send<AuthResponse>('/v1/auth/login', { method: 'POST', json: body, authorize: false });
    await this.saveToken(response.token);
    await this.tokens.saveDisplayName(response.user.display_name);
    return response;
  }

  currentUser(): Promise<User> {
    return this.send('/v1/auth/me', { method: 'GET' });
  }

  createPlayer(name: string, password: string): Promise<User> {
    const body: S['PlayerCreate'] = { display_name: name, password };
    return this.send('/v1/admin/users', { method: 'POST', json: body });
  }

  async recordConsent(): Promise<void> {
    await this.sendEmpty('/v1/consent', { method: 'POST' });
  }

  adminArtifacts(): Promise<AdminArtifact[]> {
    return this.send('/v1/admin/artifacts', { method: 'GET' });
  }

  adminArtifact(id: string): Promise<AdminArtifact> {
    return this.send(`/v1/admin/artifacts/${encodeURIComponent(id)}`, { method: 'GET' });
  }

  createArtifact(request: ArtifactDraftRequest): Promise<AdminArtifact> {
    return this.send('/v1/admin/artifacts', { method: 'POST', json: request, timeoutMs: 180_000 });
  }

  updateArtifact(id: string, patch: ArtifactPatch): Promise<AdminArtifact> {
    return this.send(`/v1/admin/artifacts/${encodeURIComponent(id)}`, { method: 'PATCH', json: patch });
  }

  uploadArtifactImage(id: string, jpegUri: string): Promise<AdminArtifact> {
    return this.send(`/v1/admin/artifacts/${encodeURIComponent(id)}/image`, {
      method: 'PUT',
      form: () => jpegFileForm(jpegUri),
    });
  }

  linkArtifactImage(id: string, url: string): Promise<AdminArtifact> {
    const body: S['ImageLink'] = { url };
    return this.send(`/v1/admin/artifacts/${encodeURIComponent(id)}/image/link`, {
      method: 'POST',
      json: body,
      timeoutMs: 60_000,
    });
  }

  generateArtifactImage(id: string, prompt: string | null): Promise<AdminArtifact> {
    const body: S['ImageGenerate'] = { prompt };
    return this.send(`/v1/admin/artifacts/${encodeURIComponent(id)}/image/generate`, {
      method: 'POST',
      json: body,
      timeoutMs: 180_000,
    });
  }

  publishArtifact(id: string): Promise<AdminArtifact> {
    return this.send(`/v1/admin/artifacts/${encodeURIComponent(id)}/publish`, { method: 'POST', json: {} });
  }

  async deleteArtifact(id: string): Promise<void> {
    await this.sendEmpty(`/v1/admin/artifacts/${encodeURIComponent(id)}`, { method: 'DELETE' });
  }

  startSession(theme: string | null, difficulty: Difficulty | null, key: IdempotencyKey): Promise<Session> {
    const body: S['SessionStart'] = { theme, difficulty };
    return this.send('/v1/sessions', { method: 'POST', json: body, key });
  }

  async activeSession(): Promise<Session | null> {
    try {
      return await this.send<Session>('/v1/sessions/active', { method: 'GET' });
    } catch (error) {
      if (error instanceof Problem && error.status === 404) return null;
      throw error;
    }
  }

  session(id: string): Promise<Session> {
    return this.send(`/v1/sessions/${encodeURIComponent(id)}`, { method: 'GET' });
  }

  capture(sessionId: string, photo: SanitizedPhoto, version: number, key: IdempotencyKey): Promise<TurnResult> {
    return this.send(`/v1/sessions/${encodeURIComponent(sessionId)}/turns/capture`, {
      method: 'POST',
      form: () => captureForm(photo.uri, photo.checks),
      key,
      match: version,
      timeoutMs: 120_000,
    });
  }

  fuse(sessionId: string, itemA: string, itemB: string, version: number, key: IdempotencyKey): Promise<TurnResult> {
    const body: S['FusionRequest'] = { item_a_id: itemA, item_b_id: itemB };
    return this.send(`/v1/sessions/${encodeURIComponent(sessionId)}/turns/fusion`, {
      method: 'POST',
      json: body,
      key,
      match: version,
      timeoutMs: 120_000,
    });
  }

  evaluate(sessionId: string, itemId: string, text: string | null, version: number, key: IdempotencyKey): Promise<TurnResult> {
    const body: S['EvaluateRequest'] = { item_id: itemId, text };
    return this.send(`/v1/sessions/${encodeURIComponent(sessionId)}/turns/evaluate`, {
      method: 'POST',
      json: body,
      key,
      match: version,
      timeoutMs: 120_000,
    });
  }

  guess(sessionId: string, text: string, reason: string | null, version: number, key: IdempotencyKey): Promise<GuessResult> {
    const body: S['GuessRequest'] = { text, reason };
    return this.send(`/v1/sessions/${encodeURIComponent(sessionId)}/guess`, {
      method: 'POST',
      json: body,
      key,
      match: version,
      timeoutMs: 120_000,
    });
  }

  async sendMessage(sessionId: string, text: string, itemId: string | null, key: IdempotencyKey): Promise<Message[]> {
    const body: S['ChatRequest'] = { text, item_id: itemId };
    const envelope = await this.send<S['MessageList']>(`/v1/sessions/${encodeURIComponent(sessionId)}/messages`, {
      method: 'POST',
      json: body,
      key,
    });
    return envelope.messages;
  }

  async sendDeskMessage(text: string, itemId: string | null, key: IdempotencyKey): Promise<Message[]> {
    const body: S['ChatRequest'] = { text, item_id: itemId };
    const envelope = await this.send<S['MessageList']>('/v1/messages', { method: 'POST', json: body, key });
    return envelope.messages;
  }

  async messages(sessionId: string, after: string | null): Promise<Page<Message>> {
    const envelope = await this.send<S['MessagePage']>(`/v1/sessions/${encodeURIComponent(sessionId)}/messages`, {
      method: 'GET',
      query: { after },
    });
    return { items: envelope.messages, next: envelope.next ?? null };
  }

  async deskMessages(): Promise<Page<Message>> {
    const envelope = await this.send<S['MessagePage']>('/v1/messages', { method: 'GET' });
    return { items: envelope.messages, next: envelope.next ?? null };
  }

  endSession(id: string, key: IdempotencyKey): Promise<Reveal> {
    return this.send(`/v1/sessions/${encodeURIComponent(id)}/end`, { method: 'POST', key });
  }

  async inventory(cursor: string | null): Promise<Page<Item>> {
    const envelope = await this.send<S['ItemPage']>('/v1/inventory', { method: 'GET', query: { cursor } });
    return { items: envelope.items, next: envelope.next_cursor ?? null };
  }

  item(id: string): Promise<ItemDetail> {
    return this.send(`/v1/items/${encodeURIComponent(id)}`, { method: 'GET' });
  }

  async discardItem(id: string): Promise<void> {
    await this.sendEmpty(`/v1/items/${encodeURIComponent(id)}`, { method: 'DELETE' });
  }

  async trades(status: TradeStatus | null): Promise<Trade[]> {
    const envelope = await this.send<S['TradeList']>('/v1/trades', { method: 'GET', query: { status } });
    return envelope.trades;
  }

  async tradableItems(friendCode: string): Promise<TradableItem[]> {
    const code = friendCode.trim().toUpperCase();
    const envelope = await this.send<S['TradableItemList']>(`/v1/players/${encodeURIComponent(code)}/items`, {
      method: 'GET',
    });
    return envelope.items;
  }

  offerTrade(offer: TradeOffer, key: IdempotencyKey): Promise<Trade> {
    return this.send('/v1/trades', { method: 'POST', json: offer, key });
  }

  respond(tradeId: string, action: TradeAction, key: IdempotencyKey): Promise<Trade> {
    return this.send(`/v1/trades/${encodeURIComponent(tradeId)}/${action}`, { method: 'POST', key });
  }

  imageSource(path: string): { uri: string; headers?: Record<string, string> } {
    const uri = endpointURL(this.baseURL, path);
    return this.cachedToken ? { uri, headers: { Authorization: `Bearer ${this.cachedToken}` } } : { uri };
  }

  /** Loads the stored token so image requests made synchronously can carry it. */
  async warmToken(): Promise<void> {
    this.cachedToken = await this.tokens.token();
  }

  private async saveToken(token: string): Promise<void> {
    await this.tokens.saveToken(token);
    this.cachedToken = token;
  }

  private async send<T>(path: string, options: SendOptions): Promise<T> {
    const text = await this.execute(path, options);
    if (text === '') throw new Error(`Empty response from ${options.method} ${path}`);
    try {
      return JSON.parse(text) as T;
    } catch {
      throw new Error(`The server sent a response that could not be read (${options.method} ${path}).`);
    }
  }

  private async sendEmpty(path: string, options: SendOptions): Promise<void> {
    await this.execute(path, options);
  }

  private async execute(path: string, options: SendOptions): Promise<string> {
    const url = endpointURL(this.baseURL, path, options.query);
    const authorize = options.authorize ?? true;
    const retry = options.retry ?? true;
    const timeoutMs = options.timeoutMs ?? 15_000;
    let token: string | null = null;
    if (authorize) {
      token = await this.tokens.token();
      if (!token) throw unauthorized();
      this.cachedToken = token;
    }

    let attempt = 0;
    for (;;) {
      const headers: Record<string, string> = { Accept: 'application/json, application/problem+json' };
      let body: string | FormData | undefined;
      if (options.form) {
        // Rebuilt per attempt: a FormData body can be consumed by the first send.
        body = await options.form();
      } else if (options.json !== undefined) {
        body = JSON.stringify(options.json);
        headers['Content-Type'] = 'application/json';
      }
      if (options.key) headers['Idempotency-Key'] = options.key;
      if (options.match !== undefined) headers['If-Match'] = `"${options.match}"`;
      if (token) headers.Authorization = `Bearer ${token}`;

      const started = Date.now();
      let response: Response;
      try {
        response = await this.fetchWithTimeout(url, { method: options.method, headers, body }, timeoutMs);
      } catch (error) {
        const transport =
          error instanceof TransportError ? error : new TransportError(error instanceof Error ? error.message : 'Network error', 'network');
        if (retry && shouldRetry(this.policy, attempt, transport)) {
          attempt += 1;
          await sleep(delayFor(this.policy, attempt - 1));
          continue;
        }
        throw transport;
      }

      const text = await response.text();
      const requestId = response.headers.get('X-Request-ID');
      this.log.record({
        endpoint: `${options.method} ${path}`,
        status: response.status,
        requestId,
        clientDurationMs: Date.now() - started,
        serverTimingsTotalMs: serverTotal(text),
      });

      if (response.status === 401 && authorize) {
        this.cachedToken = null;
        await this.tokens.clearToken();
        this.onUnauthorized?.();
        throw unauthorized();
      }
      if (response.ok) return text;

      let parsed: unknown = null;
      try {
        parsed = text ? JSON.parse(text) : null;
      } catch {
        parsed = null;
      }
      const problem = Problem.fromBody(parsed, response.status, requestId);
      if (problem.code === 'IDEMPOTENCY_IN_PROGRESS' && attempt < this.policy.maxRetries) {
        attempt += 1;
        await sleep(this.policy.idempotencyDelayMs);
        continue;
      }
      if (shouldRetry(this.policy, attempt, problem)) {
        attempt += 1;
        await sleep(delayFor(this.policy, attempt - 1));
        continue;
      }
      throw problem;
    }
  }

  private async fetchWithTimeout(url: string, init: RequestInit, timeoutMs: number): Promise<Response> {
    const controller = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);
    try {
      return await this.fetchImpl(url, { ...init, signal: controller.signal });
    } catch (error) {
      if (timedOut) throw new TransportError('The request timed out.', 'timeout');
      throw new TransportError(error instanceof Error ? error.message : 'Network error', 'network');
    } finally {
      clearTimeout(timer);
    }
  }
}

function serverTotal(text: string): number | null {
  if (!text.includes('timings_ms')) return null;
  try {
    const value = JSON.parse(text) as { timings_ms?: Record<string, number> };
    return value.timings_ms?.total ?? null;
  } catch {
    return null;
  }
}
