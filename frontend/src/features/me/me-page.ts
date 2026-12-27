import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import { appStore } from "../../app/state";

export function renderMePage(view: HTMLElement): void {
  const user = appStore.getState().user;
  const displayName = user?.name || t("me.signedOut");

  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, t("me.title")),
      h(
        "div",
        { class: "profile-card card" },
        h("div", { class: "avatar-placeholder" }, user ? (user.name ? user.name[0]!.toUpperCase() : "J") : "?"),
        h(
          "div",
          { class: "profile-text" },
          h("strong", null, displayName),
          h("span", { class: "muted" }, user ? user.email : t("me.signedOutHint")),
        ),
      ),
      h(
        "div",
        { class: "card list-card" },
        h(
          "a",
          { class: "list-row", href: "/my/settings", "data-link": "" },
          h("span", null, t("me.settings")),
          h("span", { class: "chevron" }, "›"),
        ),
        h(
          "div",
          { class: "list-row" },
          h("span", { class: "muted" }, t("me.language")),
          h("span", null, "English"),
        ),
        h(
          "div",
          { class: "list-row" },
          h("span", { class: "muted" }, t("me.theme")),
          h("span", null, t("me.themeValue")),
        ),
        h(
          "div",
          { class: "list-row" },
          h("span", { class: "muted" }, t("me.version")),
          h("span", null, "0.1.0"),
        ),
      ),
    ),
  );
}
