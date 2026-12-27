import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";

export function renderNotFoundPage(view: HTMLElement, path: string): void {
  replaceContent(
    view,
    h(
      "section",
      { class: "page gate-page" },
      h("div", { class: "brand-orb brand-orb--gate" }, "404"),
      h("h1", { class: "gate-title" }, t("notFound.title")),
      h("p", { class: "muted" }, path),
      h(
        "a",
        { class: "btn btn-primary", href: "/home", "data-link": "" },
        t("notFound.home"),
      ),
    ),
  );
}
