import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { fullErrorText } from "../../ui/forms";
import { toast } from "../../ui/toast";
import {
  getMemoryReel,
  listMemoryReels,
  retryMemoryReel,
  unlockMemoryReel,
  type MemoryReel,
} from "./engagement-api";

export function renderMemoryReelsPage(
  view: HTMLElement,
  router: Router,
  chatIdRaw: string,
): void {
  const chatId = Number(chatIdRaw);
  if (!Number.isInteger(chatId) || chatId <= 0) {
    router.navigate("/chat", { replace: true });
    return;
  }
  const items: MemoryReel[] = [];
  let cursor = "";
  let hasMore = false;
  let loading = false;
  let errorText = "";
  const listEl = h("div", { class: "stack" });
  const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const loadMoreBtn = h("button", { type: "button", class: "btn btn-ghost btn-block", hidden: true }, "Load more") as HTMLButtonElement;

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
          h("div", { class: "empty-orb" }, "🎞"),
          h("h2", null, "No memory reels yet"),
          h("p", { class: "muted" }, "Memory reels unlock every 5 rounds with a character. Keep chatting to create one."),
        ),
      );
      return;
    }
    replaceContent(
      listEl,
      ...items.map((reel) =>
        h(
          "a",
          {
            class: "reel-card",
            href: `/chat/memory-reels/${reel.memoryReelId}`,
            "data-link": "",
          },
          h(
            "div",
            { class: "reel-cover" },
            reel.coverUrl ? h("img", { src: reel.coverUrl, alt: "" }) : null,
            h("span", { class: "reel-badge" }, "Placeholder"),
          ),
          h(
            "div",
            { class: "reel-body" },
            h("strong", null, reel.title),
            h("span", { class: "muted small" }, `${reel.characterName} · round ${reel.milestoneRound}`),
            h("p", { class: "muted small" }, reel.script),
          ),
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
      const page = await listMemoryReels(chatId, reset ? "" : cursor);
      if (reset) items.length = 0;
      items.push(...page.memoryReels);
      cursor = page.nextCursor;
      hasMore = page.hasMore;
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
      { class: "page" },
      h("div", { class: "page-top" }, h("a", { class: "back-link", href: `/chat/conversations/${chatId}`, "data-link": "" }, "‹ Back to chat")),
      h("h1", { class: "page-title" }, "Memory reels"),
      h(
        "div",
        { class: "form-message form-message--info" },
        "Memory reels are placeholders for now. Video generation will be added later; milestone reels are saved every 5 rounds.",
      ),
      errorEl,
      listEl,
      loadMoreBtn,
    ),
  );
  void load(true);
}

export function renderMemoryReelViewerPage(
  view: HTMLElement,
  router: Router,
  reelIdRaw: string,
): void {
  const reelId = Number(reelIdRaw);
  if (!Number.isInteger(reelId) || reelId <= 0) {
    router.navigate("/chat", { replace: true });
    return;
  }
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, "Memory reel"),
      h("div", { class: "card" }, h("div", { class: "skeleton skeleton-line" })),
    ),
  );
  void (async () => {
    try {
      const reel = await getMemoryReel(reelId);
      const cover = reel.coverUrl || reel.characterImage;
      const backHref = `/chat/conversations/${reel.chatId}/memory-reels`;
      replaceContent(
        view,
        h(
          "section",
          { class: "page" },
          h("div", { class: "page-top" }, h("a", { class: "back-link", href: backHref, "data-link": "" }, "‹ Memory reels")),
          h("h1", { class: "page-title" }, reel.title),
          h(
            "div",
            { class: "card reel-viewer-card" },
            h(
              "div",
              { class: "reel-stage" },
              cover ? h("img", { src: cover, alt: "", class: "reel-stage-img" }) : null,
              h(
                "div",
                { class: "reel-placeholder-overlay" },
                h("span", { class: "brand-orb brand-orb--gate" }, "🎞"),
                h("strong", null, "Video generation coming soon"),
                h("p", { class: "muted small" }, "This memory reel is a placeholder. The full animated reel will be implemented in a later phase."),
              ),
            ),
            h(
              "div",
              { class: "stack stack--sm" },
              h("span", { class: "mini-badge" }, `Round ${reel.milestoneRound}`),
              h("p", { class: "prose" }, reel.script),
              h("span", { class: "muted small" }, `Character: ${reel.characterName}`),
            ),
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
                  try {
                    const res = await unlockMemoryReel(reel.memoryReelId);
                    toast(`Unlock status: ${String(res.billingMode ?? "placeholder")}`, "info");
                  } catch (error) {
                    toast(fullErrorText(error), "error");
                  }
                },
              },
              "Unlock placeholder",
            ),
            h(
              "button",
              {
                type: "button",
                class: "btn btn-ghost btn-small",
                onclick: async () => {
                  try {
                    await retryMemoryReel(reel.memoryReelId);
                    toast("Placeholder reel queued (no video yet).", "info");
                  } catch (error) {
                    toast(fullErrorText(error), "error");
                  }
                },
              },
              "Retry generation",
            ),
          ),
        ),
      );
    } catch (error) {
      replaceContent(
        view,
        h(
          "section",
          { class: "page" },
          h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/chat", "data-link": "" }, "‹ Chats")),
          h("div", { class: "form-message form-message--error" }, fullErrorText(error)),
        ),
      );
    }
  })();
}
