import "./styles/main.css";
import { renderBootError, renderBootLoading } from "./app/boot-screen";
import { initApp } from "./app/app";
import { appStore, bootApp } from "./app/state";

function registerServiceWorker(): void {
  if (!import.meta.env.PROD) return;
  if (!("serviceWorker" in navigator)) return;
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch((error) => {
      console.warn("Service worker registration failed", error);
    });
  });
}

async function start(): Promise<void> {
  const root = document.querySelector<HTMLDivElement>("#app");
  if (!root) throw new Error("#app root element missing");

  renderBootLoading(root);
  await bootApp();
  const state = appStore.getState();
  if (state.boot === "error") {
    renderBootError(root, state.bootError ?? "Unknown error", () => {
      void start();
    });
    return;
  }
  initApp(root);
}

registerServiceWorker();
void start();
