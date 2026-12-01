import type { ClientChecks, Clue } from '../api/types';

export interface OutboxEntry {
  /** Also the idempotency key, so a resend after a crash is not scored twice. */
  id: string;
  sessionId: string;
  version: number;
  /** A sanitised JPEG kept in the app's documents folder. */
  jpegUri: string;
  sha256: string;
  width: number;
  height: number;
  checks: ClientChecks;
  createdAt: string;
}

export interface JournalEntry {
  sessionId?: string;
  id: string;
  clue: Clue;
  itemId: string | null;
  itemTitle: string | null;
  note: string;
  recordedAt: string;
}

export interface LocalState {
  outbox: OutboxEntry[];
  journal: JournalEntry[];
}

/** Where local-state.json lives. The app uses expo-file-system; tests use memory. */
export interface StateFile {
  read(): Promise<string | null>;
  write(text: string): Promise<void>;
  /** Moves a sanitised photo into durable storage and returns its new URI. */
  keepPhoto(id: string, uri: string): Promise<string>;
  dropPhoto(uri: string): Promise<void>;
}

/**
 * One JSON file holds the capture outbox and the on-device clue notes. Mirrors Outbox.swift.
 * Writes are serialised so two quick turns cannot interleave.
 */
export class Outbox {
  private state: LocalState = { outbox: [], journal: [] };
  private queue: Promise<unknown> = Promise.resolve();

  private constructor(private readonly file: StateFile) {}

  static async open(file: StateFile): Promise<Outbox> {
    const outbox = new Outbox(file);
    const text = await file.read();
    if (text) {
      const parsed = JSON.parse(text) as Partial<LocalState>;
      outbox.state = { outbox: parsed.outbox ?? [], journal: parsed.journal ?? [] };
    }
    return outbox;
  }

  private serial<T>(work: () => Promise<T>): Promise<T> {
    const next = this.queue.then(work, work);
    this.queue = next.catch(() => undefined);
    return next;
  }

  private persist(): Promise<void> {
    return this.file.write(JSON.stringify(this.state));
  }

  enqueue(entry: OutboxEntry): Promise<OutboxEntry> {
    return this.serial(async () => {
      const existing = this.state.outbox.find((e) => e.id === entry.id);
      const jpegUri = existing?.jpegUri ?? (await this.file.keepPhoto(entry.id, entry.jpegUri));
      const kept = { ...entry, jpegUri };
      this.state.outbox = [...this.state.outbox.filter((e) => e.id !== entry.id), kept];
      await this.persist();
      return kept;
    });
  }

  pending(sessionId?: string): OutboxEntry | null {
    return this.state.outbox.find(entry => !sessionId || entry.sessionId === sessionId) ?? null;
  }

  remove(id: string): Promise<void> {
    return this.serial(async () => {
      const entry = this.state.outbox.find((e) => e.id === id);
      this.state.outbox = this.state.outbox.filter((e) => e.id !== id);
      await this.persist();
      if (entry) await this.file.dropPhoto(entry.jpegUri);
    });
  }

  forgetSession(sessionId: string): Promise<void> {
    return this.serial(async () => {
      const photos = this.state.outbox.filter(entry => entry.sessionId === sessionId);
      this.state.outbox = this.state.outbox.filter(entry => entry.sessionId !== sessionId);
      this.state.journal = this.state.journal.filter(entry => entry.sessionId !== sessionId);
      await this.persist();
      for (const entry of photos) await this.file.dropPhoto(entry.jpegUri);
    });
  }

  clues(sessionId?: string): JournalEntry[] {
    return this.state.journal.filter(entry => !sessionId || entry.sessionId === sessionId).sort((a, b) => a.recordedAt.localeCompare(b.recordedAt));
  }

  record(clue: Clue, itemId: string | null, itemTitle: string | null, sessionId?: string): Promise<void> {
    return this.serial(async () => {
      const matchesClue = (entry: JournalEntry) => entry.sessionId === sessionId && entry.clue.dimension === clue.dimension && entry.clue.text === clue.text;
      const matching = this.state.journal.filter(matchesClue);
      const existing = matching.find(entry => entry.itemId === itemId) ??
        (itemId === null ? matching.at(-1) : matching.find(entry => entry.itemId === null));
      if (existing) {
        Object.assign(existing, {
          clue,
          itemId: itemId ?? existing.itemId,
          itemTitle: itemTitle ?? existing.itemTitle,
        });
      } else {
        const id = JSON.stringify([sessionId, itemId, clue.dimension, clue.text]);
        this.state.journal.push({ id, sessionId, clue, itemId, itemTitle, note: '', recordedAt: new Date().toISOString() });
      }
      await this.persist();
    });
  }

  updateNote(id: string, note: string): Promise<void> {
    return this.serial(async () => {
      const index = this.state.journal.findIndex((e) => e.id === id);
      if (index < 0) return;
      this.state.journal[index] = { ...this.state.journal[index], note };
      await this.persist();
    });
  }
}

/** For the web preview, which has no file system: state in AsyncStorage, photos left as blob URIs. */
export class KeyValueStateFile implements StateFile {
  constructor(
    private readonly store: { getItem(key: string): Promise<string | null>; setItem(key: string, value: string): Promise<void> },
    private readonly key = 'mobiclues.local-state',
  ) {}
  read() {
    return this.store.getItem(this.key);
  }
  write(text: string) {
    return this.store.setItem(this.key, text);
  }
  async keepPhoto(_id: string, uri: string) {
    return uri;
  }
  async dropPhoto() {}
}

export class MemoryStateFile implements StateFile {
  text: string | null = null;
  async read() {
    return this.text;
  }
  async write(text: string) {
    this.text = text;
  }
  async keepPhoto(_id: string, uri: string) {
    return uri;
  }
  async dropPhoto() {}
}
