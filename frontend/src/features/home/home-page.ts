import { h, icon, replaceContent } from "../../core/dom";
import { appStore } from "../../app/state";
import { fullErrorText } from "../../ui/forms";
import {
  getFeed,
  type ActivityCard,
  type CharacterItem,
} from "../characters/characters-api";
import { surveyAction, surveyCheck } from "../engagement/engagement-api";

function characterCard(item: CharacterItem): HTMLElement {
  return h(
    "a",
    {
      class: "character-card",
      href: `/home/characters/${item.characterId}`,
      "data-link": "",
    },
    h(
      "div",
      { class: "character-card-media" },
      h("img", { src: item.image || item.avatar, alt: "", loading: "lazy" }),
      item.favorited ? h("span", { class: "card-fav", "aria-label": "Favorited" }, "♥") : null,
    ),
    h(
      "div",
      { class: "character-card-body" },
      h(
        "div",
        { class: "character-card-head" },
        h("strong", { class: "character-card-name" }, item.name),
        h("span", { class: "heat-badge" }, `✦ ${item.heat}`),
      ),
      h(
        "div",
        { class: "character-card-meta muted small" },
        [item.identity, item.age ? `${item.age}` : ""].filter(Boolean).join(" · "),
      ),
      h("p", { class: "character-card-profile" }, item.profile),
      h(
        "div",
        { class: "tag-row" },
        ...item.tags.slice(0, 3).map((tag) => h("span", { class: "chip chip--tiny" }, tag)),
      ),
    ),
  );
}

function activityCard(card: ActivityCard): HTMLElement {
  const external = /^https?:\/\//.test(card.target ?? "");
  return h(
    "a",
    {
      class: "activity-card",
      href: card.target || "/home",
      ...(external ? { target: "_blank", rel: "noopener noreferrer" } : { "data-link": "" }),
    },
    card.imageUrl ? h("img", { src: card.imageUrl, alt: "", loading: "lazy" }) : null,
    h("div", { class: "activity-card-body" }, h("strong", null, card.title || "Featured")),
  );
}

function skeletonCard(): HTMLElement {
  return h(
    "div",
    { class: "character-card skeleton-card" },
    h("div", { class: "skeleton character-card-media" }),
    h(
      "div",
      { class: "character-card-body" },
      h("div", { class: "skeleton skeleton-line skeleton-line--short" }),
      h("div", { class: "skeleton skeleton-line" }),
      h("div", { class: "skeleton skeleton-line skeleton-line--medium" }),
    ),
  );
}

export function renderHomePage(view: HTMLElement): void {
  const user = appStore.getState().user;
  const items: CharacterItem[] = [];
  let cursor = "";
  let hasMore = false;
  let loading = false;
  let errorText = "";

  const surveySlot = h("div", { class: "survey-slot", hidden: true });
  const activityRow = h("div", { class: "activity-row", hidden: true });
  const listEl = h("div", { class: "feed-list" });
  const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const loadMoreWrap = h("div", { class: "load-more-wrap", hidden: true });
  const loadMoreBtn = h(
    "button",
    { type: "button", class: "btn btn-ghost btn-block" },
    "Load more",
  ) as HTMLButtonElement;
  const refreshBtn = h(
    "button",
    { type: "button", class: "icon-btn", title: "Refresh feed", "aria-label": "Refresh feed" },
    icon("M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6", 18),
  ) as HTMLButtonElement;

  const skeletonWrap = h("div", { class: "feed-list" });
  for (let i = 0; i < 4; i += 1) skeletonWrap.appendChild(skeletonCard());

  function paint() {
    if (loading && items.length === 0) {
      replaceContent(listEl, ...Array.from(skeletonWrap.childNodes));
      return;
    }
    replaceContent(listEl, ...items.map(characterCard));
    if (items.length === 0 && !loading && !errorText) {
      listEl.appendChild(
        h(
          "div",
          { class: "empty-state card" },
          h("div", { class: "empty-orb" }, "✦"),
          h("h2", null, "No characters yet"),
          h("p", { class: "muted" }, "Be the first to create a character."),
          h("a", { class: "btn btn-primary", href: "/create", "data-link": "" }, "Create character"),
        ),
      );
    }
    errorEl.hidden = !errorText;
    errorEl.textContent = errorText;
    loadMoreWrap.hidden = !hasMore;
    loadMoreBtn.disabled = loading;
    loadMoreBtn.textContent = loading ? "Loading…" : "Load more";
    refreshBtn.classList.toggle("is-spinning", loading);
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
      const page = await getFeed(reset ? "" : cursor, 12);
      if (reset) {
        items.length = 0;
        activityRow.hidden = page.activityCards.length === 0;
        replaceContent(activityRow, ...page.activityCards.map(activityCard));
      }
      items.push(...page.items);
      cursor = page.nextCursor;
      hasMore = page.hasMore;
    } catch (error) {
      errorText = fullErrorText(error);
    } finally {
      loading = false;
      paint();
    }
  }

  refreshBtn.addEventListener("click", () => void load(true));
  loadMoreBtn.addEventListener("click", () => void load(false));
  errorEl.addEventListener("click", () => void load(items.length === 0));

  const greeting = user?.name ? `Hi, ${user.name}` : "Discover";

  replaceContent(
    view,
    h(
      "section",
      { class: "page home-page" },
      h(
        "div",
        { class: "home-toolbar" },
        h(
          "div",
          null,
          h("p", { class: "eyebrow" }, greeting),
          h("h1", { class: "page-title" }, "Discover"),
        ),
        h(
          "div",
          { class: "toolbar-actions" },
          refreshBtn,
          h(
            "a",
            {
              class: "icon-btn",
              href: "/home/search",
              "data-link": "",
              title: "Search",
              "aria-label": "Search characters",
            },
            icon("M21 21l-4.35-4.35M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0z", 18),
          ),
          h(
            "a",
            {
              class: "icon-btn icon-btn--accent",
              href: "/create",
              "data-link": "",
              title: "Create character",
              "aria-label": "Create character",
            },
            icon("M12 5v14M5 12h14", 18),
          ),
        ),
      ),
      surveySlot,
      activityRow,
      errorEl,
      listEl,
      loadMoreWrap,
    ),
  );
  loadMoreWrap.appendChild(loadMoreBtn);
  void load(true);
  void checkSurvey();

  async function checkSurvey() {
    try {
      const data = await surveyCheck();
      if (!data.show || !data.invite || !data.surveyId) return;
      const surveyId = data.surveyId;
      surveySlot.hidden = false;
      replaceContent(
        surveySlot,
        h(
          "div",
          { class: "survey-invite-card" },
          h(
            "div",
            { class: "survey-invite-text" },
            h("p", { class: "eyebrow" }, "Quick survey"),
            h("strong", null, data.invite.title),
            h("p", { class: "muted small" }, data.invite.description),
          ),
          h(
            "div",
            { class: "row-wrap" },
            h(
              "button",
              {
                type: "button",
                class: "btn btn-ghost btn-small",
                onclick: async () => {
                  surveySlot.hidden = true;
                  try {
                    await surveyAction(surveyId, "dismiss");
                  } catch {
                    // ignore
                  }
                },
              },
              data.invite.declineText,
            ),
            h(
              "a",
              { class: "btn btn-primary btn-small", href: "/survey", "data-link": "" },
              data.invite.acceptText,
            ),
          ),
        ),
      );
    } catch {
      // Survey is optional; ignore load errors.
    }
  }
}
