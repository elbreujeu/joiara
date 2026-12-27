import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import { appStore } from "../../app/state";

function renderGate(
  view: HTMLElement,
  opts: { iconText: string; title: string; reason: string; hint: string },
): void {
  replaceContent(
    view,
    h(
      "section",
      { class: "page gate-page" },
      h("div", { class: "brand-orb brand-orb--gate" }, opts.iconText),
      h("h1", { class: "gate-title" }, opts.title),
      opts.reason ? h("p", { class: "gate-reason" }, opts.reason) : null,
      h("p", { class: "muted" }, opts.hint),
    ),
  );
}

export function renderStartupPage(view: HTMLElement, router: Router): void {
  const { startup, user } = appStore.getState();
  if (!startup) {
    renderGate(view, {
      iconText: "…",
      title: t("boot.loading"),
      reason: "",
      hint: "",
    });
    return;
  }

  if (startup.blocked) {
    renderGate(view, {
      iconText: "⏳",
      title: t("startup.blocked.title"),
      reason: startup.blockReason,
      hint: t("startup.blocked.fallback"),
    });
    return;
  }

  if (startup.forceUpgrade) {
    renderGate(view, {
      iconText: "↑",
      title: t("startup.upgrade.title"),
      reason: startup.forceUpgradeReason,
      hint: t("startup.upgrade.fallback"),
    });
    return;
  }

  // Normal startup: Phase 0 has no auth endpoints yet, so land on the login
  // placeholder. Phase 1 will route logged-in users straight to /home.
  router.navigate(user ? "/home" : "/login", { replace: true });
}
