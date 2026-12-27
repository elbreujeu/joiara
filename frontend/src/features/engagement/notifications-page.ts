import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { fullErrorText } from "../../ui/forms";
import { setMarkdown } from "../chat/markdown";
import {
  getNotificationSummary,
  listNotifications,
  readNotification,
  type NotificationDetail,
  type NotificationItem,
} from "./engagement-api";

const TYPE_LABELS: Record<string, string> = {
  product_update: "Product update",
  event_promotion: "Event",
  announcements: "Announcement",
};

function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function renderNotificationsPage(view: HTMLElement, _router: Router): void {
  const items: NotificationItem[] = [];
  let cursor = "";
  let hasMore = false;
  let loading = false;
  let errorText = "";

  const unreadEl = h("span", { class: "badge" }, "…");
  const listEl = h("div", { class: "stack" });
  const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const loadMoreBtn = h(
    "button",
    { type: "button", class: "btn btn-ghost btn-block", hidden: true },
    "Load more",
  ) as HTMLButtonElement;

  function paint() {
    errorEl.hidden = !errorText;
    errorEl.textContent = errorText;
    loadMoreBtn.hidden = !hasMore;
    loadMoreBtn.disabled = loading;
    loadMoreBtn.textContent = loading ? "Loading…" : "Load more";
    if (!items.length) {
      replaceContent(
        listEl,
        h(
          "div",
          { class: "empty-state card" },
          h("div", { class: "empty-orb" }, "✉"),
          h("h2", null, "No notifications"),
          h("p", { class: "muted" }, "Updates and announcements will appear here."),
        ),
      );
      return;
    }
    replaceContent(
      listEl,
      ...items.map((item) =>
        h(
          "a",
          {
            class: `notification-card${item.isRead ? "" : " is-unread"}`,
            href: `/notifications/${item.recipientId}`,
            "data-link": "",
          },
          h(
            "div",
            { class: "notification-head" },
            h("span", { class: "mini-badge mini-badge--soft" }, TYPE_LABELS[item.notificationType] ?? "Update"),
            h("span", { class: "muted small" }, formatTime(item.publishTime)),
          ),
          h("strong", { class: "notification-title" }, item.title),
          h("p", { class: "notification-summary" }, item.summary),
        ),
      ),
    );
  }

  async function load(reset: boolean) {
    if (loading) return;
    loading = true;
    errorText = "";
    if (reset) {
      items.length = 0;
      cursor = "";
      hasMore = false;
    }
    paint();
    try {
      const page = await listNotifications(reset ? "" : cursor);
      if (reset) items.length = 0;
      items.push(...page.items);
      cursor = page.nextCursor;
      hasMore = page.hasMore;
      const summary = await getNotificationSummary();
      unreadEl.textContent = summary.unreadCount ? `${summary.unreadCount} unread` : "All read";
      unreadEl.className = `badge${summary.unreadCount ? " badge--phase" : " badge--ok"}`;
    } catch (error) {
      errorText = fullErrorText(error);
    } finally {
      loading = false;
      paint();
    }
  }

  loadMoreBtn.addEventListener("click", () => void load(false));
  errorEl.addEventListener("click", () => void load(items.length === 0));

  replaceContent(
    view,
    h(
      "section",
      { class: "page notifications-page" },
      h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/my", "data-link": "" }, "‹ Me")),
      h(
        "div",
        { class: "home-toolbar" },
        h("h1", { class: "page-title" }, "Notifications"),
        h(
          "div",
          { class: "toolbar-actions" },
          unreadEl,
          h("a", { class: "icon-btn", href: "/my/settings/notifications", "data-link": "", title: "Notification settings", "aria-label": "Notification settings" }, "⚙"),
        ),
      ),
      errorEl,
      listEl,
      loadMoreBtn,
    ),
  );
  void load(true);
}

export function renderNotificationDetailPage(
  view: HTMLElement,
  router: Router,
  recipientIdRaw: string,
): void {
  const recipientId = Number(recipientIdRaw);
  if (!Number.isInteger(recipientId) || recipientId <= 0) {
    router.navigate("/notifications", { replace: true });
    return;
  }
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, "Notification"),
      h("div", { class: "card" }, h("div", { class: "skeleton skeleton-line" })),
    ),
  );
  void (async () => {
    try {
      const detail: NotificationDetail = await readNotification(recipientId);
      const contentEl = h("div", { class: "prose markdown notification-content" });
      setMarkdown(contentEl, detail.contentMarkdown);
      let ctaEl: HTMLElement | null = null;
      const cta = detail.cta;
      if (cta && cta.text) {
        const target = cta.target || "";
        if (cta.type === "open_link" && /^https?:\/\//.test(target)) {
          ctaEl = h("a", { class: "btn btn-primary btn-block", href: target, target: "_blank", rel: "noopener noreferrer" }, cta.text);
        } else if (target.startsWith("/")) {
          ctaEl = h("a", { class: "btn btn-primary btn-block", href: target, "data-link": "" }, cta.text);
        }
      }
      replaceContent(
        view,
        h(
          "section",
          { class: "page notification-detail-page" },
          h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/notifications", "data-link": "" }, "‹ Notifications")),
          h(
            "div",
            { class: "card stack" },
            h("span", { class: "mini-badge mini-badge--soft" }, TYPE_LABELS[detail.notificationType] ?? "Update"),
            h("h1", { class: "notification-detail-title" }, detail.title),
            h("span", { class: "muted small" }, formatTime(detail.publishTime)),
            detail.imageUrl ? h("img", { src: detail.imageUrl, alt: "", class: "notification-image" }) : null,
            contentEl,
            ctaEl,
          ),
        ),
      );
    } catch (error) {
      replaceContent(
        view,
        h(
          "section",
          { class: "page" },
          h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/notifications", "data-link": "" }, "‹ Notifications")),
          h("div", { class: "form-message form-message--error" }, fullErrorText(error)),
        ),
      );
    }
  })();
}
