import type { components } from './schema';

type S = components['schemas'];

// Wire types come straight from server/contracts/openapi.yaml. Never edit schema.d.ts by hand.
export type TeachingTag = S['TeachingTag'];
export type TeachingAnnotations = Record<string, TeachingTag[]>;
export type TrackSettings = S['TrackSettings'];
export type AdminArtifact = S['AdminArtifact'];
export type ImageMatch = S['ImageMatch'];
export type ArtifactCard = S['ArtifactCard'];
// The server supplies the legacy difficulty default when authoring a learning artifact.
export type ArtifactDraftRequest = Omit<S['ArtifactCreate'], 'difficulty'> & Partial<Pick<S['ArtifactCreate'], 'difficulty'>>;
export type ArtifactPatch = S['ArtifactPatch'];
export type AuthResponse = S['AuthResponse'];
export type Citation = S['Citation'];
export type ClientChecks = S['ClientChecks'];
export type TutoringOptions = Partial<Pick<S['ChatRequest'], 'action' | 'peers' | 'reflection' | 'session_version' | 'planned_pair_ids'>>;
export type Clue = S['Clue'];
export type GuessResult = S['GuessResult'];
export type HealthStatus = S['HealthStatus'];
export type HistoricalScore = S['HistoricalScore'];
export type Item = S['Item'];
export type ItemDetail = S['ItemDetail'];
export type Message = S['Message'];
export type ProblemBody = S['Problem'];
export type Reveal = S['Reveal'];
export type Score = S['Score'];
export type ScorePart = S['ScorePart'];
export type ServerMeta = S['ServerMeta'];
export type Session = S['Session'];
export type SessionSummary = S['SessionSummary'];
export type SourceInput = S['SourceIn'];
export type TradableItem = S['TradableItem'];
export type Trade = S['Trade'];
export type TradeOffer = S['TradeOffer'];
export type TurnResult = S['TurnResult'];
export type User = S['User'];

export type Tier = Score['tier'];
export type Difficulty = 'easy' | 'hard';
export type AgentName = NonNullable<Message['agent']>;
export type ItemOrigin = Item['origin'];
export type TradeStatus = Trade['status'];
export type TradeAction = 'accept' | 'decline' | 'cancel';

export const TIERS: Tier[] = ['U', 'N', 'R', 'SR', 'SSR', 'UR'];
export const AGENTS: AgentName[] = ['curator', 'alchemist', 'assessor', 'tutor', 'referee', 'merchant', 'guardian'];

const TIER_RANK: Record<Tier, number> = { U: -1, N: 0, R: 1, SR: 2, SSR: 3, UR: 4 };

export function compareTiers(a: Tier, b: Tier): number {
  return TIER_RANK[a] - TIER_RANK[b];
}

export const API_CONTRACT_VERSION = '1.0.0';

export function majorOf(version: string): number | null {
  const head = Number.parseInt(version.split('.')[0] ?? '', 10);
  return Number.isNaN(head) ? null : head;
}

export function isCompatible(serverVersion: string): boolean {
  return majorOf(serverVersion) === majorOf(API_CONTRACT_VERSION);
}

export interface Page<T> {
  items: T[];
  next: string | null;
}

/** A sanitised JPEG ready for upload. The original capture is never kept. */
export interface SanitizedPhoto {
  uri: string;
  width: number;
  height: number;
  sha256: string;
  checks: ClientChecks;
}

export function isAdmin(user: User | null | undefined): boolean {
  return user?.role === 'admin';
}
