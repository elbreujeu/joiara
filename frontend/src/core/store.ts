export type Listener<T> = (state: T, previous: T) => void;
export type Unsubscribe = () => void;
export type StatePatch<T> = Partial<T> | ((state: T) => T);

export class Store<T extends object> {
  private state: T;
  private listeners = new Set<Listener<T>>();

  constructor(initial: T) {
    this.state = initial;
  }

  getState(): T {
    return this.state;
  }

  setState(patch: StatePatch<T>): void {
    const previous = this.state;
    const next =
      typeof patch === "function"
        ? (patch as (state: T) => T)(previous)
        : ({ ...previous, ...patch } as T);
    if (Object.is(next, previous)) return;
    this.state = next;
    for (const listener of [...this.listeners]) {
      listener(next, previous);
    }
  }

  subscribe(listener: Listener<T>): Unsubscribe {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }
}

export function createStore<T extends object>(initial: T): Store<T> {
  return new Store(initial);
}
