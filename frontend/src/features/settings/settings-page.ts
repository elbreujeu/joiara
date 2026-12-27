import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";

export function renderSettingsPage(view: HTMLElement): void {
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h(
        "div",
        { class: "page-top" },
        h("a", { class: "back-link", href: "/my", "data-link": "" }, "‹ " + t("settings.back")),
      ),
      h("h1", { class: "page-title" }, t("settings.title")),
      h(
        "div",
        { class: "card list-card" },
        h("div", { class: "list-row" }, h("span", { class: "muted" }, t("me.language")), h("span", null, "English")),
        h("div", { class: "list-row" }, h("span", { class: "muted" }, t("me.theme")), h("span", null, t("me.themeValue"))),
        h("div", { class: "list-row" }, h("span", { class: "muted" }, t("me.version")), h("span", null, "0.1.0")),
      ),
      h("p", { class: "phase-note" }, t("settings.phase0")),
    ),
  );
}
