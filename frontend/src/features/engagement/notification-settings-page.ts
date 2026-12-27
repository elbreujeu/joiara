import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { appStore, refreshMe } from "../../app/state";
import { fullErrorText } from "../../ui/forms";
import { toast } from "../../ui/toast";
import { updateNotificationPreference } from "./engagement-api";

const CATEGORIES: Array<{ key: "productUpdates" | "eventsPromotions" | "announcements"; wire: string; label: string; hint: string }> = [
  { key: "productUpdates", wire: "product_update", label: "Product updates", hint: "New features and improvements" },
  { key: "eventsPromotions", wire: "event_promotion", label: "Events & promotions", hint: "Special events and offers" },
  { key: "announcements", wire: "announcements", label: "Announcements", hint: "Important service news" },
];

export function renderNotificationSettingsPage(view: HTMLElement, _router: Router): void {
  const user = appStore.getState().user;
  if (!user) return;
  const prefs = { ...user.pushPreferences } as Record<string, boolean>;

  function paint() {
    replaceContent(
      view,
      h(
        "section",
        { class: "page" },
        h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/my/settings", "data-link": "" }, "‹ Settings")),
        h("h1", { class: "page-title" }, "Notifications"),
        h("p", { class: "muted" }, "Choose which updates appear in your notification center."),
        h(
          "div",
          { class: "card list-card" },
          ...CATEGORIES.map((cat) => {
            const toggle = h("input", {
              type: "checkbox",
              checked: prefs[cat.key] ?? false,
            }) as HTMLInputElement;
            toggle.addEventListener("change", async () => {
              const next = toggle.checked;
              toggle.disabled = true;
              try {
                await updateNotificationPreference(cat.wire, next);
                prefs[cat.key] = next;
                await refreshMe().catch(() => null);
                toast(`${cat.label}: ${next ? "on" : "off"}`, "success");
              } catch (error) {
                toggle.checked = !next;
                toast(fullErrorText(error), "error");
              } finally {
                toggle.disabled = false;
              }
            });
            return h(
              "label",
              { class: "list-row toggle-row" },
              h("span", null, h("strong", { class: "toggle-title" }, cat.label), h("span", { class: "muted small toggle-hint" }, cat.hint)),
              toggle,
            );
          }),
        ),
        h(
          "p",
          { class: "phase-note" },
          "In-app notifications are active now. Web Push requires browser permission and VAPID configuration.",
        ),
      ),
    );
  }
  paint();
}
