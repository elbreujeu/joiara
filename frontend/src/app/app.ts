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
import { renderChatListPage } from "../features/chat/chat-list-page";
import { renderConversationPage } from "../features/chat/conversation-page";
import { renderMemoryPage } from "../features/chat/memory-page";
import { renderCustomMemoryPage } from "../features/chat/custom-memory-page";
import { renderIntimacyPage } from "../features/chat/intimacy-page";
import { renderMessageSearchPage } from "../features/chat/message-search-page";
import { renderPersonasPage, renderPersonaEditPage } from "../features/chat/personas-page";
import { renderPaywallPage } from "../features/economy/paywall-page";
import { renderMembershipPage } from "../features/economy/membership-page";
import {
  renderNotificationsPage,
  renderNotificationDetailPage,
} from "../features/engagement/notifications-page";
import { renderNotificationSettingsPage } from "../features/engagement/notification-settings-page";
import { renderSurveyPage } from "../features/engagement/survey-page";
import {
  renderMemoryReelsPage,
  renderMemoryReelViewerPage,
} from "../features/engagement/memory-reels-pages";
import { renderFeedbackPage } from "../features/settings/feedback-page";
import { renderAboutPage, renderLegalPage } from "../features/settings/about-legal-pages";
import { renderAdminPage } from "../features/admin/admin-page";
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

  // Home & characters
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

  // Chat
  router.add(
    "/chat",
    withRoute("chat", () => {
      renderChatListPage(shell.main, router);
    }),
  );
  router.add(
    "/chat/conversations/:chatId",
    withRoute(null, (ctx) => {
      renderConversationPage(shell.main, router, ctx.params.chatId);
    }),
  );
  router.add(
    "/chat/conversations/:chatId/search",
    withRoute(null, (ctx) => {
      renderMessageSearchPage(shell.main, router, ctx.params.chatId);
    }),
  );
  router.add(
    "/chat/conversations/:chatId/memory",
    withRoute(null, (ctx) => {
      renderMemoryPage(shell.main, router, ctx.params.chatId);
    }),
  );
  router.add(
    "/chat/conversations/:chatId/custom-memory",
    withRoute(null, (ctx) => {
      renderCustomMemoryPage(shell.main, router, ctx.params.chatId);
    }),
  );
  router.add(
    "/chat/conversations/:chatId/intimacy",
    withRoute(null, (ctx) => {
      renderIntimacyPage(shell.main, router, ctx.params.chatId);
    }),
  );
  router.add(
    "/chat/conversations/:chatId/memory-reels",
    withRoute(null, (ctx) => {
      renderMemoryReelsPage(shell.main, router, ctx.params.chatId);
    }),
  );
  router.add(
    "/chat/memory-reels/:memoryReelId",
    withRoute(null, (ctx) => {
      renderMemoryReelViewerPage(shell.main, router, ctx.params.memoryReelId);
    }),
  );

  // Engagement
  router.add(
    "/notifications",
    withRoute(null, () => {
      renderNotificationsPage(shell.main, router);
    }),
  );
  router.add(
    "/notifications/:recipientId",
    withRoute(null, (ctx) => {
      renderNotificationDetailPage(shell.main, router, ctx.params.recipientId);
    }),
  );
  router.add(
    "/survey",
    withRoute(null, () => {
      renderSurveyPage(shell.main, router);
    }),
  );
  router.add(
    "/legal/:page",
    withRoute(null, (ctx) => {
      renderLegalPage(shell.main, router, ctx.params.page);
    }, { public: true }),
  );
  router.add(
    "/admin",
    withRoute(null, () => {
      renderAdminPage(shell.main, router);
    }, { public: true }),
  );

  // Me, personas, settings
  router.add(
    "/my",
    withRoute("me", () => {
      renderMePage(shell.main, router);
    }),
  );
  router.add(
    "/my/paywall",
    withRoute("me", () => {
      renderPaywallPage(shell.main, router);
    }),
  );
  router.add(
    "/my/membership",
    withRoute("me", () => {
      renderMembershipPage(shell.main, router);
    }),
  );
  router.add(
    "/my/personas",
    withRoute("me", () => {
      renderPersonasPage(shell.main, router);
    }),
  );
  router.add(
    "/my/personas/new",
    withRoute("me", () => {
      renderPersonaEditPage(shell.main, router, null);
    }),
  );
  router.add(
    "/my/personas/:personaId/edit",
    withRoute("me", (ctx) => {
      renderPersonaEditPage(shell.main, router, ctx.params.personaId);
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
  router.add(
    "/my/settings/notifications",
    withRoute("me", () => {
      renderNotificationSettingsPage(shell.main, router);
    }),
  );
  router.add(
    "/my/settings/feedback",
    withRoute("me", () => {
      renderFeedbackPage(shell.main, router);
    }),
  );
  router.add(
    "/my/settings/about",
    withRoute("me", () => {
      renderAboutPage(shell.main, router);
    }),
  );
  router.setNotFound(
    withRoute(null, (ctx) => {
      renderNotFoundPage(shell.main, ctx.path);
    }, { public: true }),
  );

  router.start();
}
