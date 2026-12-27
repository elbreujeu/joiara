import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { fullErrorText, setButtonBusy, textArea } from "../../ui/forms";
import { toast } from "../../ui/toast";
import { getCustomMemory, saveCustomMemory, type CustomMemoryDetail } from "./chat-api";

export function renderCustomMemoryPage(
  view: HTMLElement,
  router: Router,
  chatIdRaw: string,
): void {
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
      h("h1", { class: "page-title" }, "Custom memory"),
      h("div", { class: "card" }, h("div", { class: "skeleton skeleton-line" })),
    ),
  );
  void load();

  async function load() {
    try {
      const data = await getCustomMemory(chatId);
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

  function render(data: CustomMemoryDetail) {
    const input = textArea({
      rows: "7",
      maxlength: String(data.effectiveLimit),
      value: data.content,
      placeholder: "Tell this character things to remember about you or your story…",
    }) as HTMLTextAreaElement;
    const counter = h("span", { class: "muted small" }, `${data.content.length} / ${data.effectiveLimit}`);
    input.addEventListener("input", () => {
      counter.textContent = `${input.value.length} / ${data.effectiveLimit}`;
    });
    const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
    const saveBtn = h("button", { type: "submit", class: "btn btn-primary btn-block" }, "Save custom memory") as HTMLButtonElement;
    const form = h(
      "form",
      {
        class: "stack",
        onsubmit: async (event: Event) => {
          event.preventDefault();
          errorEl.hidden = true;
          if (input.value.trim().length > data.effectiveLimit) {
            errorEl.hidden = false;
            errorEl.textContent = `Custom Memory can contain at most ${data.effectiveLimit} characters.`;
            return;
          }
          setButtonBusy(saveBtn, true, "Saving…", "Save custom memory");
          try {
            const saved = await saveCustomMemory(chatId, input.value);
            input.value = saved.content;
            counter.textContent = `${saved.content.length} / ${saved.effectiveLimit}`;
            toast("Custom memory saved.", "success");
          } catch (error) {
            errorEl.hidden = false;
            errorEl.textContent = fullErrorText(error);
          } finally {
            setButtonBusy(saveBtn, false, "Saving…", "Save custom memory");
          }
        },
      },
      h(
        "div",
        { class: "card stack" },
        h("label", { class: "field" }, h("span", { class: "field-label" }, "Things to remember"), input),
        h("div", { class: "card-row" }, counter, h("span", { class: "muted small" }, "Injected into the character's context")),
      ),
      errorEl,
      saveBtn,
    );
    replaceContent(
      view,
      h(
        "section",
        { class: "page" },
        h("div", { class: "page-top" }, h("a", { class: "back-link", href: `/chat/conversations/${chatId}`, "data-link": "" }, "‹ Back to chat")),
        h("h1", { class: "page-title" }, "Custom memory"),
        h("p", { class: "muted" }, "Add details you want this character to always remember."),
        form,
      ),
    );
  }
}
