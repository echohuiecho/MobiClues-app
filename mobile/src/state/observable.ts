import { useSyncExternalStore } from 'react';

/**
 * A minimal stand-in for Swift's @Observable. Models call `changed()` after they mutate,
 * and `useObserved` re-renders any component that reads them.
 */
export class Observable {
  private listeners = new Set<() => void>();
  private version = 0;

  readonly subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  readonly snapshot = () => this.version;

  protected changed() {
    this.version += 1;
    for (const listener of this.listeners) listener();
  }
}

export function useObserved<T extends Observable>(model: T): T {
  useSyncExternalStore(model.subscribe, model.snapshot, model.snapshot);
  return model;
}

export type ScreenState =
  | { kind: 'loading' }
  | { kind: 'empty' }
  | { kind: 'loaded' }
  | { kind: 'failed'; message: string };

export const Loading: ScreenState = { kind: 'loading' };
export const Empty: ScreenState = { kind: 'empty' };
export const Loaded: ScreenState = { kind: 'loaded' };
export const failed = (message: string): ScreenState => ({ kind: 'failed', message });
