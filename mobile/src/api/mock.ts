import authFixture from '../../../contracts/fixtures/payload_auth.json';
import healthFixture from '../../../contracts/fixtures/payload_health.json';
import inventoryFixture from '../../../contracts/fixtures/payload_inventory.json';
import metaFixture from '../../../contracts/fixtures/payload_meta.json';
import revealFixture from '../../../contracts/fixtures/payload_reveal.json';
import tradeFixture from '../../../contracts/fixtures/payload_trade.json';
import type { ApiClient } from './client';
import type { IdempotencyKey } from './idempotency';
import { Problem } from './problem';
import type {
  AdminArtifact,
  AgentName,
  ArtifactDraftRequest,
  ArtifactPatch,
  AuthResponse,
  Clue,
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

export type ScriptedFailure =
  | 'aiTimeout'
  | 'aiUnavailable'
  | 'faceDetected'
  | 'versionConflict'
  | 'sessionActive'
  | 'rateLimited'
  | 'budgetExceeded'
  | 'unauthorized'
  | 'fusionLimit'
  | 'idempotencyInProgress';

const CARD_BACK = require('../../assets/images/ArtCardBack.png') as number;

function normaliseUser(raw: Omit<User, 'role'> & { role?: User['role'] }): User {
  return { ...raw, role: raw.role ?? 'user' };
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function uuid(): string {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

function problem(code: string, status: number, retryable = false, sessionId?: string): Problem {
  return Problem.make(code, status, code.replaceAll('_', ' ').toLowerCase(), {
    retryable,
    session_id: sessionId ?? null,
    request_id: 'req-mock',
  });
}

/**
 * An in-memory server built from contracts/fixtures. It replays idempotent requests and enforces
 * versions the way the real server does, so the whole game can be played offline. Replaces MockAPIClient.swift.
 */
export class MockApiClient implements ApiClient {
  readonly kind = 'mock' as const;
  private user: User;
  private token: string;
  private sessionState: Session | null = null;
  private items: Item[];
  private messageLog: Message[] = [];
  private deskLog: Message[] = [];
  private tradeLog: Trade[];
  private saved = new Map<string, { fingerprint: string; value: string }>();
  private scripted: ScriptedFailure | null = null;
  private delayMs = 0;
  private fusedRound: number | null = null;
  private clock = 0;
  private drafts: AdminArtifact[] = [];
  private people = new Map<string, User>();
  private passwords = new Map<string, string>();

  constructor() {
    const auth = clone(authFixture);
    this.user = normaliseUser(auth.user);
    this.token = auth.token;
    this.items = clone(inventoryFixture.items) as Item[];
    this.tradeLog = [clone(tradeFixture) as Trade];
  }

  failNext(failure: ScriptedFailure) {
    this.scripted = failure;
  }

  delay(seconds: number) {
    this.delayMs = seconds * 1000;
  }

  /** Makes the seed account an admin. The first device to sign in claims that account. */
  grantAdmin() {
    this.user = { ...this.user, role: 'admin' };
    if (this.people.size > 0) this.people.set(this.user.device_id, this.user);
  }

  async health(): Promise<HealthStatus> {
    await this.pause();
    this.throwScripted();
    return clone(healthFixture) as HealthStatus;
  }

  async meta(): Promise<ServerMeta> {
    await this.pause();
    this.throwScripted();
    return clone(metaFixture) as ServerMeta;
  }

  async authenticate(deviceId: string, displayName: string): Promise<AuthResponse> {
    await this.pause();
    this.throwScripted();
    const existing = this.people.get(deviceId);
    if (existing) {
      this.user = { ...existing, device_id: deviceId, display_name: displayName };
    } else if (this.people.size === 0) {
      this.user = { ...this.user, device_id: deviceId, display_name: displayName };
    } else {
      this.user = {
        id: uuid(),
        device_id: deviceId,
        display_name: displayName,
        friend_code: MockApiClient.friendCode(deviceId),
        role: 'user',
        consented_at: null,
        created_at: new Date().toISOString(),
      };
    }
    this.people.set(deviceId, this.user);
    return { token: this.token, user: clone(this.user) };
  }

  /** Practice mode: any name signs in. A player made by the mock admin needs their password. */
  async login(name: string, password: string): Promise<AuthResponse> {
    await this.pause();
    this.throwScripted();
    const folded = MockApiClient.fold(name);
    const match = this.knownPlayers().find((p) => MockApiClient.fold(p.display_name) === folded);
    if (match && this.passwords.has(match.id)) {
      if (this.passwords.get(match.id) !== password) throw problem('UNAUTHORIZED', 401);
      this.user = match;
    } else {
      this.user = { ...this.user, display_name: name.trim() };
      this.people.set(this.user.device_id, this.user);
    }
    return { token: this.token, user: clone(this.user) };
  }

  async currentUser(): Promise<User> {
    return clone(this.user);
  }

  async createPlayer(name: string, password: string): Promise<User> {
    await this.pause();
    this.requireAdmin();
    const cleaned = name.trim();
    if (!cleaned || !password) throw problem('VALIDATION_ERROR', 422);
    if (this.knownPlayers().some((p) => MockApiClient.fold(p.display_name) === MockApiClient.fold(cleaned))) {
      throw problem('VALIDATION_ERROR', 422);
    }
    const created: User = {
      id: uuid(),
      device_id: uuid(),
      display_name: cleaned,
      friend_code: MockApiClient.friendCode(uuid()),
      role: 'user',
      consented_at: null,
      created_at: new Date().toISOString(),
    };
    this.people.set(created.device_id, created);
    this.passwords.set(created.id, password);
    return clone(created);
  }

  async recordConsent(): Promise<void> {
    await this.pause();
    this.throwScripted();
    this.user = { ...this.user, consented_at: new Date().toISOString() };
    this.people.set(this.user.device_id, this.user);
  }

  async activeSession(): Promise<Session | null> {
    return this.sessionState?.status === 'active' ? clone(this.sessionState) : null;
  }

  async startSession(theme: string | null, difficulty: Difficulty | null, key: IdempotencyKey): Promise<Session> {
    await this.pause();
    const fingerprint = `start:${theme ?? ''}:${difficulty ?? ''}`;
    const replay = this.replay<Session>(key, fingerprint);
    if (replay) return replay;
    if (this.sessionState?.status === 'active') {
      throw problem('SESSION_ACTIVE', 409, false, this.sessionState.id);
    }
    this.throwScripted();
    const created: Session = {
      id: `session-${uuid()}`,
      status: 'active',
      round_no: 1,
      max_rounds: 5,
      clue_level: 1,
      best_aggregate: null,
      version: 1,
      theme,
      difficulty: difficulty ?? 'hard',
    };
    this.sessionState = created;
    this.messageLog = [];
    this.fusedRound = null;
    return this.store(key, fingerprint, created);
  }

  async session(id: string): Promise<Session> {
    await this.pause();
    this.throwScripted();
    if (!this.sessionState || this.sessionState.id !== id) throw problem('VALIDATION_ERROR', 404);
    return clone(this.sessionState);
  }

  async capture(sessionId: string, photo: SanitizedPhoto, version: number, key: IdempotencyKey): Promise<TurnResult> {
    await this.pause();
    const fingerprint = `capture:${photo.sha256}`;
    const replay = this.replay<TurnResult>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const session = this.requireSession(sessionId, version);
    const created: Item = {
      id: `item-${uuid()}`,
      title: 'Ceramic Tea Mug',
      origin: 'capture',
      description: 'A thick ceramic mug with a sturdy handle and a tea-stained inner rim.',
      markings: [],
      materials: ['ceramic'],
      image_url: '/v1/items/item-mug/image',
      parents: null,
      score: { conceptual: 4.2, cultural: 4.4, visual: 3.6, aggregate: 4.1, tier: 'R' },
      score_parts: [],
    };
    this.items.unshift(created);
    const clue: Clue = {
      level: session.clue_level,
      dimension: 'visual',
      text: 'Picture it stacked in towers, with steam rising between the layers.',
    };
    const advanced = this.advance(session, created.score?.aggregate ?? null);
    const messages = this.agentMessages(created, clue, 'curator', 'I see a ceramic mug with a tea-stained rim.');
    this.messageLog.push(...messages);
    this.sessionState = advanced;
    return this.store(key, fingerprint, {
      turn_id: `turn-${uuid()}`,
      session: advanced,
      item: created,
      clue,
      messages,
      timings_ms: { validate: 40, describe: 20, score: 20, clue: 10, total: 90 },
    });
  }

  async fuse(sessionId: string, itemA: string, itemB: string, version: number, key: IdempotencyKey): Promise<TurnResult> {
    await this.pause();
    const fingerprint = `fuse:${itemA}:${itemB}`;
    const replay = this.replay<TurnResult>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const session = this.requireSession(sessionId, version);
    if (itemA === itemB) throw problem('SAME_ITEM', 422);
    const left = this.items.find((i) => i.id === itemA);
    const right = this.items.find((i) => i.id === itemB);
    if (!left || !right) throw problem('ITEM_NOT_OWNED', 403);
    if (this.fusedRound === session.round_no) throw problem('FUSION_LIMIT', 429);
    this.fusedRound = session.round_no;
    const created: Item = {
      id: `item-${uuid()}`,
      title: 'Lantern-Lidded Steamer',
      origin: 'fusion',
      description: 'A bamboo steamer whose lid has taken on the red paper and tassel of a lantern.',
      markings: left.markings,
      materials: [...new Set([...left.materials, ...right.materials])].sort(),
      image_url: '/v1/items/item-lantern-basket/image',
      parents: [itemA, itemB],
      score: { conceptual: 9.0, cultural: 8.8, visual: 8.6, aggregate: 8.8, tier: 'UR' },
      score_parts: [],
    };
    this.items.unshift(created);
    const clue: Clue = {
      level: Math.min(5, session.clue_level + 1),
      dimension: 'conceptual',
      text: 'It cooks several dishes at once, one above another.',
    };
    const advanced = this.advance(session, created.score?.aggregate ?? null);
    const messages = this.agentMessages(created, clue, 'alchemist', 'Combining your two objects into one steamer.');
    this.messageLog.push(...messages);
    this.sessionState = advanced;
    return this.store(key, fingerprint, {
      turn_id: `turn-${uuid()}`,
      session: advanced,
      item: created,
      clue,
      messages,
      timings_ms: { describe: 30, image: 40, score: 20, total: 90 },
    });
  }

  async evaluate(sessionId: string, itemId: string, text: string | null, version: number, key: IdempotencyKey): Promise<TurnResult> {
    await this.pause();
    const fingerprint = `evaluate:${itemId}:${text ?? ''}`;
    const replay = this.replay<TurnResult>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const session = this.requireSession(sessionId, version);
    const chosen = this.items.find((i) => i.id === itemId);
    if (!chosen) throw problem('ITEM_NOT_OWNED', 403);
    const clue: Clue = {
      level: Math.min(5, session.clue_level + 1),
      dimension: 'cultural',
      text: 'Think of the meal it is carried to, not the kitchen it leaves.',
    };
    const advanced = this.advance(session, chosen.score?.aggregate ?? null);
    const messages = this.agentMessages(chosen, clue, 'assessor', text ?? 'Tell me what you notice about this.');
    if (text) messages.unshift(this.userMessage(text, itemId));
    this.messageLog.push(...messages);
    this.sessionState = advanced;
    return this.store(key, fingerprint, {
      turn_id: `turn-${uuid()}`,
      session: advanced,
      item: chosen,
      clue,
      messages,
      timings_ms: { score: 30, clue: 20, total: 50 },
    });
  }

  async guess(sessionId: string, text: string, reason: string | null, version: number, key: IdempotencyKey): Promise<GuessResult> {
    await this.pause();
    const fingerprint = `guess:${text}:${reason ?? ''}`;
    const replay = this.replay<GuessResult>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const session = this.requireSession(sessionId, version);
    const correct = text.toLowerCase().includes('steamer') || text.includes('蒸籠');
    if (correct) {
      const won: Session = { ...session, status: 'won', version: session.version + 1 };
      this.sessionState = won;
      const message = this.agentLine('referee', 'Yes. That is the artifact.');
      this.messageLog.push(message);
      return this.store(key, fingerprint, {
        correct: true,
        messages: [message],
        session: won,
        reveal: this.makeReveal(session),
      });
    }
    const message = this.agentLine('referee', "Not quite — but you're close on its use.");
    this.messageLog.push(message);
    return this.store(key, fingerprint, { correct: false, messages: [message], session, reveal: null });
  }

  async sendMessage(sessionId: string, text: string, itemId: string | null, key: IdempotencyKey): Promise<Message[]> {
    await this.pause();
    const fingerprint = `message:${text}:${itemId ?? ''}`;
    const replay = this.replay<Message[]>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    this.requireSession(sessionId, null);
    const sent = [this.userMessage(text, itemId), this.agentLine('tutor', 'What makes you think of that use?')];
    this.messageLog.push(...sent);
    return this.store(key, fingerprint, sent);
  }

  async sendDeskMessage(text: string, itemId: string | null, key: IdempotencyKey): Promise<Message[]> {
    await this.pause();
    const fingerprint = `desk:${text}:${itemId ?? ''}`;
    const replay = this.replay<Message[]>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const reply = itemId
      ? 'That item is in your inventory. Tell me what you want to know about it.'
      : 'What would you like to know?';
    const sent = [this.userMessage(text, itemId), this.agentLine('tutor', reply)];
    this.deskLog.push(...sent);
    return this.store(key, fingerprint, sent);
  }

  async messages(sessionId: string, after: string | null): Promise<Page<Message>> {
    await this.pause();
    this.requireSession(sessionId, null, true);
    const index = after ? this.messageLog.findIndex((m) => m.id === after) : -1;
    const page = index >= 0 ? this.messageLog.slice(index + 1) : this.messageLog;
    return { items: clone(page), next: null };
  }

  async deskMessages(): Promise<Page<Message>> {
    await this.pause();
    return { items: clone(this.deskLog), next: null };
  }

  async endSession(id: string, key: IdempotencyKey): Promise<Reveal> {
    await this.pause();
    const replay = this.replay<Reveal>(key, 'end');
    if (replay) return replay;
    this.throwScripted();
    if (!this.sessionState || this.sessionState.id !== id) throw problem('VALIDATION_ERROR', 404);
    const session = this.sessionState;
    this.sessionState = { ...session, status: 'ended', version: session.version + 1 };
    return this.store(key, 'end', this.makeReveal(session));
  }

  async inventory(cursor: string | null): Promise<Page<Item>> {
    await this.pause();
    if (cursor) return { items: [], next: null };
    return { items: clone(this.items), next: null };
  }

  async item(id: string): Promise<ItemDetail> {
    await this.pause();
    const found = this.items.find((i) => i.id === id);
    if (!found) throw problem('ITEM_NOT_OWNED', 404);
    const parents = (found.parents ?? [])
      .map((parent) => this.items.find((i) => i.id === parent))
      .filter((i): i is Item => i !== undefined);
    const scores = found.score
      ? [{ ...found.score, session_id: this.sessionState?.id ?? 'starter', scored_at: '2025-11-20T00:53:20Z' }]
      : [];
    return clone({ ...found, scores, parent_items: parents });
  }

  async discardItem(id: string): Promise<void> {
    await this.pause();
    const index = this.items.findIndex((i) => i.id === id);
    if (index < 0) throw problem('ITEM_NOT_OWNED', 403);
    this.items.splice(index, 1);
  }

  async trades(status: TradeStatus | null): Promise<Trade[]> {
    await this.pause();
    return clone(status ? this.tradeLog.filter((t) => t.status === status) : this.tradeLog);
  }

  async tradableItems(friendCode: string): Promise<TradableItem[]> {
    await this.pause();
    this.throwScripted();
    const code = friendCode.trim().toUpperCase();
    if (code === this.user.friend_code.toUpperCase()) throw problem('VALIDATION_ERROR', 422);
    if (code.length !== 6) throw problem('USER_NOT_FOUND', 404);
    return [
      { id: 'item-lantern', title: 'Red Paper Lantern' },
      { id: 'item-steamer', title: 'Bamboo Steamer' },
    ];
  }

  async offerTrade(offer: TradeOffer, key: IdempotencyKey): Promise<Trade> {
    await this.pause();
    const fingerprint = `trade:${offer.to_friend_code}:${offer.offered_item_id}:${offer.requested_item_id ?? ''}`;
    const replay = this.replay<Trade>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    if (!this.items.some((i) => i.id === offer.offered_item_id)) throw problem('ITEM_NOT_OWNED', 403);
    if (offer.to_friend_code.length !== 6) throw problem('USER_NOT_FOUND', 404);
    const trade: Trade = {
      id: `trade-${uuid()}`,
      from_user_id: this.user.id,
      to_user_id: 'user-friend',
      offered_item_id: offer.offered_item_id,
      requested_item_id: offer.requested_item_id ?? null,
      status: 'open',
      version: 1,
      created_at: this.nextDate(),
      resolved_at: null,
    };
    this.tradeLog.unshift(trade);
    return this.store(key, fingerprint, trade);
  }

  async respond(tradeId: string, action: TradeAction, key: IdempotencyKey): Promise<Trade> {
    await this.pause();
    const fingerprint = `respond:${tradeId}:${action}`;
    const replay = this.replay<Trade>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const index = this.tradeLog.findIndex((t) => t.id === tradeId);
    if (index < 0) throw problem('VALIDATION_ERROR', 404);
    const status: TradeStatus = action === 'accept' ? 'accepted' : action === 'decline' ? 'declined' : 'cancelled';
    const current = this.tradeLog[index];
    const updated: Trade = { ...current, status, version: current.version + 1, resolved_at: new Date().toISOString() };
    this.tradeLog[index] = updated;
    return this.store(key, fingerprint, updated);
  }

  async adminArtifacts(): Promise<AdminArtifact[]> {
    await this.pause();
    this.requireAdmin();
    return clone(this.drafts);
  }

  async adminArtifact(id: string): Promise<AdminArtifact> {
    await this.pause();
    this.requireAdmin();
    return clone(this.findDraft(id));
  }

  async createArtifact(request: ArtifactDraftRequest): Promise<AdminArtifact> {
    await this.pause();
    this.requireAdmin();
    const created: AdminArtifact = {
      id: `draft-${this.drafts.length + 1}`,
      name_en: 'Draft artifact',
      name_zh_hant: '草稿',
      aliases: ['draft'],
      theme: request.theme ?? 'street-life',
      profile: { conceptual: [request.criteria] },
      clue_ladder: [
        'I have a job people repeat.',
        'Look at the material.',
        'A shop would know my shape.',
        'I am carried or set out.',
        'Ask what a household uses me for.',
      ],
      calibration: [{ item: 'stand-in', expected: { conceptual: 2, cultural: 1, visual: 2 } }],
      probe_hints: ['nearby'],
      summary: request.criteria,
      sources: request.sources ?? [],
      status: 'draft',
      has_image: false,
      image_prompt: 'one object, centred, no people',
      difficulty: request.difficulty ?? 'hard',
    };
    this.drafts.push(created);
    return clone(created);
  }

  async updateArtifact(id: string, patch: ArtifactPatch): Promise<AdminArtifact> {
    await this.pause();
    this.requireAdmin();
    const row = this.findDraft(id);
    for (const [field, value] of Object.entries(patch)) {
      if (value !== null && value !== undefined) {
        (row as unknown as Record<string, unknown>)[field] = value;
      }
    }
    return clone(row);
  }

  async uploadArtifactImage(id: string, jpegUri: string): Promise<AdminArtifact> {
    await this.pause();
    this.requireAdmin();
    if (!jpegUri) throw problem('IMAGE_UNPARSEABLE', 422);
    return this.markImage(id);
  }

  async linkArtifactImage(id: string, url: string): Promise<AdminArtifact> {
    await this.pause();
    this.requireAdmin();
    if (!url.startsWith('https://')) throw problem('VALIDATION_ERROR', 422);
    return this.markImage(id);
  }

  async generateArtifactImage(id: string, prompt: string | null): Promise<AdminArtifact> {
    await this.pause();
    this.requireAdmin();
    const row = this.findDraft(id);
    row.has_image = true;
    if (prompt) row.image_prompt = prompt;
    return clone(row);
  }

  async publishArtifact(id: string): Promise<AdminArtifact> {
    await this.pause();
    this.requireAdmin();
    const row = this.findDraft(id);
    if (!row.has_image) throw problem('VALIDATION_ERROR', 422);
    row.status = 'published';
    return clone(row);
  }

  async deleteArtifact(id: string): Promise<void> {
    await this.pause();
    this.requireAdmin();
    const index = this.drafts.findIndex((d) => d.id === id);
    if (index < 0) throw problem('VALIDATION_ERROR', 404);
    this.drafts.splice(index, 1);
  }

  imageSource(): number {
    return CARD_BACK;
  }

  // Helpers

  private static fold(name: string): string {
    return name.trim().split(/\s+/).join(' ').toLowerCase();
  }

  private static friendCode(seed: string): string {
    const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
    let code = '';
    for (let i = 0; i < 6; i += 1) code += alphabet[seed.charCodeAt(i) % alphabet.length];
    return code;
  }

  private knownPlayers(): User[] {
    const seen = new Map<string, User>();
    for (const person of this.people.values()) seen.set(person.id, person);
    seen.set(this.user.id, this.user);
    return [...seen.values()];
  }

  private requireAdmin() {
    if (this.user.role !== 'admin') throw problem('FORBIDDEN', 403);
  }

  private findDraft(id: string): AdminArtifact {
    const row = this.drafts.find((d) => d.id === id);
    if (!row) throw problem('VALIDATION_ERROR', 404);
    return row;
  }

  private markImage(id: string): AdminArtifact {
    const row = this.findDraft(id);
    row.has_image = true;
    return clone(row);
  }

  private makeReveal(session: Session): Reveal {
    const best = [...this.items].sort((a, b) => (b.score?.aggregate ?? 0) - (a.score?.aggregate ?? 0))[0] ?? null;
    return {
      artifact: clone(revealFixture.artifact) as Reveal['artifact'],
      best_item: best ? clone(best) : null,
      rounds_used: Math.max(session.round_no - 1, 1),
    };
  }

  private async pause() {
    if (this.delayMs > 0) await new Promise((resolve) => setTimeout(resolve, this.delayMs));
  }

  private throwScripted() {
    const failure = this.scripted;
    if (!failure) return;
    this.scripted = null;
    switch (failure) {
      case 'aiTimeout':
        throw problem('AI_TIMEOUT', 504, true);
      case 'aiUnavailable':
        throw problem('AI_UNAVAILABLE', 502, true);
      case 'faceDetected':
        throw problem('FACE_DETECTED', 422);
      case 'versionConflict':
        throw problem('VERSION_CONFLICT', 409);
      case 'sessionActive':
        throw problem('SESSION_ACTIVE', 409, false, this.sessionState?.id ?? 'session-demo');
      case 'rateLimited':
        throw problem('RATE_LIMITED', 429);
      case 'budgetExceeded':
        throw problem('BUDGET_EXCEEDED', 503);
      case 'unauthorized':
        throw problem('UNAUTHORIZED', 401);
      case 'fusionLimit':
        throw problem('FUSION_LIMIT', 429);
      case 'idempotencyInProgress':
        throw problem('IDEMPOTENCY_IN_PROGRESS', 409, true);
    }
  }

  private requireSession(id: string, version: number | null, allowEnded = false): Session {
    const state = this.sessionState;
    if (!state || state.id !== id) throw problem('VALIDATION_ERROR', 404);
    if (state.status !== 'active' && !allowEnded) throw problem('SESSION_ENDED', 410);
    if (version !== null && state.version !== version) throw problem('VERSION_CONFLICT', 409);
    return state;
  }

  private advance(session: Session, score: number | null): Session {
    const previous = session.best_aggregate ?? null;
    const best = score === null ? previous : Math.max(previous ?? score, score);
    return {
      ...session,
      round_no: session.round_no + 1,
      clue_level: Math.min(5, session.clue_level + 1),
      best_aggregate: best,
      version: session.version + 1,
    };
  }

  private agentMessages(item: Item, clue: Clue, agent: AgentName, lead: string): Message[] {
    const s = item.score;
    const scoreText = s ? `Conceptual ${s.conceptual} / Cultural ${s.cultural} / Visual ${s.visual}` : '';
    return [this.tagged(agent, lead, item.id), this.tagged('assessor', scoreText, null), this.tagged('tutor', clue.text, null)];
  }

  private agentLine(agent: AgentName, text: string): Message {
    return this.tagged(agent, text, null);
  }

  private tagged(agent: AgentName, text: string, itemId: string | null): Message {
    return {
      id: this.nextId('msg'),
      role: 'agent',
      agent,
      text,
      attachment: itemId ? { type: 'item', item_id: itemId } : null,
      created_at: this.nextDate(),
    };
  }

  private userMessage(text: string, itemId: string | null): Message {
    return {
      id: this.nextId('msg'),
      role: 'user',
      agent: null,
      text,
      attachment: itemId ? { type: 'item', item_id: itemId } : null,
      created_at: this.nextDate(),
    };
  }

  private nextId(prefix: string): string {
    this.clock += 1;
    return `${prefix}-${this.clock}`;
  }

  private nextDate(): string {
    this.clock += 1;
    return new Date((1_763_600_000 + this.clock) * 1000).toISOString();
  }

  private replay<T>(key: IdempotencyKey, fingerprint: string): T | null {
    const saved = this.saved.get(key);
    if (!saved) return null;
    if (saved.fingerprint !== fingerprint) throw problem('IDEMPOTENCY_KEY_REUSED', 422);
    return JSON.parse(saved.value) as T;
  }

  private store<T>(key: IdempotencyKey, fingerprint: string, value: T): T {
    this.saved.set(key, { fingerprint, value: JSON.stringify(value) });
    return clone(value);
  }
}
