import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";

export function renderChatPage(view: HTMLElement): void {
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, t("chat.title")),
      h(
        "div",
        { class: "empty-state card" },
        h("div", { class: "empty-orb" }, "✦"),
        h("h2", null, t("chat.title")),
        h("p", { class: "muted" }, "Start a chat from a character profile to see your conversations here."),
      ),
    ),
  );
}
