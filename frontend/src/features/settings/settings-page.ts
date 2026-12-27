import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import { logout } from "../../app/state";
import { confirmDialog } from "../../ui/modal";

export function renderSettingsPage(view: HTMLElement, router: Router): void {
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
        h(
          "a",
          { class: "list-row", href: "/my/settings/account", "data-link": "" },
          h("span", null, "Account"),
          h("span", { class: "chevron" }, "›"),
        ),
        h(
          "div",
          { class: "list-row" },
          h("span", { class: "muted" }, "Notifications"),
          h("span", { class: "badge" }, "Soon"),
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
          h("span", null, "v0.4.0"),
        ),
      ),
      h(
        "button",
        {
          type: "button",
          class: "btn btn-block",
          onclick: async () => {
            const ok = await confirmDialog({
              title: "Log out?",
              message: "You will need to sign in again on this device.",
              confirmText: "Log out",
            });
            if (!ok) return;
            await logout();
            router.navigate("/login", { replace: true });
          },
        },
        "Log out",
      ),
      h(
        "p",
        { class: "phase-note" },
        "Notification settings, feedback and legal pages arrive in later phases.",
      ),
    ),
  );
}
