import { describe, expect, it, vi } from "vitest";
import { createStore } from "./store";

describe("Store", () => {
  it("gets initial state and updates with partial patches", () => {
    const store = createStore({ count: 0, name: "a" });
    store.setState({ count: 1 });
    expect(store.getState()).toEqual({ count: 1, name: "a" });
  });

  it("supports functional updates", () => {
    const store = createStore({ count: 2 });
    store.setState((state) => ({ count: state.count + 3 }));
    expect(store.getState().count).toBe(5);
  });

  it("notifies subscribers with next and previous state", () => {
    const store = createStore({ count: 0 });
    const listener = vi.fn();
    const unsubscribe = store.subscribe(listener);
    store.setState({ count: 1 });
    expect(listener).toHaveBeenCalledTimes(1);
    expect(listener).toHaveBeenCalledWith({ count: 1 }, { count: 0 });

    unsubscribe();
    store.setState({ count: 2 });
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("does not notify on identical object state", () => {
    const store = createStore({ count: 0 });
    const listener = vi.fn();
    store.subscribe(listener);
    store.setState((state) => state);
    expect(listener).not.toHaveBeenCalled();
  });
});
