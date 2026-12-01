import { describeError } from '../api/problem';
import type { Item, ItemDetail } from '../api/types';
import { t } from '../i18n';
import type { AppEnvironment } from './environment';
import { Empty, failed, Loaded, Loading, Observable, type ScreenState } from './observable';

/** The player's items, fusion selection, and the open item detail. Ports InventoryModel.swift. */
export class InventoryModel extends Observable {
  items: Item[] = [];
  state: ScreenState = Loading;
  fuseMode = false;
  selected: string[] = [];
  detail: ItemDetail | null = null;
  detailState: ScreenState = Loading;

  constructor(private readonly env: AppEnvironment, private readonly sessionId: () => string | undefined) {
    super();
  }

  get canFuse(): boolean {
    return this.selected.length === 2 && new Set(this.selected).size === 2;
  }

  async reload() {
    const sessionId = this.sessionId();
    const block = this.env.accessBlock;
    if (block) {
      if (this.items.length === 0) this.state = failed(block);
      this.changed();
      return;
    }
    if (this.items.length === 0) {
      this.state = Loading;
      this.changed();
    }
    try {
      const collected: Item[] = [];
      let cursor: string | null = null;
      do {
        const page = await this.env.client.inventory(cursor, sessionId);
        collected.push(...page.items);
        cursor = page.next;
      } while (cursor);
      if (this.sessionId() !== sessionId) return;
      this.items = collected;
      this.state = collected.length === 0 ? Empty : Loaded;
    } catch (error) {
      if (this.sessionId() !== sessionId) return;
      this.state = failed(t(describeError(error)));
    }
    this.changed();
  }

  async loadDetail(id: string) {
    this.detailState = Loading;
    this.changed();
    try {
      this.detail = await this.env.client.item(id);
      this.detailState = Loaded;
    } catch (error) {
      this.detail = null;
      this.detailState = failed(t(describeError(error)));
    }
    this.changed();
  }

  /** Throws the item away on the server. Returns null on success, or a learner-facing error. */
  async discard(id: string): Promise<string | null> {
    try {
      await this.env.client.discardItem(id);
      this.items = this.items.filter((i) => i.id !== id);
      this.selected = this.selected.filter((s) => s !== id);
      if (this.detail?.id === id) {
        this.detail = null;
        this.detailState = Empty;
      }
      if (this.items.length === 0) this.state = Empty;
      this.changed();
      return null;
    } catch (error) {
      return t(describeError(error));
    }
  }

  toggle(id: string) {
    const index = this.selected.indexOf(id);
    if (index >= 0) {
      this.selected = this.selected.filter((s) => s !== id);
    } else if (this.selected.length < 2) {
      this.selected = [...this.selected, id];
    } else {
      this.selected = [...this.selected.slice(1), id];
    }
    this.changed();
  }

  setFuseMode(on: boolean) {
    this.fuseMode = on;
    if (!on) this.selected = [];
    this.changed();
  }

  clearSelection() {
    this.selected = [];
    this.fuseMode = false;
    this.changed();
  }

  clear() {
    this.detail = null;
    this.items = [];
    this.state = Loading;
    this.clearSelection();
  }

  item(id: string): Item | undefined {
    return this.items.find((i) => i.id === id);
  }
}
