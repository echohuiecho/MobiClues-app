import { newKey } from '../api/idempotency';
import { describeError } from '../api/problem';
import type { Message, Session, Trade } from '../api/types';
import { t } from '../i18n';
import type { AppEnvironment } from './environment';
import { Empty, failed, Loaded, Loading, Observable, type ScreenState } from './observable';

export type ChatEntry =
  | { id: string; date: string; kind: 'message'; message: Message }
  | { id: string; date: string; kind: 'trade'; trade: Trade };

export function timeline(messages: Message[], trades: Trade[]): ChatEntry[] {
  const entries: ChatEntry[] = [
    ...messages.map((m) => ({ id: `message-${m.id}`, date: m.created_at, kind: 'message' as const, message: m })),
    ...trades.map((tr) => ({ id: `trade-${tr.id}`, date: tr.created_at, kind: 'trade' as const, trade: tr })),
  ];
  return entries.sort((a, b) => Date.parse(a.date) - Date.parse(b.date));
}

/** Session chat, or the tutor's desk when no session is open. Ports ChatModel.swift. */
export class ChatModel extends Observable {
  private revision = 0;
  messages: Message[] = [];
  entries: ChatEntry[] = [];
  state: ScreenState = Loading;
  draft = '';
  attachedItemId: string | null = null;
  sending = false;
  sendError: string | null = null;
  composerOpen = false;

  constructor(private readonly env: AppEnvironment) {
    super();
  }

  set(patch: Partial<Pick<ChatModel, 'draft' | 'attachedItemId' | 'composerOpen' | 'sendError'>>) {
    Object.assign(this, patch);
    this.changed();
  }

  clear() {
    this.revision++;
    this.composerOpen = false;
    this.messages = [];
    this.entries = [];
    this.state = Empty;
    this.draft = '';
    this.attachedItemId = null;
    this.sendError = null;
    this.changed();
  }

  async reload(session: Session | null, startedAt: number | null, baselineTradeIds: Set<string>) {
    const revision = ++this.revision;
    const block = this.env.accessBlock;
    if (block) {
      if (this.messages.length === 0) this.state = failed(block);
      this.changed();
      return;
    }
    try {
      let batch = session
        ? await this.env.client.messages(session.id, null)
        : await this.env.client.deskMessages();
      const messages = [...batch.items];
      while (session?.learning && batch.next) {
        batch = await this.env.client.messages(session.id, batch.next);
        messages.push(...batch.items);
      }
      let trades: Trade[] = [];
      if (session && !session.learning) {
        try {
          trades = (await this.env.client.trades(null)).filter((trade) => {
            if (startedAt !== null && Date.parse(trade.created_at) >= startedAt) return true;
            return !baselineTradeIds.has(trade.id);
          });
        } catch {
          trades = [];
        }
      }
      if (revision !== this.revision) return;
      this.messages = messages.sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
      this.entries = timeline(this.messages, trades);
      this.state = this.entries.length === 0 ? Empty : Loaded;
    } catch (error) {
      if (revision !== this.revision) return;
      this.state = this.messages.length === 0 ? failed(t(describeError(error))) : Loaded;
    }
    this.changed();
  }

  sendDesk(text: string, itemId: string | null) {
    const block = this.env.accessBlock;
    if (block) {
      this.sendError = block;
      if (this.messages.length === 0) this.state = failed(block);
      this.changed();
      return;
    }
    if (this.sending) return;
    this.sending = true;
    this.sendError = null;
    this.changed();
    void (async () => {
      try {
        const sent = await this.env.client.sendDeskMessage(text, itemId, newKey());
        this.merge(sent);
        this.entries = timeline(this.messages, []);
        this.state = this.entries.length === 0 ? Empty : Loaded;
      } catch (error) {
        this.sendError = t(describeError(error));
        if (this.messages.length === 0) this.state = failed(this.sendError);
      } finally {
        this.sending = false;
        this.changed();
      }
    })();
  }

  merge(incoming: Message[]) {
    const seen = new Set(this.messages.map((m) => m.id));
    const next = [...this.messages];
    for (const message of incoming) {
      if (!seen.has(message.id)) {
        seen.add(message.id);
        next.push(message);
      }
    }
    this.messages = next.sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
  }
}
