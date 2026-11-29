import type { ProblemBody } from './types';

export const PROBLEM_CODES = [
  'IMAGE_UNPARSEABLE',
  'IMAGE_TOO_LARGE',
  'UNSUPPORTED_MEDIA',
  'FACE_DETECTED',
  'PII_DETECTED',
  'NOT_INANIMATE',
  'UNSAFE_CONTENT',
  'VERSION_CONFLICT',
  'IDEMPOTENCY_IN_PROGRESS',
  'IDEMPOTENCY_KEY_REUSED',
  'SESSION_ACTIVE',
  'SESSION_ENDED',
  'ITEM_NOT_OWNED',
  'SAME_ITEM',
  'FUSION_LIMIT',
  'TRADE_STALE',
  'USER_NOT_FOUND',
  'RATE_LIMITED',
  'AI_TIMEOUT',
  'AI_UNAVAILABLE',
  'BUDGET_EXCEEDED',
  'VALIDATION_ERROR',
  'UNAUTHORIZED',
  'FORBIDDEN',
  'INTERNAL',
] as const;

export type KnownProblemCode = (typeof PROBLEM_CODES)[number];

export function isKnownCode(code: string): code is KnownProblemCode {
  return (PROBLEM_CODES as readonly string[]).includes(code);
}

/** An `application/problem+json` body raised as an error. Unknown codes are kept as they arrived. */
export class Problem extends Error {
  readonly type: string;
  readonly title: string;
  readonly status: number;
  readonly code: string;
  readonly detail: string | null;
  readonly retryable: boolean;
  readonly requestId: string | null;
  readonly sessionId: string | null;

  constructor(body: ProblemBody) {
    super(body.title);
    this.name = 'Problem';
    this.type = body.type;
    this.title = body.title;
    this.status = body.status;
    this.code = body.code;
    this.detail = body.detail ?? null;
    this.retryable = body.retryable;
    this.requestId = body.request_id ?? null;
    this.sessionId = body.session_id ?? null;
  }

  static make(code: string, status: number, title: string, extra: Partial<ProblemBody> = {}): Problem {
    return new Problem({
      type: `https://mobiclues.app/errors/${code}`,
      title,
      status,
      code,
      retryable: false,
      ...extra,
    });
  }

  static fromBody(raw: unknown, status: number, requestId: string | null): Problem {
    if (isProblemBody(raw)) {
      return new Problem(raw);
    }
    return Problem.make(`HTTP_${status}`, status, 'Unexpected response', { request_id: requestId });
  }
}

export function isProblemBody(raw: unknown): raw is ProblemBody {
  if (typeof raw !== 'object' || raw === null) return false;
  const value = raw as Record<string, unknown>;
  return (
    typeof value.type === 'string' &&
    typeof value.title === 'string' &&
    typeof value.status === 'number' &&
    typeof value.code === 'string' &&
    typeof value.retryable === 'boolean'
  );
}

export function isProblem(error: unknown): error is Problem {
  return error instanceof Problem;
}

export type RecoveryAction =
  | { kind: 'backToCamera' }
  | { kind: 'refetchThenResubmit' }
  | { kind: 'keepWaiting' }
  | { kind: 'retrySameKey' }
  | { kind: 'showReveal' }
  | { kind: 'clearFusion' }
  | { kind: 'disableSend'; seconds: number }
  | { kind: 'offerMockMode' }
  | { kind: 'reauthenticate' }
  | { kind: 'showDetails' };

export interface UserFacingError {
  /** An English source string; screens pass it through i18n before display. */
  message: string;
  action: RecoveryAction;
  requestId: string | null;
  code: string | null;
}

function make(message: string, action: RecoveryAction, problem: Problem): UserFacingError {
  return { message, action, requestId: problem.requestId, code: problem.code };
}

function generic(code: string, requestId: string | null): string {
  if (requestId) return `Something went wrong (${code}, ${requestId}).`;
  return `Something went wrong (${code}).`;
}

/** Maps every problem code to the learner's next step. Mirrors UserFacingError.swift. */
export function present(problem: Problem): UserFacingError {
  switch (problem.code) {
    case 'FACE_DETECTED':
      return make('Objects only — retake it without people in the frame.', { kind: 'backToCamera' }, problem);
    case 'PII_DETECTED':
      return make(
        "There's personal information in this photo, like an ID or phone number. Try another angle.",
        { kind: 'backToCamera' },
        problem,
      );
    case 'NOT_INANIMATE':
      return make('Retake it without a person or a pet in frame.', { kind: 'backToCamera' }, problem);
    case 'IMAGE_UNPARSEABLE':
    case 'IMAGE_TOO_LARGE':
    case 'UNSUPPORTED_MEDIA':
      return make("That photo couldn't be read. Try taking it again.", { kind: 'backToCamera' }, problem);
    case 'UNSAFE_CONTENT':
      return make("That photo can't be used.", { kind: 'backToCamera' }, problem);
    case 'VERSION_CONFLICT':
      return make('', { kind: 'refetchThenResubmit' }, problem);
    case 'IDEMPOTENCY_IN_PROGRESS':
      return make('', { kind: 'keepWaiting' }, problem);
    case 'AI_TIMEOUT':
    case 'AI_UNAVAILABLE':
      return make('The agents are taking too long. Try again?', { kind: 'retrySameKey' }, problem);
    case 'SESSION_ENDED':
      return make('', { kind: 'showReveal' }, problem);
    case 'ITEM_NOT_OWNED':
      return make("That item isn't in your inventory.", { kind: 'clearFusion' }, problem);
    case 'SAME_ITEM':
      return make('Choose two different items.', { kind: 'clearFusion' }, problem);
    case 'FUSION_LIMIT':
      return make("You've already fused this round.", { kind: 'clearFusion' }, problem);
    case 'RATE_LIMITED':
      return make('Slow down a moment.', { kind: 'disableSend', seconds: 10 }, problem);
    case 'BUDGET_EXCEEDED':
      return make("The server has reached today's AI limit.", { kind: 'offerMockMode' }, problem);
    case 'UNAUTHORIZED':
      return make('', { kind: 'reauthenticate' }, problem);
    case 'FORBIDDEN':
      return make('That action is for admins.', { kind: 'showDetails' }, problem);
    default:
      return make(generic(problem.code, problem.requestId), { kind: 'showDetails' }, problem);
  }
}

/** Learner-facing reason why the phone refused a photo before upload. */
export class PrivacyRejection extends Error {
  constructor(
    readonly reason:
      | { kind: 'unparseable' }
      | { kind: 'metadataRemained'; field: string }
      | { kind: 'faceDetected'; count: number }
      | { kind: 'piiDetected'; pattern: string },
    /** Sanitised preview only. The original capture is never kept here. */
    readonly previewUri: string | null,
  ) {
    super(reason.kind);
    this.name = 'PrivacyRejection';
  }

  get learnerMessage(): string {
    switch (this.reason.kind) {
      case 'faceDetected':
        return 'A face was found — MobiClues only accepts objects.';
      case 'piiDetected':
        return "There's personal information in this photo. Try another angle.";
      case 'unparseable':
        return "That photo couldn't be read. Try taking it again.";
      case 'metadataRemained':
        return "That photo couldn't be made private. Try taking it again.";
    }
  }
}

/** One line for any error, matching AppError.describe in the Swift app. */
export function describeError(error: unknown): string {
  if (error instanceof Problem) {
    if (error.code === 'AI_UNAVAILABLE' || error.code === 'AI_TIMEOUT' || error.code === 'VALIDATION_ERROR') {
      return error.title;
    }
    const facing = present(error);
    return facing.message === '' ? error.title : facing.message;
  }
  if (error instanceof PrivacyRejection) return error.learnerMessage;
  if (error instanceof Error) return error.message;
  return String(error);
}
