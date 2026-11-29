import { newKey } from '../api/idempotency';
import { describeError } from '../api/problem';
import type { Trade, TradeAction } from '../api/types';
import { t } from '../i18n';
import type { AppEnvironment } from './environment';
import { Empty, failed, Loaded, Loading, Observable, type ScreenState } from './observable';

export type ReturnChoice = { kind: 'unset' } | { kind: 'gift' } | { kind: 'item'; id: string };

export function canSendOffer(friendCode: string, offeredItemId: string | null, choice: ReturnChoice): boolean {
  return friendCode.trim().length >= 6 && offeredItemId !== null && choice.kind !== 'unset';
}

/** Trades with other friend codes. Ports TradesModel.swift. */
export class TradesModel extends Observable {
  trades: Trade[] = [];
  state: ScreenState = Loading;
  offerError: string | null = null;

  constructor(private readonly env: AppEnvironment) {
    super();
  }

  get incomingCount(): number {
    const me = this.env.user?.id;
    if (!me) return 0;
    return this.trades.filter((tr) => tr.status === 'open' && tr.to_user_id === me).length;
  }

  clear() {
    this.trades = [];
    this.state = Loading;
    this.changed();
  }

  async reload() {
    const block = this.env.accessBlock;
    if (block) {
      this.state = failed(block);
      this.changed();
      return;
    }
    try {
      this.trades = await this.env.client.trades(null);
      this.state = this.trades.length === 0 ? Empty : Loaded;
    } catch (error) {
      this.state = failed(t(describeError(error)));
    }
    this.changed();
  }

  async offer(friendCode: string, offeredItemId: string, requestedItemId: string | null): Promise<boolean> {
    const block = this.env.accessBlock;
    if (block) {
      this.offerError = block;
      this.changed();
      return false;
    }
    try {
      await this.env.client.offerTrade(
        {
          to_friend_code: friendCode.trim().toUpperCase(),
          offered_item_id: offeredItemId,
          requested_item_id: requestedItemId,
        },
        newKey(),
      );
      this.offerError = null;
      await this.reload();
      return true;
    } catch (error) {
      this.offerError = t(describeError(error));
      this.changed();
      return false;
    }
  }

  async respond(trade: Trade, action: TradeAction) {
    const block = this.env.accessBlock;
    if (block) {
      this.offerError = block;
      this.changed();
      return;
    }
    try {
      await this.env.client.respond(trade.id, action, newKey());
      await this.reload();
    } catch (error) {
      this.offerError = t(describeError(error));
      this.changed();
    }
  }

  clearOfferError() {
    this.offerError = null;
    this.changed();
  }
}
