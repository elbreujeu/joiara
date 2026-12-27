import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import { appStore } from "../../app/state";

export function renderHomePage(view: HTMLElement): void {
  const { config, startup } = appStore.getState();
  const modes = config?.chatModes ?? [];
  const tags = config?.tags ?? [];

  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h(
        "div",
        { class: "hero-card" },
        h("div", { class: "hero-card-glow", "aria-hidden": "true" }),
        h("p", { class: "eyebrow" }, t("home.greeting")),
        h("h1", { class: "home-title" }, t("app.tagline")),
        h("p", { class: "muted" }, "Discover characters, start a story, or create someone new."),
      ),
      h(
        "div",
        { class: "section-heading" },
        h("h2", null, t("home.configLoaded")),
        h("span", { class: "badge badge--ok" }, "OK"),
      ),
      h(
        "div",
        { class: "card" },
        h("div", { class: "card-row" }, h("span", { class: "muted" }, t("home.chatModes")), h("strong", null, String(modes.length))),
        h("div", { class: "mode-list" },
          ...modes.map((mode) =>
            h(
              "div",
              { class: "mode-item" },
              h("div", null, h("strong", null, mode.title), h("div", { class: "muted small" }, mode.subtitle)),
              h("span", { class: "chip" }, mode.price.display),
            ),
          ),
        ),
      ),
      h(
        "div",
        { class: "card" },
        h("div", { class: "card-row" }, h("span", { class: "muted" }, t("home.tags")), h("strong", null, String(tags.length))),
        h("div", { class: "tag-cloud" }, ...tags.map((tag) => h("span", { class: "chip" }, tag))),
      ),
      h(
        "div",
        { class: "card card--soft" },
        h(
          "div",
          { class: "stack stack--sm" },
          h("div", { class: "card-row" }, h("span", { class: "muted" }, "Startup languages"), h("span", null, (startup?.supportedLanguages ?? []).join(", "))),
          h("div", { class: "card-row" }, h("span", { class: "muted" }, "Build"), h("span", null, "v0.4.0")),
        ),
      ),
    ),
  );
}
