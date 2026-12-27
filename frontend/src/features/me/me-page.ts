import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import { appStore, logout } from "../../app/state";
import { confirmDialog } from "../../ui/modal";
import { createProfileLists } from "../characters/profile-lists";

export function renderMePage(view: HTMLElement, router: Router): void {
  const user = appStore.getState().user;
  if (!user) {
    router.navigate("/login", { replace: true });
    return;
  }

  const displayName = user.name || user.email.split("@")[0] || "You";
  const avatar = user.avatar
    ? h("img", { src: user.avatar, alt: "", class: "avatar-image" })
    : h("span", { class: "avatar-initial" }, displayName[0]!.toUpperCase());

  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, t("me.title")),
      h(
        "div",
        { class: "profile-card card" },
        h("div", { class: "avatar-placeholder" }, avatar),
        h(
          "div",
          { class: "profile-text" },
          h("strong", null, displayName),
          h("span", { class: "muted" }, user.email),
          h("span", { class: "muted small" }, `ID ${user.uid}`),
        ),
      ),
      h(
        "div",
        { class: "wallet-strip" },
        h(
          "div",
          { class: "wallet-pill wallet-pill--red" },
          h("span", { class: "gem-dot gem-dot--red" }),
          h("strong", null, String(user.redGems)),
          h("span", { class: "muted small" }, "gems"),
        ),
        h(
          "div",
          { class: "wallet-pill wallet-pill--blue" },
          h("span", { class: "gem-dot gem-dot--blue" }),
          h("strong", null, String(user.blueGems)),
          h("span", { class: "muted small" }, "sapphires"),
        ),
        user.membership.tier !== "none"
          ? h("span", { class: "badge badge--ok" }, user.membership.tier)
          : null,
      ),
      h(
        "div",
        { class: "card list-card" },
        h(
          "a",
          { class: "list-row", href: "/my/settings/account", "data-link": "" },
          h("span", null, "Account settings"),
          h("span", { class: "chevron" }, "›"),
        ),
        h(
          "a",
          { class: "list-row", href: "/my/personas", "data-link": "" },
          h("span", null, "Personas"),
          h("span", { class: "chevron" }, "›"),
        ),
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
          h("span", { class: "muted" }, "Membership"),
          h("span", null, user.membership.tier === "none" ? "Free" : user.membership.tier),
        ),
      ),
      createProfileLists(),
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
    ),
  );
}
