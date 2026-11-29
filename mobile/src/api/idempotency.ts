import { randomUUID } from 'expo-crypto';

/**
 * One key per turn, guess, message, or trade. A resend after a failure must reuse the same key,
 * so the server replays the first result instead of scoring twice.
 */
export type IdempotencyKey = string & { readonly __brand: 'IdempotencyKey' };

export function newKey(): IdempotencyKey {
  return randomUUID() as IdempotencyKey;
}

export function keyFrom(raw: string): IdempotencyKey {
  return raw as IdempotencyKey;
}
