/// <reference types="node" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { AGENT_LABEL } from '../components/messageLabels';
import { isProblemBody, present, Problem } from '../api/problem';
import { delayFor, immediateRetry, shouldRetry, standardRetry, TransportError } from '../api/retry';
import type { Message, Trade, User } from '../api/types';
import { compareTiers, isAdmin, isCompatible, TIERS } from '../api/types';

// Ports ios/Packages/MobiCluesCore/Tests/MobiCluesCoreTests/ContractTests.swift.

const FIXTURES = join(__dirname, '..', '..', '..', 'server', 'contracts', 'fixtures');

function fixture<T = Record<string, unknown>>(name: string): T {
  return JSON.parse(readFileSync(join(FIXTURES, name), 'utf8')) as T;
}

function problem(name: string): Problem {
  const body = fixture(name);
  if (!isProblemBody(body)) throw new Error(`${name} is not a problem body`);
  return new Problem(body);
}

describe('contract fixtures', () => {
  const files = readdirSync(FIXTURES).filter((f) => f.endsWith('.json')).sort();

  it('ships every fixture the Swift tests used', () => {
    expect(files.length).toBeGreaterThanOrEqual(40);
  });

  it.each(files.filter((f) => f.startsWith('problem_')))('%s is a problem+json body', (name) => {
    expect(isProblemBody(fixture(name))).toBe(true);
  });

  it.each(files.filter((f) => f.startsWith('payload_')))('%s parses as JSON', (name) => {
    expect(() => fixture(name)).not.toThrow();
  });

  it('keeps fractional dates and unknown codes', () => {
    const message = JSON.parse(
      '{"id":"m","role":"system","agent":null,"text":"hi","attachment":null,"created_at":"2026-11-20T03:12:09.120Z"}',
    ) as Message;
    expect(Date.parse(message.created_at)).toBe(Date.UTC(2026, 10, 20, 3, 12, 9, 120));
    expect(problem('problem_unknown.json').code).toBe('FUTURE_CODE');
    const active = problem('problem_session_active.json');
    expect(active.sessionId).toBe('session-demo');
    expect(active.code).toBe('SESSION_ACTIVE');
  });

  it('treats a user without a role as a player', () => {
    const auth = fixture<{ user: Omit<User, 'role'> & { role?: User['role'] } }>('payload_auth.json');
    expect(auth.user.role).toBeUndefined();
    expect(isAdmin({ ...auth.user, role: auth.user.role ?? 'user' })).toBe(false);
  });

  it('allows trades without titles', () => {
    const trade = fixture<Trade>('payload_trade.json');
    expect(trade.offered_title).toBeUndefined();
    expect(trade.requested_item_id).toBe('item-lantern');
  });

  it('labels stored discovery messages by their function in the learning session', () => {
    const { messages } = fixture<{ messages: Message[] }>('payload_messages.json');
    const fusion = fixture<{ messages: Message[] }>('payload_turn_fusion.json');
    const labels = [...messages, ...fusion.messages].flatMap(message => message.agent ? [AGENT_LABEL[message.agent]] : []);
    expect(labels).toEqual(expect.arrayContaining(['Item creation', 'Item fusion', 'Relevance scoring', 'MobiClues Tutor']));
  });

  it('orders tiers U < N < R < SR < SSR < UR', () => {
    const sorted = [...TIERS].reverse().sort(compareTiers);
    expect(sorted).toEqual(['U', 'N', 'R', 'SR', 'SSR', 'UR']);
  });

  it('requires the same API major version', () => {
    expect(isCompatible('1.4.2')).toBe(true);
    expect(isCompatible('2.0.0')).toBe(false);
  });
});

describe('problem codes map to learner actions', () => {
  const cases: [string, string][] = [
    ['problem_face_detected.json', 'backToCamera'],
    ['problem_pii_detected.json', 'backToCamera'],
    ['problem_not_inanimate.json', 'backToCamera'],
    ['problem_image_unparseable.json', 'backToCamera'],
    ['problem_image_too_large.json', 'backToCamera'],
    ['problem_unsupported_media.json', 'backToCamera'],
    ['problem_unsafe_content.json', 'backToCamera'],
    ['problem_version_conflict.json', 'refetchThenResubmit'],
    ['problem_idempotency_in_progress.json', 'keepWaiting'],
    ['problem_ai_timeout.json', 'retrySameKey'],
    ['problem_ai_unavailable.json', 'retrySameKey'],
    ['problem_session_ended.json', 'showReveal'],
    ['problem_item_not_owned.json', 'clearFusion'],
    ['problem_same_item.json', 'clearFusion'],
    ['problem_fusion_limit.json', 'clearFusion'],
    ['problem_rate_limited.json', 'disableSend'],
    ['problem_budget_exceeded.json', 'offerMockMode'],
    ['problem_unauthorized.json', 'reauthenticate'],
    ['problem_internal.json', 'showDetails'],
    ['problem_unknown.json', 'showDetails'],
  ];

  it.each(cases)('%s → %s', (name, action) => {
    expect(present(problem(name)).action.kind).toBe(action);
  });

  it('shows the code and request id for anything unexpected', () => {
    const facing = present(problem('problem_unknown.json'));
    expect(facing.message).toContain('FUTURE_CODE');
  });

  it('gives every fixture a message or a silent recovery', () => {
    for (const name of readdirSync(FIXTURES).filter((f) => f.startsWith('problem_'))) {
      const facing = present(problem(name));
      const silent = ['refetchThenResubmit', 'keepWaiting', 'showReveal', 'reauthenticate'].includes(facing.action.kind);
      expect(silent || facing.message.length > 0).toBe(true);
    }
  });

  it('pauses sends for ten seconds when rate limited', () => {
    expect(present(problem('problem_rate_limited.json')).action).toEqual({ kind: 'disableSend', seconds: 10 });
  });
});

describe('retry policy', () => {
  it('retries retryable problems and transport failures at most three times', () => {
    const retryable = Problem.make('AI_TIMEOUT', 504, 'slow', { retryable: true });
    expect(shouldRetry(standardRetry, 0, retryable)).toBe(true);
    expect(shouldRetry(standardRetry, 2, retryable)).toBe(true);
    expect(shouldRetry(standardRetry, 3, retryable)).toBe(false);
    expect(shouldRetry(standardRetry, 0, new TransportError('down', 'network'))).toBe(true);
    expect(shouldRetry(standardRetry, 0, new TransportError('stop', 'aborted'))).toBe(false);
    expect(shouldRetry(standardRetry, 0, Problem.make('FACE_DETECTED', 422, 'face'))).toBe(false);
  });

  it('backs off 1, 2, then 4 seconds', () => {
    expect([0, 1, 2, 7].map((a) => delayFor(standardRetry, a))).toEqual([1000, 2000, 4000, 4000]);
    expect(delayFor(immediateRetry, 1)).toBe(0);
  });
});
