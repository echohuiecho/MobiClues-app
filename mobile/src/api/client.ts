import type { IdempotencyKey } from './idempotency';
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

/** Everything the screens need from a server. The live client and the fixture mock both implement it. */
export interface ApiClient {
  readonly kind: 'live' | 'mock';
  health(): Promise<HealthStatus>;
  meta(): Promise<ServerMeta>;
  currentUser(): Promise<User>;
  createPlayer(name: string, email: string, password: string): Promise<User>;
  recordConsent(): Promise<void>;
  startSession(theme: string | null, difficulty: Difficulty | null, key: IdempotencyKey, workflow?: 'learning_v1'): Promise<Session>;
  listSessions(): Promise<SessionSummary[]>;
  renameSession(id: string, title: string): Promise<SessionSummary>;
  deleteSession(id: string): Promise<void>;
  activeSession(): Promise<Session | null>;
  session(id: string): Promise<Session>;
  capture(sessionId: string, photo: SanitizedPhoto, version: number, key: IdempotencyKey): Promise<TurnResult>;
  fuse(sessionId: string, itemA: string, itemB: string, version: number, key: IdempotencyKey): Promise<TurnResult>;
  evaluate(sessionId: string, itemId: string, text: string | null, version: number, key: IdempotencyKey): Promise<TurnResult>;
  guess(sessionId: string, text: string, reason: string | null, version: number, key: IdempotencyKey): Promise<GuessResult>;
  sendMessage(sessionId: string, text: string, itemId: string | null, key: IdempotencyKey, options?: TutoringOptions): Promise<Message[]>;
  messages(sessionId: string, after: string | null): Promise<Page<Message>>;
  sendDeskMessage(text: string, itemId: string | null, key: IdempotencyKey): Promise<Message[]>;
  deskMessages(): Promise<Page<Message>>;
  submitFinal(id: string, itemId: string, version: number, key: IdempotencyKey): Promise<Reveal>;
  endSession(id: string, key: IdempotencyKey): Promise<Reveal>;
  inventory(cursor: string | null, sessionId?: string): Promise<Page<Item>>;
  item(id: string): Promise<ItemDetail>;
  discardItem(id: string): Promise<void>;
  trades(status: TradeStatus | null): Promise<Trade[]>;
  tradableItems(friendCode: string): Promise<TradableItem[]>;
  offerTrade(offer: TradeOffer, key: IdempotencyKey): Promise<Trade>;
  respond(tradeId: string, action: TradeAction, key: IdempotencyKey): Promise<Trade>;
  teachingAnnotations(sessionId: string): Promise<TeachingAnnotations>;
  trackSettings(): Promise<TrackSettings[]>;
  setTrackAssignment(track: string, fixedArtifactId: string | null): Promise<void>;
  learningTracks(): Promise<string[]>;
  searchCorpusImages(track: string, query: string): Promise<ImageMatch[]>;
  adminArtifacts(): Promise<AdminArtifact[]>;
  adminArtifact(id: string): Promise<AdminArtifact>;
  createArtifact(request: ArtifactDraftRequest): Promise<AdminArtifact>;
  updateArtifact(id: string, patch: ArtifactPatch): Promise<AdminArtifact>;
  uploadArtifactImage(id: string, jpegUri: string): Promise<AdminArtifact>;
  linkArtifactImage(id: string, url: string): Promise<AdminArtifact>;
  publishArtifact(id: string): Promise<AdminArtifact>;
  deleteArtifact(id: string): Promise<void>;
  /** A source `expo-image` can render, with auth headers when the server needs them. */
  imageSource(path: string): { uri: string; headers?: Record<string, string> } | number | null;
}

/** Joins a base URL and a path without double slashes, and drops empty query values. */
export function endpointURL(base: string, path: string, query: Record<string, string | null | undefined> = {}): string {
  const trimmed = base.endsWith('/') ? base.slice(0, -1) : base;
  const suffix = path.startsWith('/') ? path : `/${path}`;
  const pairs = Object.entries(query).filter((entry): entry is [string, string] => entry[1] != null);
  const search = pairs.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&');
  return search ? `${trimmed}${suffix}?${search}` : `${trimmed}${suffix}`;
}

/** Returns a normalised http(s) URL, or null when the address can't reach a server. */
export function validatedServerURL(raw: string): string | null {
  const trimmed = raw.trim();
  const match = /^(https?):\/\/([^/\s:?#]+)(:\d+)?(\/[^\s]*)?$/i.exec(trimmed);
  if (!match) return null;
  return trimmed.replace(/\/+$/, '');
}
