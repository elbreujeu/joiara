import { Router, type RouteHandler } from "../core/router";
import { appStore, isStartupGateActive } from "./state";
import { createShell, type Tab } from "./shell";
import { renderStartupPage } from "../features/startup/startup-page";
import { renderLoginPage } from "../features/login/login-page";
import { renderEmailLoginPage } from "../features/login/email-login-page";
import { renderEmailCodePage } from "../features/login/email-code-page";
import { renderPasswordPage } from "../features/login/password-page";
import { renderOAuthCallbackPage } from "../features/auth/oauth-callback-page";
import { renderSetupProfilePage } from "../features/auth/setup-profile-page";
import { renderHomePage } from "../features/home/home-page";
import { renderSearchPage } from "../features/search/search-page";
import { renderCharacterProfilePage } from "../features/characters/profile-page";
import {
  renderCharacterCreatePage,
  renderCharacterEditPage,
} from "../features/characters/create-edit-page";
import { renderChatPage } from "../features/chat/chat-page";
import { renderMePage } from "../features/me/me-page";
import { renderSettingsPage } from "../features/settings/settings-page";
import { renderAccountSettingsPage } from "../features/settings/account-settings-page";
import { renderNotFoundPage } from "../features/not-found/not-found-page";

interface RouteOptions {
  public?: boolean;
  guestOnly?: boolean;
}

export function initApp(root: HTMLElement): void {
  const shell = createShell(root);
  const router = new Router();

  function withRoute(
    tab: Tab | null,
    handler: RouteHandler,
    options: RouteOptions = {},
  ): RouteHandler {
    return async (ctx) => {
      const state = appStore.getState();

      if (isStartupGateActive(state) && ctx.path !== "/startup") {
        router.navigate("/startup", { replace: true });
        return;
      }

      if (!options.public && ctx.path !== "/startup") {
        if (!state.user) {
          router.navigate("/login", { replace: true });
          return;
        }
        if (state.user.profileSetupRequired && ctx.path !== "/setup-profile") {
          router.navigate("/setup-profile", { replace: true });
          return;
        }
      }

      if (options.guestOnly && state.user) {
        router.navigate(
          state.user.profileSetupRequired ? "/setup-profile" : "/home",
          { replace: true },
        );
        return;
      }

      shell.setActiveTab(tab);
      await handler(ctx);
    };
  }

  router.add(
    "/",
    withRoute(null, () => {
      router.navigate("/startup", { replace: true });
    }, { public: true }),
  );
  router.add(
    "/startup",
    withRoute(null, () => {
      renderStartupPage(shell.main, router);
    }, { public: true }),
  );
  router.add(
    "/login",
    withRoute(null, () => {
      renderLoginPage(shell.main, router);
    }, { public: true, guestOnly: true }),
  );
  router.add(
    "/login/email",
    withRoute(null, () => {
      renderEmailLoginPage(shell.main, router);
    }, { public: true, guestOnly: true }),
  );
  router.add(
    "/login/email-code",
    withRoute(null, () => {
      renderEmailCodePage(shell.main, router);
    }, { public: true, guestOnly: true }),
  );
  router.add(
    "/login/password",
    withRoute(null, () => {
      renderPasswordPage(shell.main, router);
    }, { public: true, guestOnly: true }),
  );
  router.add(
    "/auth/callback",
    withRoute(null, () => {
      renderOAuthCallbackPage(shell.main, router);
    }, { public: true }),
  );
  router.add(
    "/setup-profile",
    withRoute(null, () => {
      renderSetupProfilePage(shell.main, router);
    }),
  );
  router.add(
    "/home",
    withRoute("home", () => {
      renderHomePage(shell.main);
    }),
  );
  router.add(
    "/home/search",
    withRoute("home", () => {
      renderSearchPage(shell.main);
    }),
  );
  router.add(
    "/home/characters/:characterId",
    withRoute("home", (ctx) => {
      renderCharacterProfilePage(shell.main, router, ctx.params.characterId, {
        backHref: "/home",
      });
    }),
  );
  router.add(
    "/my/characters/:characterId",
    withRoute("me", (ctx) => {
      renderCharacterProfilePage(shell.main, router, ctx.params.characterId, {
        backHref: "/my",
      });
    }),
  );
  router.add(
    "/create",
    withRoute("home", () => {
      renderCharacterCreatePage(shell.main, router);
    }),
  );
  router.add(
    "/create/characters/:characterId/edit",
    withRoute("home", (ctx) => {
      renderCharacterEditPage(shell.main, router, ctx.params.characterId);
    }),
  );
  router.add(
    "/chat",
    withRoute("chat", () => {
      renderChatPage(shell.main);
    }),
  );
  router.add(
    "/my",
    withRoute("me", () => {
      renderMePage(shell.main, router);
    }),
  );
  router.add(
    "/my/settings",
    withRoute("me", () => {
      renderSettingsPage(shell.main, router);
    }),
  );
  router.add(
    "/my/settings/account",
    withRoute("me", () => {
      renderAccountSettingsPage(shell.main, router);
    }),
  );
  router.setNotFound(
    withRoute(null, (ctx) => {
      renderNotFoundPage(shell.main, ctx.path);
    }, { public: true }),
  );

  router.start();
}
