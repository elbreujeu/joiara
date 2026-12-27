import { h, replaceContent } from "../../core/dom";
import { fullErrorText } from "../../ui/forms";
import { confirmDialog } from "../../ui/modal";
import { toast } from "../../ui/toast";
import {
  deleteCharacter,
  getFavorites,
  getMyCharacters,
  type CharacterListItem,
} from "./characters-api";

type Tab = "my" | "favorites";

interface Slice {
  items: CharacterListItem[];
  cursor: string;
  hasMore: boolean;
  loaded: boolean;
  loading: boolean;
  error: string;
  total: number;
}

function createSlice(): Slice {
  return { items: [], cursor: "", hasMore: false, loaded: false, loading: false, error: "", total: 0 };
}

export function createProfileLists(): HTMLElement {
  let activeTab: Tab = "my";
  const slices: Record<Tab, Slice> = { my: createSlice(), favorites: createSlice() };

  const listEl = h("div", { class: "owned-list" });
  const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const loadMoreBtn = h(
    "button",
    { type: "button", class: "btn btn-ghost btn-block btn-small", hidden: true },
    "Load more",
  ) as HTMLButtonElement;
  const tabsEl = h("div", { class: "segmented segmented--two" });

  function paintTabs() {
    const specs: Array<{ id: Tab; label: string }> = [
      { id: "my", label: "My characters" },
      { id: "favorites", label: "Favorites" },
    ];
    replaceContent(
      tabsEl,
      ...specs.map((spec) =>
        h(
          "button",
          {
            type: "button",
            role: "tab",
            class: `seg-tab${activeTab === spec.id ? " is-active" : ""}`,
            "aria-selected": activeTab === spec.id ? "true" : "false",
            onclick: () => {
              if (activeTab === spec.id) return;
              activeTab = spec.id;
              paintTabs();
              ensureLoaded(activeTab);
              paint();
            },
          },
          spec.label,
        ),
      ),
    );
  }

  function itemCard(item: CharacterListItem, tab: Tab): HTMLElement {
    const isMine = tab === "my";
    const href = `/home/characters/${item.characterId}`;
    return h(
      "div",
      { class: "owned-card" },
      h(
        "a",
        { class: "owned-card-thumb", href, "data-link": "", tabindex: "-1", "aria-hidden": "true" },
        h("img", { src: item.originalImage || item.image, alt: "", loading: "lazy" }),
      ),
      h(
        "div",
        { class: "owned-card-body" },
        h(
          "div",
          { class: "owned-card-head" },
          h("a", { class: "owned-card-title", href, "data-link": "" }, item.name),
          item.visibility === "private" ? h("span", { class: "badge" }, "Private") : null,
        ),
        h("p", { class: "owned-card-profile" }, item.profile),
        h(
          "div",
          { class: "tag-row" },
          ...item.tags.slice(0, 3).map((tag) => h("span", { class: "chip chip--tiny" }, tag)),
        ),
        h(
          "div",
          { class: "owned-card-actions" },
          h("a", { class: "link-btn", href, "data-link": "" }, "View"),
          isMine
            ? h("a", { class: "link-btn", href: `/create/characters/${item.characterId}/edit`, "data-link": "" }, "Edit")
            : null,
          isMine
            ? h(
                "button",
                {
                  type: "button",
                  class: "link-btn link-btn--danger",
                  onclick: async () => {
                    const ok = await confirmDialog({
                      title: `Delete ${item.name}?`,
                      message: "This removes the character from Discover, search and your lists.",
                      confirmText: "Delete",
                      danger: true,
                    });
                    if (!ok) return;
                    try {
                      await deleteCharacter(item.characterId);
                      const slice = slices[tab];
                      slice.items = slice.items.filter((i) => i.characterId !== item.characterId);
                      slice.total = Math.max(0, slice.total - 1);
                      toast("Character deleted.", "info");
                      paint();
                    } catch (error) {
                      toast(fullErrorText(error), "error");
                    }
                  },
                },
                "Delete",
              )
            : null,
        ),
      ),
    );
  }

  function paint() {
    const slice = slices[activeTab];
    errorEl.hidden = !slice.error;
    errorEl.textContent = slice.error;
    loadMoreBtn.hidden = !slice.hasMore;
    loadMoreBtn.disabled = slice.loading;
    loadMoreBtn.textContent = slice.loading ? "Loading…" : "Load more";

    const nodes: Node[] = [];
    if (slice.loading && slice.items.length === 0) {
      for (let i = 0; i < 2; i += 1) {
        nodes.push(
          h(
            "div",
            { class: "owned-card skeleton-card" },
            h("div", { class: "skeleton owned-card-thumb" }),
            h(
              "div",
              { class: "owned-card-body" },
              h("div", { class: "skeleton skeleton-line skeleton-line--short" }),
              h("div", { class: "skeleton skeleton-line" }),
            ),
          ),
        );
      }
    } else if (slice.loaded && slice.items.length === 0 && !slice.error) {
      nodes.push(
        h(
          "div",
          { class: "empty-inline" },
          h("p", { class: "muted small" }, activeTab === "my" ? "You haven't created a character yet." : "No favorites yet. Tap ♡ on a character to save it here."),
        ),
      );
    } else {
      for (const item of slice.items) nodes.push(itemCard(item, activeTab));
    }
    replaceContent(listEl, ...nodes);
  }

  async function load(tab: Tab, reset: boolean) {
    const slice = slices[tab];
    if (slice.loading) return;
    slice.loading = true;
    slice.error = "";
    if (reset) {
      slice.cursor = "";
      slice.hasMore = false;
    }
    paint();
    try {
      const page =
        tab === "my"
          ? await getMyCharacters(reset ? "" : slice.cursor)
          : await getFavorites(reset ? "" : slice.cursor);
      if (reset) slice.items = [];
      slice.items.push(...page.items);
      slice.total = page.total;
      slice.cursor = page.nextCursor;
      slice.hasMore = page.hasMore;
      slice.loaded = true;
    } catch (error) {
      slice.error = fullErrorText(error);
    } finally {
      slice.loading = false;
      paint();
    }
  }

  function ensureLoaded(tab: Tab) {
    if (!slices[tab].loaded && !slices[tab].loading) {
      void load(tab, true);
    }
  }

  loadMoreBtn.addEventListener("click", () => void load(activeTab, false));
  errorEl.addEventListener("click", () => void load(activeTab, slices[activeTab].items.length === 0));

  paintTabs();
  const section = h(
    "div",
    { class: "card profile-lists-card" },
    h(
      "div",
      { class: "section-heading" },
      h("h2", null, "My characters"),
      h("a", { class: "btn btn-primary btn-small", href: "/create", "data-link": "" }, "+ Create"),
    ),
    tabsEl,
    errorEl,
    listEl,
    loadMoreBtn,
  );
  ensureLoaded("my");
  paint();
  return section;
}
