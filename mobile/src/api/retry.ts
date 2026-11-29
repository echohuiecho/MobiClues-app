import { Problem } from './problem';

/** A network failure before any response arrived (timeout, no route, DNS). */
export class TransportError extends Error {
  constructor(
    message: string,
    readonly kind: 'timeout' | 'network' | 'aborted',
  ) {
    super(message);
    this.name = 'TransportError';
  }
}

export interface RetryPolicy {
  maxRetries: number;
  delaysMs: number[];
  idempotencyDelayMs: number;
}

export const standardRetry: RetryPolicy = {
  maxRetries: 3,
  delaysMs: [1000, 2000, 4000],
  idempotencyDelayMs: 3000,
};

export const immediateRetry: RetryPolicy = {
  maxRetries: 3,
  delaysMs: [0, 0, 0],
  idempotencyDelayMs: 0,
};

export function delayFor(policy: RetryPolicy, attempt: number): number {
  if (policy.delaysMs.length === 0) return 0;
  const index = Math.min(Math.max(attempt, 0), policy.delaysMs.length - 1);
  return policy.delaysMs[index];
}

/**
 * Transport failures and problems marked retryable may be repeated, at most `maxRetries` times.
 * The caller keeps the original idempotency key for every attempt.
 */
export function shouldRetry(policy: RetryPolicy, attempt: number, error: unknown): boolean {
  if (attempt >= policy.maxRetries) return false;
  if (error instanceof Problem) return error.retryable;
  if (error instanceof TransportError) return error.kind !== 'aborted';
  return false;
}

export function sleep(ms: number): Promise<void> {
  if (ms <= 0) return Promise.resolve();
  return new Promise((resolve) => setTimeout(resolve, ms));
}
