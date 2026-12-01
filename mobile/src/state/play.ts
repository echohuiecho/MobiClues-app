import { newKey, keyFrom, type IdempotencyKey } from '../api/idempotency';
import { describeError, isProblem, present, PrivacyRejection, type UserFacingError } from '../api/problem';
import type { TutoringOptions, Clue, Reveal, SanitizedPhoto, Session, TurnResult } from '../api/types';
import { appAudio } from '../audio/audio';
import { t } from '../i18n';
import { preparePhoto } from '../privacy/sanitize';
import type { AppEnvironment } from './environment';
import { Observable } from './observable';

export type TurnKind = 'capture' | 'fuse' | 'evaluate' | 'guess' | 'message' | 'end';

export type Phase =
  | { kind: 'idle' }
  | { kind: 'working'; turn: TurnKind; startedAt: number }
  | { kind: 'needsResubmit'; message: string }
  | { kind: 'backToCamera'; message: string }
  | { kind: 'failed'; error: UserFacingError };

export type CaptureStep =
  | { kind: 'preparing' }
  | { kind: 'camera' }
  | { kind: 'reviewing'; photo: SanitizedPhoto }
  | { kind: 'rejected'; message: string; previewUri: string | null };

type Pending =
  | { kind: 'capture'; photo: SanitizedPhoto; key: IdempotencyKey }
  | { kind: 'fuse'; a: string; b: string; key: IdempotencyKey }
  | { kind: 'evaluate'; itemId: string; text: string | null; key: IdempotencyKey }
  | { kind: 'guess'; text: string; reason: string | null; key: IdempotencyKey }
  | { kind: 'message'; text: string; itemId: string | null; key: IdempotencyKey; options?: TutoringOptions }
  | { kind: 'final'; itemId: string; key: IdempotencyKey }
  | { kind: 'end'; key: IdempotencyKey };

const IDLE: Phase = { kind: 'idle' };

export function uiError(message: string, code: string | null = null): UserFacingError {
  return { message, action: { kind: 'showDetails' }, requestId: null, code };
}

/** The turn state machine for one session. Ports PlayModel.swift. */
export class PlayModel extends Observable {
  session: Session | null = null;
  sessionStartedAt: number | null = null;
  tradeIdsAtStart = new Set<string>();
  phase: Phase = IDLE;
  isStarting = false;
  captureStep: CaptureStep | null = null;
  turnResult: TurnResult | null = null;
  fusionResult: TurnResult | null = null;
  artifactReveal: Reveal | null = null;
  /** The turn that found the artifact. It stays set until the player opens the reveal. */
  winningTurn: TurnResult | null = null;
  isOpeningReveal = false;
  showJournal = false;
  guessNote: string | null = null;
  sendDisabledUntil: number | null = null;
  outboxPending = false;
  waitingPhotoUri: string | null = null;
  selectedTrack: string | null = null;
  onSessionChanged: (() => void) | null = null;
  onTurnFinished: (() => void) | null = null;
  onFusionRejected: (() => void) | null = null;

  private inFlight: Promise<void> | null = null;
  private pending: Pending | null = null;
  private pendingPhoto: SanitizedPhoto | null = null;

  constructor(private readonly env: AppEnvironment) {
    super();
  }

  get celebrateWin(): boolean {
    return this.winningTurn !== null;
  }

  get sendsArePaused(): boolean {
    if (this.phase.kind === 'working') return true;
    return this.sendDisabledUntil !== null && this.sendDisabledUntil > Date.now();
  }

  set(patch: Partial<Pick<PlayModel, 'captureStep' | 'turnResult' | 'fusionResult' | 'artifactReveal' | 'showJournal' | 'guessNote' | 'selectedTrack' | 'phase'>>) {
    Object.assign(this, patch);
    this.changed();
  }

  leaveAccount() {
    Object.assign(this, {
      session: null,
      sessionStartedAt: null,
      tradeIdsAtStart: new Set<string>(),
      phase: IDLE,
      captureStep: null,
      turnResult: null,
      fusionResult: null,
      artifactReveal: null,
      winningTurn: null,
      isOpeningReveal: false,
      guessNote: null,
      pending: null,
      showJournal: false,
      sendDisabledUntil: null,
      outboxPending: false,
      waitingPhotoUri: null,
      pendingPhoto: null,
    });
    this.changed();
  }

  async restoreActiveSession() {
    if (this.session || this.isStarting) return;
    try {
      const existing = await this.env.client.activeSession();
      if (existing && !this.session && !this.isStarting) await this.adopt(existing, true);
    } catch {
      // No server yet; the home screen shows the access notice.
    }
  }

  async refreshSelectedSession() {
    const selected = this.session;
    if (!selected || this.inFlight || this.isStarting) return;
    try {
      const current = await this.env.client.session(selected.id);
      if (this.session !== selected || this.inFlight || this.isStarting) return;
      if (current.version !== selected.version) {
        this.session = current;
        this.changed();
      }
    } catch (error) {
      if (this.session === selected && isProblem(error) && error.status === 404) {
        this.leaveAccount();
        this.onSessionChanged?.();
        await this.env.outbox.forgetSession(selected.id);
      }
    }
  }

  async showFinalReveal() {
    const session = this.session;
    if (!session || session.status === 'active' || this.isOpeningReveal) return;
    this.isOpeningReveal = true;
    this.changed();
    try {
      const reveal = await this.env.client.endSession(session.id, newKey());
      if (this.session?.id === session.id) this.artifactReveal = reveal;
    } catch (error) {
      this.phase = { kind: 'failed', error: this.failure(error) };
    } finally {
      this.isOpeningReveal = false;
      this.changed();
    }
  }

  async openSession(id: string) {
    await this.waitUntilIdle();
    const selected = await this.env.client.session(id);
    await this.adopt(selected, true);
    this.onTurnFinished?.();
  }

  async start(theme: string): Promise<boolean> {
    if (this.isStarting || this.inFlight || this.blocked()) return false;
    this.isStarting = true;
    this.changed();
    try {
      const created = await this.env.client.startSession(theme, null, newKey(), 'learning_v1');
      await this.adopt(created, true);
      this.phase = IDLE;
      this.onTurnFinished?.();
      return true;
    } catch (error) {
      this.phase = { kind: 'failed', error: this.failure(error) };
      return false;
    } finally {
      this.isStarting = false;
      this.changed();
    }
  }

  beginCapture() {
    if (this.blocked()) return;
    this.captureStep = { kind: 'camera' };
    this.changed();
  }

  /** Runs the privacy pipeline on a photo from the camera or the library. */
  async review(uri: string, fromCamera: boolean) {
    this.captureStep = { kind: 'preparing' };
    this.changed();
    try {
      const photo = await preparePhoto(uri, {}, fromCamera);
      this.captureStep = { kind: 'reviewing', photo };
    } catch (error) {
      if (error instanceof PrivacyRejection) {
        this.captureStep = { kind: 'rejected', message: t(error.learnerMessage), previewUri: error.previewUri };
      } else {
        this.captureStep = { kind: 'rejected', message: t(describeError(error)), previewUri: null };
      }
    }
    this.changed();
  }

  submit(photo: SanitizedPhoto, key: IdempotencyKey = newKey()) {
    this.pendingPhoto = photo;
    this.captureStep = null;
    this.launch('capture', { kind: 'capture', photo, key }, async () => {
      const session = this.session;
      if (!session) return;
      const kept = await this.env.outbox.enqueue({
        id: key,
        sessionId: session.id,
        version: session.version,
        jpegUri: photo.uri,
        sha256: photo.sha256,
        width: photo.width,
        height: photo.height,
        checks: photo.checks,
        createdAt: new Date().toISOString(),
      });
      const sendable = { ...photo, uri: kept.jpegUri };
      const result = await this.env.client.capture(session.id, sendable, session.version, key);
      await this.env.outbox.remove(key);
      this.outboxPending = false;
      this.waitingPhotoUri = null;
      await this.apply(result, 'turn');
    });
  }

  fuse(itemA: string, itemB: string, key: IdempotencyKey = newKey()) {
    if (itemA === itemB) {
      this.onFusionRejected?.();
      this.phase = {
        kind: 'failed',
        error: { message: t('Choose two different items.'), action: { kind: 'clearFusion' }, requestId: null, code: 'SAME_ITEM' },
      };
      this.changed();
      return;
    }
    this.launch('fuse', { kind: 'fuse', a: itemA, b: itemB, key }, async () => {
      await this.restoreActiveSession();
      const session = this.session;
      if (!session) return;
      const result = await this.env.client.fuse(session.id, itemA, itemB, session.version, key);
      await this.apply(result, 'fusion');
    });
  }

  evaluate(itemId: string, text: string | null, key: IdempotencyKey = newKey()) {
    this.launch('evaluate', { kind: 'evaluate', itemId, text, key }, async () => {
      const session = this.session;
      if (!session) return;
      const result = await this.env.client.evaluate(session.id, itemId, text, session.version, key);
      await this.apply(result, 'turn');
    });
  }

  send(text: string, itemId: string | null = null, key: IdempotencyKey = newKey(), options?: TutoringOptions) {
    this.launch('message', { kind: 'message', text, itemId, key, options }, async () => {
      const session = this.session;
      if (!session) return;
      await this.env.client.sendMessage(session.id, text, itemId, key, session.learning
        ? { ...options, session_version: session.version } : undefined);
      if (session.learning) this.session = await this.env.client.session(session.id);
      this.phase = IDLE;
      this.onTurnFinished?.();
    });
  }

  guess(text: string, reason: string | null, key: IdempotencyKey = newKey()) {
    this.launch('guess', { kind: 'guess', text, reason, key }, async () => {
      const session = this.session;
      if (!session) return;
      const result = await this.env.client.guess(session.id, text, reason, session.version, key);
      this.session = result.session;
      if (result.reveal) {
        this.closeSession(result.reveal);
      } else {
        appAudio.play('wrongAnswer');
        this.guessNote = result.messages.at(-1)?.text ?? t('Not this time.');
        this.phase = IDLE;
      }
      this.onTurnFinished?.();
    });
  }

  submitFinal(itemId: string, key: IdempotencyKey = newKey()) {
    const session = this.session;
    if (session?.learning?.phase !== 'final_submission') return;
    this.launch('end', { kind: 'final', itemId, key }, async () => {
      const reveal = await this.env.client.submitFinal(session.id, itemId, session.version, key);
      this.closeSession(reveal);
      this.onTurnFinished?.();
    });
  }

  end(key: IdempotencyKey = newKey()) {
    this.launch('end', { kind: 'end', key }, async () => {
      const session = this.session;
      if (!session) return;
      const reveal = await this.env.client.endSession(session.id, key);
      this.closeSession(reveal);
    });
  }

  /** Sends the last request again with the same idempotency key. */
  retryLast() {
    const pending = this.pending;
    if (!pending) return;
    switch (pending.kind) {
      case 'capture':
        return this.submit(pending.photo, pending.key);
      case 'fuse':
        return this.fuse(pending.a, pending.b, pending.key);
      case 'evaluate':
        return this.evaluate(pending.itemId, pending.text, pending.key);
      case 'guess':
        return this.guess(pending.text, pending.reason, pending.key);
      case 'message':
        return this.send(pending.text, pending.itemId, pending.key, pending.options);
      case 'final':
        return this.submitFinal(pending.itemId, pending.key);
      case 'end':
        return this.end(pending.key);
    }
  }

  dismissFailure() {
    if (this.phase.kind === 'failed' || this.phase.kind === 'needsResubmit' || this.phase.kind === 'backToCamera') {
      this.phase = IDLE;
      this.changed();
    }
  }

  refreshOutbox() {
    const entry = this.session ? this.env.outbox.pending(this.session.id) : null;
    this.outboxPending = entry !== null;
    this.waitingPhotoUri = entry?.jpegUri ?? null;
    this.changed();
  }

  async discardOutbox() {
    const entry = this.session ? this.env.outbox.pending(this.session.id) : null;
    if (entry) await this.env.outbox.remove(entry.id);
    this.outboxPending = false;
    this.waitingPhotoUri = null;
    this.changed();
  }

  async resumeOutbox() {
    const entry = this.session ? this.env.outbox.pending(this.session.id) : null;
    if (!entry || !this.session) {
      this.outboxPending = entry !== null;
      this.changed();
      return;
    }
    const photo: SanitizedPhoto = {
      uri: entry.jpegUri,
      width: entry.width,
      height: entry.height,
      sha256: entry.sha256,
      checks: entry.checks,
    };
    this.submit(photo, keyFrom(entry.id));
  }

  waitUntilIdle(): Promise<void> {
    return this.inFlight ?? Promise.resolve();
  }

  /** Fetches the reveal while the win screen stays up, so the cover swaps content instead of closing. */
  async acknowledgeWin() {
    if (!this.winningTurn || this.isOpeningReveal) return;
    this.isOpeningReveal = true;
    this.changed();
    try {
      await this.finishBecauseEnded();
    } finally {
      this.winningTurn = null;
      this.isOpeningReveal = false;
      this.changed();
    }
  }

  private async remember(clue: Clue | null | undefined) {
    if (!clue) return;
    try {
      await this.env.outbox.record(clue, null, null, this.session?.id);
    } catch {
      // The journal is local convenience; a write failure must not stop the turn.
    }
  }

  private async adopt(session: Session, refreshBaseline: boolean) {
    const changedSession = this.session?.id !== session.id;
    if (changedSession) {
      this.leaveAccount();
      this.onSessionChanged?.();
    }
    this.session = session;
    this.refreshOutbox();
    await this.remember(session.current_clue);
    if (this.sessionStartedAt === null || changedSession || refreshBaseline) {
      this.sessionStartedAt = session.started_at ? Date.parse(session.started_at) : Date.now();
      if (session.learning) { this.changed(); return; }
      try {
        const trades = await this.env.client.trades(null);
        this.tradeIdsAtStart = new Set(trades.map((tr) => tr.id));
      } catch {
        this.tradeIdsAtStart = new Set();
      }
    }
    this.changed();
  }

  private async apply(result: TurnResult, presentation: 'turn' | 'fusion') {
    this.session = result.session;
    await this.remember(result.session.current_clue);
    if (result.clue) {
      try {
        await this.env.outbox.record(result.clue, result.item?.id ?? null, result.item?.title ?? null, result.session.id);
      } catch {
        // See remember().
      }
    }
    const won = result.session.status === 'won';
    const ended = result.session.status !== 'active';
    if (won) {
      this.winningTurn = result;
      appAudio.play('win');
    } else if (!result.session.learning) {
      if (presentation === 'turn') this.turnResult = result;
      else this.fusionResult = result;
    }
    this.phase = IDLE;
    this.changed();
    this.onTurnFinished?.();
    if (!won && ended) await this.finishBecauseEnded();
  }

  private closeSession(reveal: Reveal) {
    this.artifactReveal = reveal;
    this.session = null;
    this.sessionStartedAt = null;
    this.phase = IDLE;
    this.changed();
  }

  private blocked(): boolean {
    const message = this.env.accessBlock;
    if (!message) return false;
    this.phase = { kind: 'failed', error: uiError(message) };
    this.changed();
    return true;
  }

  private launch(turn: TurnKind, pending: Pending, body: () => Promise<void>) {
    if (this.inFlight) return;
    this.pending = pending;
    this.phase = { kind: 'working', turn, startedAt: Date.now() };
    this.changed();
    const task = (async () => {
      try {
        await body();
        if (this.phase.kind === 'working') this.phase = IDLE;
      } catch (error) {
        await this.handle(error, turn);
      } finally {
        this.inFlight = null;
        this.changed();
      }
    })();
    this.inFlight = task;
  }

  private async handle(error: unknown, turn: TurnKind) {
    if (!isProblem(error)) {
      this.phase = { kind: 'failed', error: this.failure(error) };
      if (turn === 'capture') this.refreshOutbox();
      return;
    }
    if (this.pending?.kind === 'capture' && error.code === 'VALIDATION_ERROR' && error.status === 409) {
      await this.env.outbox.remove(this.pending.key);
      this.refreshOutbox();
      this.phase = { kind: 'failed', error: uiError(t(error.title), error.code) };
      return;
    }
    const facing = present(error);
    const message = facing.message ? t(facing.message) : '';
    switch (facing.action.kind) {
      case 'backToCamera':
        this.phase = { kind: 'backToCamera', message };
        this.captureStep = { kind: 'rejected', message, previewUri: this.pendingPhoto?.uri ?? null };
        if (turn === 'capture' && this.pending?.kind === 'capture') await this.env.outbox.remove(this.pending.key);
        this.refreshOutbox();
        return;
      case 'refetchThenResubmit': {
        const id = this.session?.id;
        if (id) {
          try {
            this.session = await this.env.client.session(id);
          } catch {
            // Keep the old copy; the resend will fail again with a clearer reason.
          }
        }
        this.phase = { kind: 'needsResubmit', message: message || t('The session moved on. Send it again?') };
        return;
      }
      case 'keepWaiting':
        this.phase = { kind: 'working', turn, startedAt: Date.now() };
        return;
      case 'showReveal':
        await this.finishBecauseEnded();
        return;
      case 'reauthenticate':
        this.phase = { kind: 'failed', error: uiError(t('Sign in again to continue your session.'), 'UNAUTHORIZED') };
        return;
      case 'clearFusion':
        this.onFusionRejected?.();
        this.phase = { kind: 'failed', error: { ...facing, message } };
        return;
      case 'disableSend':
        this.sendDisabledUntil = Date.now() + facing.action.seconds * 1000;
        this.phase = { kind: 'failed', error: { ...facing, message } };
        return;
      default:
        if (turn === 'capture') this.refreshOutbox();
        this.phase = { kind: 'failed', error: { ...facing, message } };
    }
  }

  private async finishBecauseEnded() {
    const session = this.session;
    if (!session) {
      this.showJournal = true;
      this.phase = IDLE;
      this.changed();
      return;
    }
    this.session = null;
    this.sessionStartedAt = null;
    try {
      this.closeSession(await this.env.client.endSession(session.id, newKey()));
    } catch {
      this.showJournal = true;
      this.phase = {
        kind: 'failed',
        error: {
          message: t('This session has ended. Your clues are still on this phone.'),
          action: { kind: 'showReveal' },
          requestId: null,
          code: 'SESSION_ENDED',
        },
      };
      this.changed();
    }
  }

  private failure(error: unknown): UserFacingError {
    if (isProblem(error)) {
      const facing = present(error);
      return { ...facing, message: t(facing.message) };
    }
    return uiError(t(describeError(error)));
  }
}
