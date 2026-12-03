import learningFixture from '../../../server/contracts/fixtures/payload_session_learning.json';
import authFixture from '../../../server/contracts/fixtures/payload_auth.json';
import healthFixture from '../../../server/contracts/fixtures/payload_health.json';
import inventoryFixture from '../../../server/contracts/fixtures/payload_inventory.json';
import metaFixture from '../../../server/contracts/fixtures/payload_meta.json';
import revealFixture from '../../../server/contracts/fixtures/payload_reveal.json';
import tradeFixture from '../../../server/contracts/fixtures/payload_trade.json';
import type { ApiClient } from './client';
import type { IdempotencyKey } from './idempotency';
import { Problem } from './problem';
import type {
  TutoringOptions,
  TrackSettings,
  TeachingAnnotations,
  AdminArtifact,
  ImageMatch,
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
  SessionSummary,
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
 * An in-memory server built from server/contracts/fixtures. It replays idempotent requests and enforces
 * versions the way the real server does, so the whole game can be played offline. Replaces MockAPIClient.swift.
 */
export class MockApiClient implements ApiClient {
  readonly kind = 'mock' as const;
  private user: User;
  private token: string;
  private sessions = new Map<string, { owner: string; state: Session; messages: Message[]; fusedRound: number | null; reveal: Reveal | null }>();
  private items: Item[];
  private deskLog: Message[] = [];
  private tradeLog: Trade[];
  private firstRoundPhotos = new Set<string>();
  private saved = new Map<string, { fingerprint: string; value: string }>();
  private scripted: ScriptedFailure | null = null;
  private delayMs = 0;
  private clock = 0;
  private drafts: AdminArtifact[] = [];
  private publishedTargets = new Map<string, { card: Reveal['artifact']; riddle: string; pedagogy?: AdminArtifact['pedagogy'] }>([
    ['artifact-steamer', { card: clone(revealFixture.artifact), riddle: learningFixture.current_clue.text }],
  ]);
  private fixedTargets = new Map<string, string>();
  private assignments = new Map<string, { owner: string; artifactId: string; card: Reveal['artifact']; pedagogy?: AdminArtifact['pedagogy'] }>();
  private accounts = new Map<string, { user: User; password: string }>();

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

  /**
   * Practice mode: any email and password sign in as the demo player. A player made by the mock
   * admin needs the password they were given, like Supabase Auth.
   */
  async login(email: string, password: string): Promise<AuthResponse> {
    await this.pause();
    this.throwScripted();
    const key = email.trim().toLowerCase();
    const account = this.accounts.get(key);
    if (account) {
      if (account.password !== password) throw problem('UNAUTHORIZED', 401);
      this.user = account.user;
    } else {
      this.user = { ...this.user, display_name: key.split('@')[0] || 'Learner' };
    }
    return { token: this.token, user: clone(this.user) };
  }

  async currentUser(): Promise<User> {
    return clone(this.user);
  }

  async createPlayer(name: string, email: string, password: string): Promise<User> {
    await this.pause();
    this.requireAdmin();
    const cleaned = name.trim();
    const key = email.trim().toLowerCase();
    if (!cleaned || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(key) || password.length < 6) {
      throw problem('VALIDATION_ERROR', 422);
    }
    if (this.accounts.has(key)) throw problem('VALIDATION_ERROR', 422);
    const id = uuid();
    const created: User = {
      id,
      device_id: id,
      display_name: cleaned,
      friend_code: MockApiClient.friendCode(id),
      role: 'user',
      consented_at: null,
      created_at: new Date().toISOString(),
    };
    this.accounts.set(key, { user: created, password });
    return clone(created);
  }

  async recordConsent(): Promise<void> {
    await this.pause();
    this.throwScripted();
    this.user = { ...this.user, consented_at: new Date().toISOString() };
    for (const account of this.accounts.values()) {
      if (account.user.id === this.user.id) account.user = this.user;
    }
  }

  private record(id: string) {
    const record = this.sessions.get(id);
    if (!record || record.owner !== this.user.id) throw problem('VALIDATION_ERROR', 404);
    return record;
  }

  private ownedSessions() {
    return [...this.sessions.values()].reverse().filter(row => row.owner === this.user.id);
  }

  private summary(state: Session): SessionSummary {
    return { id: state.id, status: state.status, title: state.title ?? null, theme: state.theme ?? null,
      version: state.version, round_no: state.round_no, max_rounds: state.max_rounds, started_at: state.started_at! };
  }

  async listSessions(): Promise<SessionSummary[]> {
    return this.ownedSessions().filter(row => row.state.learning).map(row => this.summary(row.state));
  }

  async renameSession(id: string, title: string): Promise<SessionSummary> {
    const { state } = this.record(id);
    if (!state.learning || !title.trim() || title.trim().length > 80) throw problem('VALIDATION_ERROR', 422);
    state.title = title.trim();
    state.version++;
    return this.summary(state);
  }

  async deleteSession(id: string): Promise<void> {
    if (!this.record(id).state.learning) throw problem('VALIDATION_ERROR', 422);
    this.sessions.delete(id);
    this.items = this.items.filter(item => item.discovery?.session_id !== id);
  }

  async activeSession(): Promise<Session | null> {
    return clone(this.ownedSessions().find(row => row.state.status === 'active')?.state ?? null);
  }

  async startSession(theme: string | null, difficulty: Difficulty | null, key: IdempotencyKey, workflow?: 'learning_v1'): Promise<Session> {
    await this.pause();
    const fingerprint = `start:${theme ?? ''}:${difficulty ?? ''}:${workflow ?? ''}`;
    const replay = this.replay<Session>(key, fingerprint);
    if (replay) { this.record(replay.id); return replay; }
    const active = await this.activeSession();
    if (!workflow && active) {
      throw problem('SESSION_ACTIVE', 409, false, active.id);
    }
    this.throwScripted();
    const created: Session = {
      id: `session-${uuid()}`,
      started_at: this.nextDate(),
      status: 'active',
      round_no: 1,
      max_rounds: 5,
      clue_level: 1,
      best_aggregate: null,
      version: 1,
      theme,
      difficulty: difficulty ?? 'hard',
    };
    const messages: Message[] = [];
    if (workflow === 'learning_v1') {
      created.max_rounds = 3;
      created.difficulty = null;
      created.learning = { ...learningFixture.learning, phase: 'opening_probes' };
      created.current_clue = clone(learningFixture.current_clue);
      const candidates = [...this.publishedTargets].filter(([, target]) => !theme || target.card.theme === theme);
      const counts = new Map<string, { personal: number; total: number }>();
      for (const assignment of this.assignments.values()) {
        const count = counts.get(assignment.artifactId) ?? { personal: 0, total: 0 };
        count.total++;
        if (assignment.owner === this.user.id) count.personal++;
        counts.set(assignment.artifactId, count);
      }
      candidates.sort(([a], [b]) => (counts.get(a)?.personal ?? 0) - (counts.get(b)?.personal ?? 0)
        || (counts.get(a)?.total ?? 0) - (counts.get(b)?.total ?? 0) || a.localeCompare(b));
      const first = candidates[0];
      if (!first) throw problem('VALIDATION_ERROR', 422);
      const fixed = this.fixedTargets.get(first[1].card.theme);
      const [artifactId, target] = candidates.find(([id]) => id === fixed) ?? first;
      created.theme = target.card.theme;
      created.current_clue.text = target.riddle;
      this.assignments.set(created.id, { owner: this.user.id, artifactId, card: clone(target.card), pedagogy: target.pedagogy });
      const recall = target.pedagogy?.recall ?? 'What everyday activity does the riddle remind you of?';
      messages.push({ ...this.agentLine('tutor', recall), entry_type: 'probe' });
    }
    this.sessions.set(created.id, { owner: this.user.id, state: created, messages, fusedRound: null, reveal: null });
    return this.store(key, fingerprint, created);
  }

  async session(id: string): Promise<Session> {
    await this.pause();
    this.throwScripted();
    return clone(this.record(id).state);
  }

  async capture(sessionId: string, photo: SanitizedPhoto, version: number, key: IdempotencyKey): Promise<TurnResult> {
    await this.pause();
    this.record(sessionId);
    const fingerprint = `capture:${sessionId}:${photo.sha256}`;
    const replay = this.replay<TurnResult>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const session = this.requireSession(sessionId, version);
    if (session.learning && (session.learning.phase !== 'discovery' || session.learning.photos >= 5)) throw problem('VALIDATION_ERROR', 409);
    if (session.learning && session.round_no === 1) {
      const digest = session.id + ':' + photo.sha256;
      if (this.firstRoundPhotos.has(digest)) throw Problem.make('VALIDATION_ERROR', 409, 'Choose a photo of a different object');
      this.firstRoundPhotos.add(digest);
    }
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
      level: 1,
      dimension: 'visual',
      text: 'Picture it stacked in towers, with steam rising between the layers.',
    };
    const advanced = session.learning ? this.learnDiscovery(session, created, clue) : this.advance(session, created.score?.aggregate ?? null);
    const messages = this.agentMessages(created, clue, 'curator', 'I see a ceramic mug with a tea-stained rim.');
    this.record(session.id).messages.push(...messages);
    this.record(session.id).state = advanced;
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
    this.record(sessionId);
    const fingerprint = `fuse:${sessionId}:${itemA}:${itemB}`;
    const replay = this.replay<TurnResult>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const session = this.requireSession(sessionId, version);
    if (itemA === itemB) throw problem('SAME_ITEM', 422);
    const left = this.items.find((i) => i.id === itemA);
    const right = this.items.find((i) => i.id === itemB);
    if (session.learning && (session.learning.phase !== 'discovery' ||
      left?.discovery?.session_id !== sessionId || right?.discovery?.session_id !== sessionId)) throw problem('VALIDATION_ERROR', 409);
    if (!session.learning && (left?.discovery || right?.discovery)) throw problem('ITEM_NOT_OWNED', 403);
    if (!left || !right) throw problem('ITEM_NOT_OWNED', 403);
    if (this.record(session.id).fusedRound === session.round_no) throw problem('FUSION_LIMIT', 429);
    this.record(session.id).fusedRound = session.round_no;
    const created: Item = {
      id: `item-${uuid()}`,
      title: session.learning ? 'Handled Container' : 'Lantern-Lidded Steamer',
      origin: 'fusion',
      description: session.learning ? 'A container combining the shape and materials of the two objects.' : 'A bamboo steamer whose lid has taken on the red paper and tassel of a lantern.',
      markings: left.markings,
      materials: [...new Set([...left.materials, ...right.materials])].sort(),
      image_url: '/v1/items/item-lantern-basket/image',
      parents: [itemA, itemB],
      score: { conceptual: 9.0, cultural: 8.8, visual: 8.6, aggregate: 8.8, tier: 'UR' },
      score_parts: [],
    };
    this.items.unshift(created);
    const clue: Clue = {
      level: 1,
      dimension: 'conceptual',
      text: 'It cooks several dishes at once, one above another.',
    };
    const advanced = session.learning ? this.learnDiscovery(session, created, clue) : this.advance(session, created.score?.aggregate ?? null);
    const messages = this.agentMessages(created, clue, 'alchemist', session.learning ? 'What did each parent contribute?' : 'Combining your two objects into one steamer.');
    this.record(session.id).messages.push(...messages);
    this.record(session.id).state = advanced;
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
    this.record(sessionId);
    const fingerprint = `evaluate:${sessionId}:${itemId}:${text ?? ''}`;
    const replay = this.replay<TurnResult>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const session = this.requireSession(sessionId, version);
    if (session.learning) throw problem('VALIDATION_ERROR', 409);
    const chosen = this.items.find((i) => i.id === itemId);
    if (!chosen || chosen.discovery) throw problem('ITEM_NOT_OWNED', 403);
    const clue: Clue = {
      level: 1,
      dimension: 'cultural',
      text: 'Think of the meal it is carried to, not the kitchen it leaves.',
    };
    const advanced = this.advance(session, chosen.score?.aggregate ?? null);
    const messages = this.agentMessages(chosen, clue, 'assessor', text ?? 'Tell me what you notice about this.');
    if (text) messages.unshift(this.userMessage(text, itemId));
    this.record(session.id).messages.push(...messages);
    this.record(session.id).state = advanced;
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
    this.record(sessionId);
    const fingerprint = `guess:${sessionId}:${text}:${reason ?? ''}`;
    const replay = this.replay<GuessResult>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const session = this.requireSession(sessionId, version);
    if (session.learning) throw problem('VALIDATION_ERROR', 409);
    const correct = text.toLowerCase().includes('steamer') || text.includes('蒸籠');
    if (correct) {
      const won: Session = { ...session, status: 'won', version: session.version + 1 };
      this.record(session.id).state = won;
      const message = this.agentLine('referee', 'Yes. That is the artifact.');
      this.record(session.id).messages.push(message);
      return this.store(key, fingerprint, {
        correct: true,
        messages: [message],
        session: won,
        reveal: this.makeReveal(session),
      });
    }
    const message = this.agentLine('referee', "Not quite — but you're close on its use.");
    this.record(session.id).messages.push(message);
    return this.store(key, fingerprint, { correct: false, messages: [message], session, reveal: null });
  }

  async sendMessage(sessionId: string, text: string, itemId: string | null, key: IdempotencyKey, options?: TutoringOptions): Promise<Message[]> {
    await this.pause();
    this.record(sessionId);
    const fingerprint = JSON.stringify([sessionId, text, itemId, options?.action, options?.peers, options?.reflection, options?.planned_pair_ids]);
    const replay = this.replay<Message[]>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const session = this.requireSession(sessionId, options?.session_version ?? null);
    if (session.learning) {
      const sent = this.learnMessage(session, text, itemId, options);
      this.record(session.id).messages.push(...sent);
      return this.store(key, fingerprint, sent);
    }
    const sent = [this.userMessage(text, itemId), this.agentLine('tutor', 'What makes you think of that use?')];
    this.record(session.id).messages.push(...sent);
    return this.store(key, fingerprint, sent);
  }

  async sendDeskMessage(text: string, itemId: string | null, key: IdempotencyKey): Promise<Message[]> {
    await this.pause();
    const fingerprint = `desk:${text}:${itemId ?? ''}`;
    const replay = this.replay<Message[]>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    if (itemId && this.items.find(i => i.id === itemId)?.discovery) throw problem('ITEM_NOT_OWNED', 403);
    const reply = itemId
      ? 'That item is in your inventory. Tell me what you want to know about it.'
      : 'What would you like to know?';
    const sent = [this.userMessage(text, itemId), this.agentLine('tutor', reply)];
    this.deskLog.push(...sent);
    return this.store(key, fingerprint, sent);
  }

  async messages(sessionId: string, after: string | null): Promise<Page<Message>> {
    await this.pause();
    const messages = this.record(sessionId).messages;
    const index = after ? messages.findIndex((m) => m.id === after) : -1;
    const page = index >= 0 ? messages.slice(index + 1) : messages;
    return { items: clone(page), next: null };
  }

  async deskMessages(): Promise<Page<Message>> {
    await this.pause();
    return { items: clone(this.deskLog), next: null };
  }

  async submitFinal(id: string, itemId: string, version: number, key: IdempotencyKey): Promise<Reveal> {
    this.record(id);
    const fingerprint = JSON.stringify(['submit', id, itemId]);
    const replay = this.replay<Reveal>(key, fingerprint);
    if (replay) return replay;
    const session = this.requireSession(id, version);
    if (session.learning?.phase !== 'final_submission') throw problem('VALIDATION_ERROR', 409);
    const selected = this.items.find(item => item.id === itemId && item.discovery?.session_id === id);
    if (!selected) throw problem('ITEM_NOT_OWNED', 403);
    const reveal = this.makeReveal(session);
    reveal.artifact.difficulty = null;
    reveal.rounds_used = 3;
    reveal.submitted_item_id = itemId;
    reveal.reflection_prompt = `From your first item to ${selected.title}, which clue changed how you understood the artifact?`;
    this.record(session.id).state = { ...session, status: 'ended', version: version + 1, learning: { ...session.learning, phase: 'revealed' } };
    this.record(session.id).messages.push({ ...this.agentLine('tutor', reveal.reflection_prompt), entry_type: 'reflection' });
    this.record(id).reveal = reveal;
    return this.store(key, fingerprint, reveal);
  }

  async endSession(id: string, key: IdempotencyKey): Promise<Reveal> {
    await this.pause();
    this.record(id);
    const fingerprint = `end:${id}`;
    const replay = this.replay<Reveal>(key, fingerprint);
    if (replay) return replay;
    this.throwScripted();
    const session = this.record(id).state;
    if (session.learning) {
      const reveal = this.record(id).reveal;
      if (session.status === 'ended' && reveal) return clone(reveal);
      throw problem('VALIDATION_ERROR', 409);
    }
    this.record(session.id).state = { ...session, status: 'ended', version: session.version + 1 };
    return this.store(key, fingerprint, this.makeReveal(session));
  }

  async inventory(cursor: string | null, sessionId?: string): Promise<Page<Item>> {
    await this.pause();
    if (cursor) return { items: [], next: null };
    const session = sessionId ? this.record(sessionId).state : await this.activeSession();
    const active = session?.learning ? session.id : null;
    const items = this.items.filter(item => active ? item.discovery?.session_id === active : !item.discovery);
    return { items: clone(items), next: null };
  }

  async item(id: string): Promise<ItemDetail> {
    await this.pause();
    const found = this.items.find((i) => i.id === id);
    if (!found) throw problem('ITEM_NOT_OWNED', 404);
    const parents = (found.parents ?? [])
      .map((parent) => this.items.find((i) => i.id === parent))
      .filter((i): i is Item => i !== undefined);
    const scores = found.score
      ? [{ ...found.score, session_id: found.discovery?.session_id ?? 'starter', scored_at: '2025-11-20T00:53:20Z' }]
      : [];
    return clone({ ...found, scores, parent_items: parents });
  }

  async discardItem(id: string): Promise<void> {
    await this.pause();
    if (this.items.find(item => item.id === id)?.discovery) throw problem('VALIDATION_ERROR', 409);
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
    if (!this.items.some((i) => i.id === offer.offered_item_id && !i.discovery)) throw problem('ITEM_NOT_OWNED', 403);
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

  async learningTracks(): Promise<string[]> {
    return [...new Set([...this.publishedTargets.values()].map(target => target.card.theme))].sort();
  }

  async teachingAnnotations(sessionId: string): Promise<TeachingAnnotations> {
    this.requireAdmin();
    const record = this.record(sessionId);
    if (!record.state.learning) throw problem('VALIDATION_ERROR', 404);
    const tags: TeachingAnnotations = {};
    let probes = 0;
    let attached = false;
    for (const msg of record.messages) {
      if (msg.role === 'user') { attached = !!msg.attachment; continue; }
      if (msg.entry_type === 'probe') {
        const label = ['Recall probe', 'Conceptual probe', 'Applied probe'][probes];
        tags[msg.id] = [{ role: 'Knowledge Checker', label: '{{0}} {{1}} of {{2}}', values: [label, ++probes, 3] }];
      } else if (msg.entry_type === 'answer' || msg.entry_type === 'debrief') {
        tags[msg.id] = [{ role: 'Answer Generator', label: attached ? 'Attached item discussed' : 'Tutor reply' }];
      } else if (msg.entry_type === 'simulated_peer' && msg.peer_number) {
        tags[msg.id] = [{ role: 'Peer Collaboration Agent', label: 'Simulated peer {{0}}', values: [msg.peer_number] }];
      } else if (msg.entry_type === 'reflection') {
        tags[msg.id] = [{ role: 'Reflection Agent', label: msg.text === record.reveal?.reflection_prompt ? 'Closing reflection' : 'Self-explanation' }];
      } else if (msg.attachment && (msg.agent === 'curator' || msg.agent === 'alchemist')) {
        const item = this.items.find(row => row.id === msg.attachment?.item_id);
        if (item?.score) tags[msg.id] = [{ role: item.origin === 'capture' ? 'Item creation' : 'Item fusion', label: item.score.tier }];
      }
    }
    return tags;
  }

  async trackSettings(): Promise<TrackSettings[]> {
    this.requireAdmin();
    return (await this.learningTracks()).map(track => ({
      track, fixed_artifact_id: this.fixedTargets.get(track) ?? null,
      targets: [...this.publishedTargets].filter(([, target]) => target.card.theme === track)
        .map(([artifact_id, target]) => ({ artifact_id, name: target.card.name })),
    }));
  }

  async setTrackAssignment(track: string, fixedArtifactId: string | null): Promise<void> {
    this.requireAdmin();
    if (!(await this.learningTracks()).includes(track)) throw problem('VALIDATION_ERROR', 404);
    if (fixedArtifactId === null) this.fixedTargets.delete(track);
    else {
      if (this.publishedTargets.get(fixedArtifactId)?.card.theme !== track) throw problem('VALIDATION_ERROR', 422);
      this.fixedTargets.set(track, fixedArtifactId);
    }
  }

  async searchCorpusImages(track: string, query: string): Promise<ImageMatch[]> {
    this.requireAdmin();
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return this.drafts.filter(row => row.theme === track && row.status === 'published' && row.has_image &&
      words.some(word => (row.summary + ' ' + row.name_en).toLowerCase().includes(word)))
      .map(row => ({ artifact_id: row.id, name: row.name_en, image_url: '/v1/artifacts/' + row.id + '/image' }));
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
      pedagogy: {
        topic: 'Daily routines',
        objectives: 'Connect familiar activities to the features of everyday objects.',
        concepts: 'Purpose, shape and use',
        context: 'People adapt objects to make repeated tasks easier.',
        restricted_facts: [],
        recall: 'What task do you repeat every day?',
        conceptual: 'How could an object make that task easier?',
        applied: 'What would you change about an object you use every day?',
      },
      reading_text: '',
      id: `draft-${this.drafts.length + 1}`,
      name_en: 'Draft artifact',
      name_zh_hant: '草稿',
      aliases: ['draft'],
      theme: request.theme ?? 'street-life',
      profile: { conceptual: [request.criteria] },
      clue_ladder: ['I have a job people repeat.'],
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

  async publishArtifact(id: string): Promise<AdminArtifact> {
    await this.pause();
    this.requireAdmin();
    const row = this.findDraft(id);
    if (!row.has_image || !row.clue_ladder[0]?.trim()) throw problem('VALIDATION_ERROR', 422);
    const oldTrack = this.publishedTargets.get(id)?.card.theme;
    if (oldTrack && oldTrack !== row.theme && this.fixedTargets.get(oldTrack) === id) this.fixedTargets.delete(oldTrack);
    this.publishedTargets.set(id, {
      card: { name: row.name_en, theme: row.theme, summary: row.summary, sources: clone(row.sources), image_url: `/v1/artifacts/${id}/image` },
      riddle: row.clue_ladder[0],
      pedagogy: row.pedagogy ? clone(row.pedagogy) : null,
    });
    row.status = 'published';
    return clone(row);
  }

  async deleteArtifact(id: string): Promise<void> {
    await this.pause();
    this.requireAdmin();
    const index = this.drafts.findIndex((d) => d.id === id);
    if (index < 0) throw problem('VALIDATION_ERROR', 404);
    this.publishedTargets.delete(id);
    for (const [track, artifact] of this.fixedTargets) if (artifact === id) this.fixedTargets.delete(track);
    this.drafts.splice(index, 1);
  }

  imageSource(): number {
    return CARD_BACK;
  }

  // Helpers

  private static friendCode(seed: string): string {
    const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
    let code = '';
    for (let i = 0; i < 6; i += 1) code += alphabet[seed.charCodeAt(i) % alphabet.length];
    return code;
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

  private learnDiscovery(session: Session, item: Item, clue: Clue): Session {
    const learning = { ...session.learning! };
    const fused = item.origin === 'fusion';
    if (fused) learning.fusions++;
    else learning.photos++;
    learning.debriefed = learning.can_close = false;
    item.score = fused ? { conceptual: 7, cultural: 4, visual: 5, aggregate: 5.8, tier: 'SR' }
                       : { conceptual: 4, cultural: 4, visual: 3, aggregate: 3.8, tier: 'R' };
    const previous = this.items.find(other => other.discovery?.session_id === session.id)?.score;
    const direction = !previous ? 'Your first clue.' : item.score.aggregate === previous.aggregate ? 'The same relevance as your previous item.' :
      item.score.aggregate > previous.aggregate ? 'Closer than your previous item.' : 'Further from the target than your previous item.';
    Object.assign(clue, { level: 1, dimension: 'relevance', text: `${item.score.tier} · ${item.score.aggregate}/10. ${direction}` });
    item.discovery = { session_id: session.id, round_no: session.round_no, learner_note: null,
      attributes: { material: item.materials.join(', '), appearance: item.title, function: 'holding', context: 'kitchen' },
      lineage: fused ? { from_a: 'shape', from_b: 'material', integrating_idea: 'a new container' } : null,
      clue: clue.text };
    return { ...session, learning, version: session.version + 1, current_clue: clue, best_aggregate: Math.max(session.best_aggregate ?? 0, item.score.aggregate) };
  }

  private learnMessage(session: Session, text: string, itemId: string | null, options?: TutoringOptions): Message[] {
    let learning = { ...session.learning! };
    let round = session.round_no;
    const latest = this.items.find(i => i.discovery?.session_id === session.id && i.discovery.round_no === round);
    const review = latest && !learning.debriefed && (!itemId || itemId === latest.id);
    const action = options?.action ?? (learning.phase === 'opening_probes' ? 'probe_answer' : review ? 'debrief' : itemId ? 'item_discussion' : 'question');
    if (itemId && !this.items.some(i => i.id === itemId && i.discovery?.session_id === session.id)) throw problem('ITEM_NOT_OWNED', 403);
    const plan = options?.planned_pair_ids;
    if (plan && (round !== 1 || action !== 'close_round' || new Set(plan).size !== 2 ||
      !plan.every(id => this.items.some(i => i.id === id && i.origin === 'capture' && i.discovery?.session_id === session.id)))) {
      throw problem('VALIDATION_ERROR', 422);
    }
    const sent: Message[] = [{ ...this.userMessage(text, action === 'debrief' ? latest?.id ?? null : itemId), entry_type: action }];
    const emit = (entry_type: string, content: string, peer_number?: number) =>
      sent.push({ ...this.agentLine('tutor', content), entry_type, peer_number });
    if (learning.phase === 'opening_probes' && action === 'probe_answer') {
      const answered = this.record(session.id).messages.filter(m => m.entry_type === 'probe_answer').length;
      if (answered >= 2) {
        learning.phase = 'discovery';
        emit('answer', 'Which everyday object could help you explore that idea?');
      } else {
        const guide = this.assignments.get(session.id)?.pedagogy;
        const question = answered === 0
          ? guide?.conceptual ?? 'Which detail in the riddle suggests why someone might do that?'
          : guide?.applied ?? 'How might that idea apply to an everyday object?';
        emit('probe', question);
      }
    } else if (learning.phase === 'discovery') {
      if (action === 'close_round' && learning.can_close) {
        if (round === 3) learning.phase = 'final_submission';
        else { round++; learning = { ...learning, planned_pair_ids: plan ?? null, photos: 0, fusions: 0, questions: 0, debriefed: false }; }
        learning.can_close = false;
        emit('round_closed', round === 3 && learning.phase === 'final_submission' ? 'Choose your final discovery.' : 'What will you try next?');
      } else if (action === 'debrief' && latest && (!itemId || itemId === latest.id)) {
        learning.debriefed = true;
        learning.can_close = round === 1 ? learning.photos >= 3 : round === 2 ? learning.fusions === 1 : true;
        emit('debrief', `${latest.discovery!.clue} Which feature might explain that clue?`);
      } else if (action === 'item_discussion' && itemId) emit('answer', 'Which feature supports your idea?');
      else if (action === 'question' && learning.questions < 3) {
        learning.questions++;
        emit('answer', 'How could you test that idea?');
      } else throw problem('VALIDATION_ERROR', 409);
      if (options?.peers) { emit('simulated_peer', 'Could its shape matter?', 1); emit('simulated_peer', 'What about its use?', 2); }
      if (options?.reflection) emit('reflection', 'What changed your thinking?');
    } else throw problem('VALIDATION_ERROR', 409);
    this.record(session.id).state = { ...session, round_no: round, version: session.version + 1, learning };
    return sent;
  }

  private makeReveal(session: Session): Reveal {
    const best = this.items.filter(i => session.learning ? i.discovery?.session_id === session.id : !i.discovery).sort((a, b) => (b.score?.aggregate ?? 0) - (a.score?.aggregate ?? 0))[0] ?? null;
    return {
      artifact: clone(this.assignments.get(session.id)?.card ?? revealFixture.artifact),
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
        throw problem('SESSION_ACTIVE', 409, false, this.ownedSessions()[0]?.state.id ?? 'session-demo');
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
    const state = this.record(id).state;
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
      clue_level: 1,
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
    const saved = this.saved.get(`${this.user.id}:${key}`);
    if (!saved) return null;
    if (saved.fingerprint !== fingerprint) throw problem('IDEMPOTENCY_KEY_REUSED', 422);
    return JSON.parse(saved.value) as T;
  }

  private store<T>(key: IdempotencyKey, fingerprint: string, value: T): T {
    this.saved.set(`${this.user.id}:${key}`, { fingerprint, value: JSON.stringify(value) });
    return clone(value);
  }
}
