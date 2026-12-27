import { h, icon, replaceContent } from "../../core/dom";
import { ApiError } from "../../api/client";
import { fullErrorText, textInput } from "../../ui/forms";
import {
  searchCharacters,
  type CharacterItem,
} from "../characters/characters-api";
import {
  addRecentSearch,
  clearRecentSearches,
  readRecentSearches,
} from "./recent";

function resultRow(item: CharacterItem): HTMLElement {
  return h(
    "a",
    {
      class: "search-result",
      href: `/home/characters/${item.characterId}`,
      "data-link": "",
    },
    h(
      "div",
      { class: "search-result-thumb" },
      h("img", { src: item.avatar || item.image, alt: "", loading: "lazy" }),
    ),
    h(
      "div",
      { class: "search-result-body" },
      h(
        "div",
        { class: "search-result-head" },
        h("strong", null, item.name),
        h("span", { class: "heat-badge" }, `✦ ${item.heat}`),
      ),
      h(
        "div",
        { class: "muted small" },
        [item.identity, item.age].filter(Boolean).join(" · "),
      ),
      h("p", { class: "search-result-profile" }, item.profile),
      h(
        "div",
        { class: "tag-row" },
        ...item.tags.slice(0, 3).map((tag) => h("span", { class: "chip chip--tiny" }, tag)),
      ),
    ),
  );
}

export function renderSearchPage(view: HTMLElement): void {
  let currentQuery = "";
  let sid = "";
  let cursor = "";
  let hasMore = false;
  let loading = false;
  let results: CharacterItem[] = [];
  let errorText = "";
  let hasSearched = false;

  const input = textInput({
    type: "search",
    name: "q",
    placeholder: "Search characters, identities, tags…",
    autocomplete: "off",
    enterkeyhint: "search",
  });
  const submitBtn = h(
    "button",
    { type: "submit", class: "icon-btn icon-btn--accent", "aria-label": "Search" },
    icon("M21 21l-4.35-4.35M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0z", 18),
  ) as HTMLButtonElement;

  const recentSection = h("div", { class: "recent-section" });
  const resultsEl = h("div", { class: "search-results" });
  const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const loadMoreBtn = h(
    "button",
    { type: "button", class: "btn btn-ghost btn-block", hidden: true },
    "Load more",
  ) as HTMLButtonElement;
  const summaryEl = h("p", { class: "muted small search-summary", hidden: true });

  function paintRecent() {
    const recents = readRecentSearches();
    if (!recents.length) {
      replaceContent(recentSection);
      recentSection.hidden = true;
      return;
    }
    recentSection.hidden = false;
    replaceContent(
      recentSection,
      h(
        "div",
        { class: "section-heading" },
        h("h2", null, "Recent searches"),
        h(
          "button",
          {
            type: "button",
            class: "link-btn",
            onclick: () => {
              clearRecentSearches();
              paintRecent();
            },
          },
          "Clear",
        ),
      ),
      h(
        "div",
        { class: "recent-chips" },
        ...recents.map((q) =>
          h(
            "button",
            {
              type: "button",
              class: "chip chip--button",
              onclick: () => {
                input.value = q;
                void runSearch(q, true);
              },
            },
            q,
          ),
        ),
      ),
    );
  }

  function paint() {
    errorEl.hidden = !errorText;
    errorEl.textContent = errorText;
    summaryEl.hidden = !(hasSearched && !loading && !errorText);
    summaryEl.textContent = `${results.length}${hasMore ? "+" : ""} result${results.length === 1 ? "" : "s"} for “${currentQuery}”`;
    loadMoreBtn.hidden = !hasMore;
    loadMoreBtn.disabled = loading;
    loadMoreBtn.textContent = loading ? "Loading…" : "Load more";

    const nodes: Node[] = [];
    if (loading && results.length === 0) {
      for (let i = 0; i < 3; i += 1) {
        nodes.push(
          h(
            "div",
            { class: "search-result skeleton-card" },
            h("div", { class: "skeleton search-result-thumb" }),
            h(
              "div",
              { class: "search-result-body" },
              h("div", { class: "skeleton skeleton-line skeleton-line--short" }),
              h("div", { class: "skeleton skeleton-line" }),
            ),
          ),
        );
      }
    } else if (hasSearched && results.length === 0 && !loading && !errorText) {
      nodes.push(
        h(
          "div",
          { class: "empty-state card" },
          h("div", { class: "empty-orb" }, "⌕"),
          h("h2", null, "No characters found"),
          h("p", { class: "muted" }, "Try a different name, identity or tag."),
        ),
      );
    } else {
      for (const item of results) nodes.push(resultRow(item));
    }
    replaceContent(resultsEl, ...nodes);
  }

  async function runSearch(query: string, fresh: boolean) {
    const clean = query.trim();
    if (!clean) {
      currentQuery = "";
      results = [];
      hasSearched = false;
      errorText = "";
      sid = "";
      cursor = "";
      hasMore = false;
      paint();
      return;
    }
    if (loading) return;
    loading = true;
    errorText = "";
    if (fresh) {
      currentQuery = clean;
      results = [];
      sid = "";
      cursor = "";
      hasMore = false;
      hasSearched = true;
    }
    paint();
    try {
      const page = await searchCharacters({
        q: fresh ? clean : undefined,
        sid: fresh ? undefined : sid,
        cursor: fresh ? undefined : cursor,
        limit: 12,
      });
      if (fresh) {
        sid = page.sid;
        addRecentSearch(clean);
        paintRecent();
      }
      results.push(...page.items);
      cursor = page.nextCursor;
      hasMore = page.hasMore;
    } catch (error) {
      if (error instanceof ApiError && error.code === "blocked_query") {
        input.value = "";
        results = [];
        hasMore = false;
        sid = "";
        cursor = "";
        hasSearched = false;
        errorText = "That search isn’t allowed. Please try a different query.";
      } else if (error instanceof ApiError && error.code === "invalid_search_session") {
        errorText = "Search expired. Please search again.";
        hasMore = false;
      } else {
        errorText = fullErrorText(error);
      }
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
        void runSearch(input.value, true);
      },
    },
    input,
    submitBtn,
  );

  loadMoreBtn.addEventListener("click", () => void runSearch(currentQuery, false));
  errorEl.addEventListener("click", () => void runSearch(currentQuery, true));

  replaceContent(
    view,
    h(
      "section",
      { class: "page search-page" },
      h(
        "div",
        { class: "page-top" },
        h("a", { class: "back-link", href: "/home", "data-link": "" }, "‹ Home"),
      ),
      h("h1", { class: "page-title" }, "Search"),
      form,
      recentSection,
      summaryEl,
      errorEl,
      resultsEl,
      loadMoreBtn,
    ),
  );
  paintRecent();
  paint();
  input.focus();
}
