import { h, replaceContent } from "../core/dom";
import { t } from "../core/i18n";

export function renderBootLoading(root: HTMLElement): void {
  replaceContent(
    root,
    h(
      "div",
      { class: "boot-screen" },
      h("div", { class: "brand-orb brand-orb--pulse" }, "j"),
      h("div", { class: "brand-word" }, t("app.name")),
      h("p", { class: "muted boot-loading-text" }, t("boot.loading")),
    ),
  );
}

export function renderBootError(
  root: HTMLElement,
  message: string,
  onRetry: () => void,
): void {
  replaceContent(
    root,
    h(
      "div",
      { class: "boot-screen" },
      h("div", { class: "brand-orb brand-orb--error" }, "!"),
      h("h1", { class: "boot-title" }, t("boot.error")),
      h("p", { class: "muted" }, message),
      h(
        "button",
        { class: "btn btn-primary", type: "button", onclick: onRetry },
        t("boot.retry"),
      ),
    ),
  );
}
