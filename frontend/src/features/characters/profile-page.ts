import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { fullErrorText, selectInput, textArea } from "../../ui/forms";
import { confirmDialog, openModal } from "../../ui/modal";
import { toast } from "../../ui/toast";
import { startChat } from "../chat/chat-api";
import {
  deleteCharacter,
  favoriteCharacter,
  getCharacter,
  reportContent,
  unfavoriteCharacter,
  type CharacterDetail,
} from "./characters-api";

const REPORT_REASONS = [
  { value: "sexual", label: "Sexual content" },
  { value: "violence", label: "Violence" },
  { value: "political", label: "Political content" },
  { value: "copyright", label: "Copyright violation" },
  { value: "minor", label: "Involves a minor" },
  { value: "other", label: "Other" },
];

export function renderCharacterProfilePage(
  view: HTMLElement,
  router: Router,
  characterIdRaw: string,
  options: { backHref?: string } = {},
): void {
  const characterId = Number(characterIdRaw);
  const backHref = options.backHref ?? "/home";
  if (!Number.isInteger(characterId) || characterId <= 0) {
    replaceContent(
      view,
      h(
        "section",
        { class: "page gate-page" },
        h("h1", { class: "gate-title" }, "Character not found"),
        h("a", { class: "btn btn-primary", href: "/home", "data-link": "" }, "Go home"),
      ),
    );
    return;
  }

  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("div", { class: "profile-hero-skeleton skeleton" }),
    ),
  );

  void load();

  async function load() {
    try {
      const detail = await getCharacter(characterId);
      render(detail);
    } catch (error) {
      replaceContent(
        view,
        h(
          "section",
          { class: "page" },
          h("div", { class: "page-top" }, h("a", { class: "back-link", href: backHref, "data-link": "" }, "‹ Back")),
          h(
            "div",
            { class: "empty-state card" },
            h("div", { class: "empty-orb" }, "!"),
            h("h2", null, "Could not load character"),
            h("p", { class: "muted" }, fullErrorText(error)),
            h(
              "button",
              { type: "button", class: "btn btn-primary", onclick: () => void load() },
              "Try again",
            ),
          ),
        ),
      );
    }
  }

  function openReportModal(detail: CharacterDetail) {
    const reasonSelect = selectInput(REPORT_REASONS, { value: "sexual" });
    const detailInput = textArea({ rows: "3", maxlength: "1000", placeholder: "Optional details" });
    const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
    const submitBtn = h(
      "button",
      { type: "submit", class: "btn btn-danger btn-block" },
      "Submit report",
    ) as HTMLButtonElement;
    let close = () => {};
    const form = h(
      "form",
      {
        class: "stack",
        onsubmit: async (event: Event) => {
          event.preventDefault();
          errorEl.hidden = true;
          submitBtn.disabled = true;
          submitBtn.textContent = "Submitting…";
          try {
            await reportContent({
              targetType: "character",
              targetId: detail.characterId,
              reason: reasonSelect.value,
              detail: detailInput.value.trim(),
            });
            toast("Report submitted. Thank you.", "success");
            close();
          } catch (error) {
            errorEl.hidden = false;
            errorEl.textContent = fullErrorText(error);
            submitBtn.disabled = false;
            submitBtn.textContent = "Submit report";
          }
        },
      },
      h("h2", { class: "dialog-title" }, `Report ${detail.name}`),
      h("label", { class: "field" }, h("span", { class: "field-label" }, "Reason"), reasonSelect),
      h("label", { class: "field" }, h("span", { class: "field-label" }, "Details"), detailInput),
      errorEl,
      submitBtn,
    );
    close = openModal(form);
  }

  function render(detail: CharacterDetail) {
    const favBtn = h(
      "button",
      {
        type: "button",
        class: `btn btn-like${detail.favorited ? " is-active" : ""}`,
      },
      `${detail.favorited ? "♥" : "♡"} ${detail.favorited ? "Favorited" : "Favorite"}`,
      h("span", { class: "like-count" }, String(detail.favoritedCount)),
    ) as HTMLButtonElement;

    favBtn.addEventListener("click", async () => {
      favBtn.disabled = true;
      try {
        const result = detail.favorited
          ? await unfavoriteCharacter(detail.characterId)
          : await favoriteCharacter(detail.characterId);
        detail.favorited = result.favorited;
        detail.favoritedCount = result.favoritedCount;
        favBtn.classList.toggle("is-active", result.favorited);
        favBtn.replaceChildren(
          document.createTextNode(
            `${result.favorited ? "♥" : "♡"} ${result.favorited ? "Favorited" : "Favorite"} `,
          ),
          h("span", { class: "like-count" }, String(result.favoritedCount)),
        );
      } catch (error) {
        toast(fullErrorText(error), "error");
      } finally {
        favBtn.disabled = false;
      }
    });

    const startChatBtn = h(
      "button",
      {
        type: "button",
        class: "btn btn-primary btn-grow",
        disabled: !detail.canStartConversation,
      },
      detail.canStartConversation ? "Start chat" : "Unavailable",
    ) as HTMLButtonElement;
    startChatBtn.addEventListener("click", async () => {
      startChatBtn.disabled = true;
      startChatBtn.textContent = "Opening…";
      try {
        const chat = await startChat(detail.characterId, false);
        router.navigate(`/chat/conversations/${chat.chatId}`);
      } catch (error) {
        toast(fullErrorText(error), "error");
        startChatBtn.disabled = false;
        startChatBtn.textContent = detail.canStartConversation ? "Start chat" : "Unavailable";
      }
    });

    const ownerActions = detail.owner
      ? h(
          "div",
          { class: "owner-actions" },
          detail.status !== "deleted"
            ? h(
                "a",
                {
                  class: "btn btn-ghost btn-small",
                  href: `/create/characters/${detail.characterId}/edit`,
                  "data-link": "",
                },
                "Edit",
              )
            : null,
          detail.status !== "deleted"
            ? h(
                "button",
                {
                  type: "button",
                  class: "btn btn-danger btn-small",
                  onclick: async () => {
                    const ok = await confirmDialog({
                      title: `Delete ${detail.name}?`,
                      message: "This removes the character from the feed and from your lists.",
                      confirmText: "Delete",
                      danger: true,
                    });
                    if (!ok) return;
                    try {
                      await deleteCharacter(detail.characterId);
                      toast("Character deleted.", "info");
                      router.navigate("/my", { replace: true });
                    } catch (error) {
                      toast(fullErrorText(error), "error");
                    }
                  },
                },
                "Delete",
              )
            : null,
        )
      : null;

    const image = detail.cover || detail.image || detail.avatar;
    replaceContent(
      view,
      h(
        "section",
        { class: "page profile-page" },
        h(
          "div",
          { class: "page-top page-top--over" },
          h("a", { class: "back-link back-link--over", href: backHref, "data-link": "" }, "‹ Back"),
          h(
            "button",
            { type: "button", class: "icon-btn icon-btn--over", "aria-label": "Report", onclick: () => openReportModal(detail), title: "Report" },
            "⚑",
          ),
        ),
        h(
          "div",
          { class: "profile-hero" },
          h("img", { src: image, alt: detail.name, class: "profile-hero-img" }),
          h("div", { class: "profile-hero-shade" }),
          h(
            "div",
            { class: "profile-hero-text" },
            h("h1", { class: "profile-name" }, detail.name),
            h(
              "p",
              { class: "profile-meta" },
              [detail.identity, detail.gender.replace("_", " "), detail.age ? `${detail.age}` : ""]
                .filter(Boolean)
                .join(" · "),
            ),
          ),
        ),
        h(
          "div",
          { class: "profile-stats" },
          h("span", { class: "stat-pill" }, `✦ ${detail.heat} heat`),
          detail.height ? h("span", { class: "stat-pill" }, `${detail.height} cm`) : null,
          h(
            "span",
            { class: `stat-pill${detail.visibility === "private" ? " stat-pill--warn" : ""}` },
            detail.visibility === "private" ? "Private" : "Public",
          ),
        ),
        h(
          "div",
          { class: "tag-row" },
          ...detail.tags.map((tag) => h("span", { class: "chip" }, tag)),
        ),
        detail.status === "deleted"
          ? h("div", { class: "form-message form-message--info" }, "This character has been deleted.")
          : !detail.canStartConversation
            ? h(
                "div",
                { class: "form-message form-message--error" },
                detail.unavailableReason || "This character is currently unavailable.",
              )
            : null,
        h(
          "div",
          { class: "profile-actions" },
          startChatBtn,
          favBtn,
        ),
        ownerActions,
        h(
          "div",
          { class: "card profile-section" },
          h("h2", { class: "section-title" }, "Profile"),
          h("p", { class: "prose" }, detail.profile),
        ),
        detail.background
          ? h(
              "div",
              { class: "card profile-section" },
              h("h2", { class: "section-title" }, "Background"),
              h("p", { class: "prose" }, detail.background),
            )
          : null,
        detail.openingMessage
          ? h(
              "div",
              { class: "card profile-section card--soft" },
              h("h2", { class: "section-title" }, "Opening message"),
              h("p", { class: "prose prose--quote" }, `“${detail.openingMessage}”`),
            )
          : null,
      ),
    );
  }
}
