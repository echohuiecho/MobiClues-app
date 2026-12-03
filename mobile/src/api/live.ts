import type { AuthSession } from '../auth/session';
import type { ApiClient } from './client';
import { endpointURL } from './client';
import type { IdempotencyKey } from './idempotency';
import { captureForm, jpegFileForm } from './multipart';
import { Problem } from './problem';
import { RequestLog } from './requestLog';
import { delayFor, type RetryPolicy, shouldRetry, sleep, standardRetry, TransportError } from './retry';
import type { components } from './schema';
import type {
  TutoringOptions,
  TrackSettings,
  TeachingAnnotations,
  AdminArtifact,
  ImageMatch,
  ArtifactDraftRequest,
  ArtifactPatch,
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
  SessionSummary,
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
  /** Supabase Auth: supplies the access token for every authorised call. */
  session: AuthSession;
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
  private readonly auth: AuthSession;
  private readonly unsubscribe: () => void;
  readonly log: RequestLog;
  private readonly policy: RetryPolicy;
  private readonly fetchImpl: typeof fetch;
  private readonly onUnauthorized?: () => void;
  private cachedToken: string | null = null;

  constructor(options: LiveClientOptions) {
    this.baseURL = options.baseURL;
    this.auth = options.session;
    this.unsubscribe = this.auth.onChange((token) => {
      this.cachedToken = token;
    });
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

  currentUser(): Promise<User> {
    return this.send('/v1/auth/me', { method: 'GET' });
  }

  createPlayer(name: string, email: string, password: string): Promise<User> {
    const body: S['PlayerCreate'] = { display_name: name, email, password };
    return this.send('/v1/admin/users', { method: 'POST', json: body });
  }

  async recordConsent(): Promise<void> {
    await this.sendEmpty('/v1/consent', { method: 'POST' });
  }

  teachingAnnotations(sessionId: string): Promise<TeachingAnnotations> {
    return this.send(`/v1/admin/sessions/${encodeURIComponent(sessionId)}/teaching-annotations`, { method: 'GET' });
  }

  trackSettings(): Promise<TrackSettings[]> {
    return this.send('/v1/admin/learning-tracks', { method: 'GET' });
  }

  setTrackAssignment(track: string, fixedArtifactId: string | null): Promise<void> {
    return this.sendEmpty(`/v1/admin/learning-tracks/${encodeURIComponent(track)}/assignment`, {
      method: 'PUT', json: { fixed_artifact_id: fixedArtifactId },
    });
  }

  learningTracks(): Promise<string[]> {
    return this.send('/v1/learning/tracks', { method: 'GET' });
  }

  searchCorpusImages(track: string, query: string): Promise<ImageMatch[]> {
    return this.send('/v1/admin/corpus/images/search', { method: 'POST', json: { track, query }, timeoutMs: 120_000 });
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

  publishArtifact(id: string): Promise<AdminArtifact> {
    return this.send(`/v1/admin/artifacts/${encodeURIComponent(id)}/publish`, { method: 'POST', json: {}, timeoutMs: 180_000 });
  }

  async deleteArtifact(id: string): Promise<void> {
    await this.sendEmpty(`/v1/admin/artifacts/${encodeURIComponent(id)}`, { method: 'DELETE' });
  }

  startSession(theme: string | null, difficulty: Difficulty | null, key: IdempotencyKey, workflow?: 'learning_v1'): Promise<Session> {
    const body: S['SessionStart'] = workflow ? { theme, workflow, multiple_sessions: true } : { theme, difficulty, multiple_sessions: false };
    return this.send('/v1/sessions', { method: 'POST', json: body, key, timeoutMs: 180_000 });
  }

  listSessions(): Promise<SessionSummary[]> {
    return this.send('/v1/sessions', { method: 'GET' });
  }

  renameSession(id: string, title: string): Promise<SessionSummary> {
    return this.send(`/v1/sessions/${encodeURIComponent(id)}`, { method: 'PATCH', json: { title } });
  }

  deleteSession(id: string): Promise<void> {
    return this.sendEmpty(`/v1/sessions/${encodeURIComponent(id)}`, { method: 'DELETE' });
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

  async sendMessage(sessionId: string, text: string, itemId: string | null, key: IdempotencyKey, options?: TutoringOptions): Promise<Message[]> {
    const body = { text, item_id: itemId, ...options };
    const envelope = await this.send<S['MessageList']>(`/v1/sessions/${encodeURIComponent(sessionId)}/messages`, {
      method: 'POST',
      json: body,
      key,
      timeoutMs: 180_000,
    });
    return envelope.messages;
  }

  async sendDeskMessage(text: string, itemId: string | null, key: IdempotencyKey): Promise<Message[]> {
    const body = { text, item_id: itemId };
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

  submitFinal(id: string, itemId: string, version: number, key: IdempotencyKey): Promise<Reveal> {
    return this.send(`/v1/sessions/${encodeURIComponent(id)}/final-submission`,
      { method: 'POST', json: { item_id: itemId }, match: version, key });
  }

  endSession(id: string, key: IdempotencyKey): Promise<Reveal> {
    return this.send(`/v1/sessions/${encodeURIComponent(id)}/end`, { method: 'POST', key });
  }

  async inventory(cursor: string | null, sessionId?: string): Promise<Page<Item>> {
    const envelope = await this.send<S['ItemPage']>('/v1/inventory', { method: 'GET', query: { cursor, session_id: sessionId ?? null } });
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

  /** Loads the current token so image requests made synchronously can carry it. */
  async warmToken(): Promise<void> {
    this.cachedToken = await this.auth.token();
  }

  /** Stops listening for token changes. Call when this client is replaced. */
  dispose(): void {
    this.unsubscribe();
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
      token = await this.auth.token();
      if (!token) throw unauthorized();
      this.cachedToken = token;
    }

    let attempt = 0;
    let pendingPolls = 0;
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
        this.onUnauthorized?.();
        // Keep the server's reason, e.g. "This account is not a MobiClues learner".
        let reason: unknown = null;
        try {
          reason = text ? JSON.parse(text) : null;
        } catch {
          reason = null;
        }
        const problem = Problem.fromBody(reason, 401, requestId);
        throw problem.code === 'UNAUTHORIZED' ? problem : unauthorized();
      }
      if (response.ok) return text;

      let parsed: unknown = null;
      try {
        parsed = text ? JSON.parse(text) : null;
      } catch {
        parsed = null;
      }
      const problem = Problem.fromBody(parsed, response.status, requestId);
      // A gateway may time out while the original turn is still running.
      // Replay the same key and allow up to three minutes of pending responses
      // at the standard interval, independently of the transport retry budget.
      if (retry && options.key && problem.code === 'IDEMPOTENCY_IN_PROGRESS' && pendingPolls < 60) {
        pendingPolls += 1;
        await sleep(this.policy.idempotencyDelayMs);
        continue;
      }
      if (retry && options.key && response.status === 504 && problem.code === 'HTTP_504' && attempt < this.policy.maxRetries) {
        attempt += 1;
        await sleep(delayFor(this.policy, attempt - 1));
        continue;
      }
      if (retry && shouldRetry(this.policy, attempt, problem)) {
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
