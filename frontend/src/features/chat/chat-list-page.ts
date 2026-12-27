import type { Router } from "../../core/router";
import { h, icon, replaceContent } from "../../core/dom";
import { fullErrorText } from "../../ui/forms";
import { confirmDialog } from "../../ui/modal";
import { toast } from "../../ui/toast";
import {
  deleteChat,
  getChats,
  patchChat,
  type ChatListItem,
} from "./chat-api";

function shortTime(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const now = new Date();
  const sameDay = date.toDateString() === now.toDateString();
  if (sameDay) {
    return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

export function renderChatListPage(view: HTMLElement, _router: Router): void {
  const items: ChatListItem[] = [];
  let cursor = "";
  let hasMore = false;
  let loaded = false;
  let loading = false;
  let errorText = "";

  const listEl = h("div", { class: "chat-list" });
  const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const loadMoreBtn = h(
    "button",
    { type: "button", class: "btn btn-ghost btn-block", hidden: true },
    "Load more",
  ) as HTMLButtonElement;

  function conversationCard(item: ChatListItem): HTMLElement {
    const last = item.lastMessage;
    const preview = last
      ? `${last.role === "user" ? "You: " : ""}${last.content.replace(/\s+/g, " ").trim()}`
      : "Start the conversation…";
    const pinBtn = h(
      "button",
      {
        type: "button",
        class: `icon-btn icon-btn--small${item.pinned ? " is-active" : ""}`,
        title: item.pinned ? "Unpin chat" : "Pin chat",
        "aria-label": item.pinned ? "Unpin chat" : "Pin chat",
        onclick: async (event: Event) => {
          event.preventDefault();
          event.stopPropagation();
          try {
            const res = await patchChat(item.chatId, { pinned: !item.pinned });
            item.pinned = res.pinned;
            const idx = items.indexOf(item);
            if (idx >= 0) {
              items.splice(idx, 1);
              if (res.pinned) items.unshift(item);
              else items.push(item);
            }
            paint();
          } catch (error) {
            toast(fullErrorText(error), "error");
          }
        },
      },
      icon("M12 17v5M5 9a7 7 0 0 1 14 0c0 5-7 8-7 8S5 14 5 9z", 16),
    ) as HTMLButtonElement;
    const deleteBtn = h(
      "button",
      {
        type: "button",
        class: "icon-btn icon-btn--small",
        title: "Delete chat",
        "aria-label": "Delete chat",
        onclick: async (event: Event) => {
          event.preventDefault();
          event.stopPropagation();
          const ok = await confirmDialog({
            title: `Delete chat with ${item.character.name}?`,
            message: "The conversation will be removed from your chat list.",
            confirmText: "Delete",
            danger: true,
          });
          if (!ok) return;
          try {
            await deleteChat(item.chatId);
            const idx = items.findIndex((i) => i.chatId === item.chatId);
            if (idx >= 0) items.splice(idx, 1);
            toast("Chat deleted.", "info");
            paint();
          } catch (error) {
            toast(fullErrorText(error), "error");
          }
        },
      },
      icon("M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6", 16),
    ) as HTMLButtonElement;

    return h(
      "div",
      { class: "chat-item" },
      h(
        "a",
        {
          class: "chat-item-main",
          href: `/chat/conversations/${item.chatId}`,
          "data-link": "",
        },
        h(
          "div",
          { class: "chat-item-avatar" },
          h("img", { src: item.character.avatar, alt: "", loading: "lazy" }),
        ),
        h(
          "div",
          { class: "chat-item-body" },
          h(
            "div",
            { class: "chat-item-head" },
            h("strong", { class: "chat-item-name" }, item.character.name),
            h("span", { class: "muted small" }, last ? shortTime(last.createTime) : ""),
          ),
          h("p", { class: "chat-item-preview" }, preview),
          h(
            "div",
            { class: "chat-item-meta" },
            item.pinned ? h("span", { class: "mini-badge" }, "Pinned") : null,
            h("span", { class: "mini-badge mini-badge--soft" }, item.mode),
            !item.canSend ? h("span", { class: "mini-badge mini-badge--warn" }, "Unavailable") : null,
          ),
        ),
      ),
      h("div", { class: "chat-item-actions" }, pinBtn, deleteBtn),
    );
  }

  function paint() {
    errorEl.hidden = !errorText;
    errorEl.textContent = errorText;
    loadMoreBtn.hidden = !hasMore;
    loadMoreBtn.disabled = loading;
    loadMoreBtn.textContent = loading ? "Loading…" : "Load more";

    const nodes: Node[] = [];
    if (loading && items.length === 0) {
      for (let i = 0; i < 3; i += 1) {
        nodes.push(
          h(
            "div",
            { class: "chat-item skeleton-card" },
            h("div", { class: "skeleton chat-item-avatar" }),
            h(
              "div",
              { class: "chat-item-body" },
              h("div", { class: "skeleton skeleton-line skeleton-line--short" }),
              h("div", { class: "skeleton skeleton-line" }),
            ),
          ),
        );
      }
    } else if (loaded && items.length === 0 && !errorText) {
      nodes.push(
        h(
          "div",
          { class: "empty-state card" },
          h("div", { class: "empty-orb" }, "✦"),
          h("h2", null, "No chats yet"),
          h("p", { class: "muted" }, "Find a character you like and start a story."),
          h(
            "a",
            { class: "btn btn-primary", href: "/home", "data-link": "" },
            "Discover characters",
          ),
        ),
      );
    } else {
      for (const item of items) nodes.push(conversationCard(item));
    }
    replaceContent(listEl, ...nodes);
  }

  async function load(reset: boolean) {
    if (loading) return;
    loading = true;
    errorText = "";
    if (reset) {
      items.length = 0;
      cursor = "";
      hasMore = false;
      loaded = false;
    }
    paint();
    try {
      const page = await getChats(reset ? "" : cursor);
      if (reset) items.length = 0;
      items.push(...page.items);
      cursor = page.nextCursor;
      hasMore = page.hasMore;
      loaded = true;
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
      { class: "page chat-list-page" },
      h(
        "div",
        { class: "home-toolbar" },
        h("h1", { class: "page-title" }, "Chats"),
        h(
          "div",
          { class: "toolbar-actions" },
          h(
            "button",
            {
              type: "button",
              class: "icon-btn",
              title: "Refresh chats",
              "aria-label": "Refresh chats",
              onclick: () => void load(true),
            },
            icon("M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6", 18),
          ),
        ),
      ),
      errorEl,
      listEl,
      loadMoreBtn,
    ),
  );
  void load(true);
}
