import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import { appStore } from "../../app/state";

function methodRow(label: string, detail: string): HTMLElement {
  return h(
    "div",
    { class: "method-row" },
    h("span", { class: "method-dot" }),
    h("div", { class: "method-text" }, h("strong", null, label), h("span", { class: "muted" }, detail)),
    h("span", { class: "badge" }, t("common.phase")),
  );
}

export function renderLoginPage(view: HTMLElement): void {
  const config = appStore.getState().config;
  const providers = config?.auth?.oauthProviders ?? [];
  const oauthDetail = providers.length
    ? providers.map((p) => (p === "google" ? "Google" : "Apple")).join(" / ")
    : "Google / Apple (configure keys in .env)";

  replaceContent(
    view,
    h(
      "section",
      { class: "page login-page" },
      h(
        "div",
        { class: "hero" },
        h("div", { class: "brand-orb brand-orb--hero" }, "j"),
        h("h1", { class: "hero-title" }, t("login.title")),
        h("p", { class: "hero-subtitle" }, t("login.subtitle")),
      ),
      h(
        "div",
        { class: "card stack" },
        methodRow("Email one-time code", "6-digit code, no password needed"),
        methodRow("Email + password", "Register or sign in with a password"),
        methodRow("Social sign-in", oauthDetail),
      ),
      h("p", { class: "phase-note" }, t("login.phase0")),
      h(
        "a",
        { class: "btn btn-primary btn-block", href: "/home", "data-link": "" },
        t("login.preview"),
      ),
    ),
  );
}
