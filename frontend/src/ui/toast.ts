import { h } from "../core/dom";

let container: HTMLElement | null = null;

function ensureContainer(): HTMLElement {
  if (!container || !container.isConnected) {
    container = h("div", { class: "toast-container", "aria-live": "polite" });
    document.body.appendChild(container);
  }
  return container;
}

export function toast(message: string, kind: "info" | "success" | "error" = "info"): void {
  const root = ensureContainer();
  const el = h("div", { class: `toast toast--${kind}`, role: "status" }, message);
  root.appendChild(el);
  window.setTimeout(() => {
    el.classList.add("toast--leaving");
    window.setTimeout(() => el.remove(), 220);
  }, 3200);
}
