import type { Router } from "../../core/router";
import { h, icon, replaceContent } from "../../core/dom";
import { fullErrorText, textInput } from "../../ui/forms";
import { getChat, searchChatMessages } from "./chat-api";

export function renderMessageSearchPage(
  view: HTMLElement,
  router: Router,
  chatIdRaw: string,
): void {
  const chatId = Number(chatIdRaw);
  if (!Number.isInteger(chatId) || chatId <= 0) {
    router.navigate("/chat", { replace: true });
    return;
  }

  let query = "";
  let cursor = "";
  let hasMore = false;
  let loading = false;
  let results: Array<{ messageId: number; createTime: string; talkerType: string; content: string }> = [];
  let errorText = "";

  const input = textInput({ type: "search", placeholder: "Search this conversation…", enterkeyhint: "search" });
  const submitBtn = h(
    "button",
    { type: "submit", class: "icon-btn icon-btn--accent", "aria-label": "Search" },
    icon("M21 21l-4.35-4.35M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0z", 18),
  ) as HTMLButtonElement;
  const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const resultsEl = h("div", { class: "stack" });
  const summaryEl = h("p", { class: "muted small", hidden: true });
  const loadMoreBtn = h("button", { type: "button", class: "btn btn-ghost btn-block", hidden: true }, "Load more") as HTMLButtonElement;
  const titleEl = h("h1", { class: "page-title" }, "Search messages");

  function paint() {
    errorEl.hidden = !errorText;
    errorEl.textContent = errorText;
    loadMoreBtn.hidden = !hasMore;
    loadMoreBtn.disabled = loading;
    loadMoreBtn.textContent = loading ? "Loading…" : "Load more";
    summaryEl.hidden = !query || loading;
    summaryEl.textContent = query ? `${results.length}${hasMore ? "+" : ""} result${results.length === 1 ? "" : "s"}` : "";
    if (!results.length) {
      replaceContent(
        resultsEl,
        query && !loading && !errorText
          ? h("div", { class: "empty-inline" }, h("p", { class: "muted small" }, "No messages found."))
          : "",
      );
      return;
    }
    replaceContent(
      resultsEl,
      ...results.map((r) =>
        h(
          "a",
          {
            class: "search-result message-result",
            href: `/chat/conversations/${chatId}?anchor=${r.messageId}`,
            "data-link": "",
          },
          h(
            "div",
            { class: "message-result-body" },
            h(
              "div",
              { class: "search-result-head" },
              h("strong", null, r.talkerType === "user" ? "You" : "Character"),
              h("span", { class: "muted small" }, new Date(r.createTime).toLocaleString()),
            ),
            h("p", { class: "message-result-text" }, r.content),
          ),
        ),
      ),
    );
  }

  async function runSearch(fresh: boolean) {
    if (loading) return;
    const q = input.value.trim();
    if (!q) {
      query = "";
      results = [];
      hasMore = false;
      cursor = "";
      paint();
      return;
    }
    loading = true;
    errorText = "";
    if (fresh) {
      query = q;
      results = [];
      cursor = "";
      hasMore = false;
    }
    paint();
    try {
      const page = await searchChatMessages(chatId, fresh ? q : query, fresh ? "" : cursor);
      if (fresh) results = [];
      results.push(...page.messages);
      cursor = page.nextCursor;
      hasMore = page.hasMore;
    } catch (error) {
      errorText = fullErrorText(error);
    } finally {
      loading = false;
      paint();
    }
  }

  const form = h(
    "form",
    {
      class: "search-bar",
      onsubmit: (event: Event) => {
        event.preventDefault();
        void runSearch(true);
      },
    },
    input,
    submitBtn,
  );

  loadMoreBtn.addEventListener("click", () => void runSearch(false));
  errorEl.addEventListener("click", () => void runSearch(true));

  replaceContent(
    view,
    h(
      "section",
      { class: "page search-page" },
      h(
        "div",
        { class: "page-top" },
        h("a", { class: "back-link", href: `/chat/conversations/${chatId}`, "data-link": "" }, "‹ Back to chat"),
      ),
      titleEl,
      form,
      summaryEl,
      errorEl,
      resultsEl,
      loadMoreBtn,
    ),
  );

  void getChat(chatId)
    .then((detail) => {
      titleEl.textContent = `Search · ${detail.character.name}`;
    })
    .catch(() => null);

  input.focus();
}
