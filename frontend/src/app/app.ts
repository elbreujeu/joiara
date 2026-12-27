import { Router, type RouteHandler } from "../core/router";
import { appStore, isStartupGateActive } from "./state";
import { createShell, type Tab } from "./shell";
import { renderStartupPage } from "../features/startup/startup-page";
import { renderLoginPage } from "../features/login/login-page";
import { renderHomePage } from "../features/home/home-page";
import { renderChatPage } from "../features/chat/chat-page";
import { renderMePage } from "../features/me/me-page";
import { renderSettingsPage } from "../features/settings/settings-page";
import { renderNotFoundPage } from "../features/not-found/not-found-page";

export function initApp(root: HTMLElement): void {
  const shell = createShell(root);
  const router = new Router();

  function withShell(tab: Tab | null, handler: RouteHandler): RouteHandler {
    return async (ctx) => {
      if (isStartupGateActive(appStore.getState()) && ctx.path !== "/startup") {
        router.navigate("/startup", { replace: true });
        return;
      }
      shell.setActiveTab(tab);
      await handler(ctx);
    };
  }

  router.add(
    "/",
    withShell(null, () => {
      router.navigate("/startup", { replace: true });
    }),
  );
  router.add(
    "/startup",
    withShell(null, () => {
      renderStartupPage(shell.main, router);
    }),
  );
  router.add(
    "/login",
    withShell(null, () => {
      renderLoginPage(shell.main);
    }),
  );
  router.add(
    "/home",
    withShell("home", () => {
      renderHomePage(shell.main);
    }),
  );
  router.add(
    "/chat",
    withShell("chat", () => {
      renderChatPage(shell.main);
    }),
  );
  router.add(
    "/my",
    withShell("me", () => {
      renderMePage(shell.main);
    }),
  );
  router.add(
    "/my/settings",
    withShell("me", () => {
      renderSettingsPage(shell.main);
    }),
  );
  router.setNotFound(
    withShell(null, (ctx) => {
      renderNotFoundPage(shell.main, ctx.path);
    }),
  );

  router.start();
}
