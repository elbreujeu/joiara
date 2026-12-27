import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { refreshMe } from "../../app/state";
import { fullErrorText } from "../../ui/forms";
import { toast } from "../../ui/toast";
import { getIntimacy, openIntimacyGift, type IntimacyDetail } from "./chat-api";

export function renderIntimacyPage(view: HTMLElement, router: Router, chatIdRaw: string): void {
  const chatId = Number(chatIdRaw);
  if (!Number.isInteger(chatId) || chatId <= 0) {
    router.navigate("/chat", { replace: true });
    return;
  }
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, "Intimacy"),
      h("div", { class: "card" }, h("div", { class: "skeleton skeleton-line" })),
    ),
  );
  void load();

  async function load() {
    try {
      const data = await getIntimacy(chatId);
      render(data);
    } catch (error) {
      replaceContent(
        view,
        h(
          "section",
          { class: "page" },
          h("div", { class: "page-top" }, h("a", { class: "back-link", href: `/chat/conversations/${chatId}`, "data-link": "" }, "‹ Back to chat")),
          h("div", { class: "form-message form-message--error" }, fullErrorText(error)),
        ),
      );
    }
  }

  function render(data: IntimacyDetail) {
    const openGift = async (level: number) => {
      try {
        const gift = await openIntimacyGift(chatId, level);
        const lvl = data.levels.find((l) => l.level === level);
        if (lvl) {
          lvl.giftOpened = true;
          lvl.giftType = gift.giftType;
          lvl.gemsAmount = gift.gemsAmount;
          lvl.whisper = gift.whisper;
        }
        await refreshMe().catch(() => null);
        toast(`+${gift.gemsAmount} gems · ${gift.whisper}`, "success");
        render(data);
      } catch (error) {
        toast(fullErrorText(error), "error");
      }
    };

    const progressPercent = Math.round(data.intimacyProgress * 100);
    replaceContent(
      view,
      h(
        "section",
        { class: "page" },
        h("div", { class: "page-top" }, h("a", { class: "back-link", href: `/chat/conversations/${chatId}`, "data-link": "" }, "‹ Back to chat")),
        h("h1", { class: "page-title" }, "Intimacy"),
        h(
          "div",
          { class: "card intimacy-head" },
          h(
            "div",
            { class: "intimacy-top" },
            h("div", null, h("span", { class: "eyebrow" }, data.currentStage), h("strong", { class: "intimacy-level" }, `Level ${data.currentLevel}`)),
            h("span", { class: "chip" }, `${data.roundCount} rounds`),
          ),
          h("div", { class: "progress-bar" }, h("div", { class: "progress-fill", style: { width: `${progressPercent}%` } })),
          h(
            "p",
            { class: "muted small" },
            `${data.roundCount} rounds with this character · ${data.nextLevelIntimacyDelta} more to next level`,
          ),
        ),
        h(
          "div",
          { class: "stage-strip" },
          ...data.stages.map((stage) =>
            h(
              "span",
              { class: `stage-pill${stage.current ? " is-current" : ""}${stage.completed ? " is-done" : ""}` },
              stage.stage,
            ),
          ),
        ),
        h("h2", { class: "section-title" }, "Levels & gifts"),
        h(
          "div",
          { class: "stack" },
          ...data.levels.map((lvl) =>
            h(
              "div",
              { class: `card intimacy-level-card${lvl.completed ? " is-complete" : ""}` },
              h(
                "div",
                { class: "card-row" },
                h("strong", null, `Level ${lvl.level} · ${lvl.stage}`),
                lvl.completed ? h("span", { class: "badge badge--ok" }, "Reached") : h("span", { class: "muted small" }, `${lvl.completeIntimacy} rounds`),
              ),
              lvl.hasGift
                ? lvl.giftOpened
                  ? h(
                      "div",
                      { class: "gift-opened" },
                      h("span", { class: "eyebrow" }, `Gift opened · +${lvl.gemsAmount} gems`),
                      h("p", { class: "prose prose--quote" }, `“${lvl.whisper}”`),
                    )
                  : lvl.completed
                    ? h(
                        "button",
                        { type: "button", class: "btn btn-primary btn-small", onclick: () => void openGift(lvl.level) },
                        "Open gift",
                      )
                    : h("p", { class: "muted small" }, "Reach this level to unlock a whisper gift.")
                : h("p", { class: "muted small" }, "Keep chatting to grow closer."),
            ),
          ),
        ),
      ),
    );
  }
}
