import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { fullErrorText, setButtonBusy } from "../../ui/forms";
import { toast } from "../../ui/toast";
import {
  getMemory,
  previewMemory,
  saveMemory,
  type MemoryDetail,
} from "./chat-api";

export function renderMemoryPage(view: HTMLElement, router: Router, chatIdRaw: string): void {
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
      h("h1", { class: "page-title" }, "Memory settings"),
      h("div", { class: "card" }, h("div", { class: "skeleton skeleton-line" })),
    ),
  );
  void load();

  async function load() {
    try {
      const data = await getMemory(chatId);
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

  function render(data: MemoryDetail) {
    let previewTimer: number | undefined;
    const enabledInput = h("input", { type: "checkbox", checked: data.enabled }) as HTMLInputElement;
    const rangeInput = h("input", {
      type: "range",
      min: String(data.limits.min),
      max: String(data.limits.max),
      step: String(data.limits.step),
      value: String(data.maxTokens),
      class: "range",
    }) as HTMLInputElement;
    const valueLabel = h("strong", { class: "memory-token-value" }, `${data.maxTokens} tokens`);
    const usageEl = h(
      "p",
      { class: "muted small" },
      `Currently using about ${data.usageTokens} tokens of conversation context.`,
    );
    const priceEl = h(
      "div",
      { class: "card card--soft stack stack--sm" },
      h("div", { class: "card-row" }, h("span", { class: "muted" }, "Base reply price"), h("span", null, `${data.price.base} gems`)),
      h("div", { class: "card-row" }, h("span", { class: "muted" }, "Memory fee"), h("span", null, `${data.price.memory} gems`)),
      h("div", { class: "card-row" }, h("strong", null, "Total per reply"), h("strong", null, `${data.price.total} gems`)),
    );
    const applyAllInput = h("input", { type: "checkbox", checked: data.globalPolicy.applyAll }) as HTMLInputElement;
    const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
    const saveBtn = h("button", { type: "submit", class: "btn btn-primary btn-block" }, "Save memory settings") as HTMLButtonElement;

    async function refreshPreview() {
      const maxTokens = Number(rangeInput.value);
      valueLabel.textContent = `${maxTokens} tokens`;
      try {
        const preview = await previewMemory(chatId, maxTokens);
        replaceContent(
          priceEl,
          h("div", { class: "card-row" }, h("span", { class: "muted" }, "Base reply price"), h("span", null, `${preview.price.base} gems`)),
          h("div", { class: "card-row" }, h("span", { class: "muted" }, "Memory fee"), h("span", null, `${preview.price.memory} gems`)),
          h("div", { class: "card-row" }, h("strong", null, "Total per reply"), h("strong", null, `${preview.price.total} gems`)),
        );
      } catch {
        // ignore preview errors
      }
    }

    rangeInput.addEventListener("input", () => {
      valueLabel.textContent = `${rangeInput.value} tokens`;
      if (previewTimer) window.clearTimeout(previewTimer);
      previewTimer = window.setTimeout(() => void refreshPreview(), 250);
    });

    const form = h(
      "form",
      {
        class: "stack",
        onsubmit: async (event: Event) => {
          event.preventDefault();
          errorEl.hidden = true;
          setButtonBusy(saveBtn, true, "Saving…", "Save memory settings");
          try {
            const updated = await saveMemory(chatId, {
              enabled: enabledInput.checked,
              maxTokens: Number(rangeInput.value),
              applyAll: applyAllInput.checked,
              globalPolicy: {},
            });
            render(updated);
            toast("Memory settings saved.", "success");
          } catch (error) {
            errorEl.hidden = false;
            errorEl.textContent = fullErrorText(error);
            setButtonBusy(saveBtn, false, "Saving…", "Save memory settings");
          }
        },
      },
      h(
        "label",
        { class: "checkbox-row card" },
        enabledInput,
        h("span", null, h("strong", null, "Conversation memory"), h("br"), h("span", { class: "muted small" }, "Let this character remember long-term details from your chats.")),
      ),
      h(
        "div",
        { class: "card stack" },
        h("div", { class: "card-row" }, h("span", { class: "field-label" }, "Memory size"), valueLabel),
        rangeInput,
        h("div", { class: "range-limits muted small" }, h("span", null, `${data.limits.min} tokens`), h("span", null, `${data.limits.max} tokens`)),
        usageEl,
      ),
      h("h2", { class: "section-title" }, "Pricing preview"),
      priceEl,
      h(
        "label",
        { class: "checkbox-row" },
        applyAllInput,
        h("span", null, "Apply these memory settings to all my chats."),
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
        h("h1", { class: "page-title" }, "Memory settings"),
        h(
          "p",
          { class: "muted" },
          `Chat mode: ${data.chatMode.title}. Adjust how much context the character remembers.`,
        ),
        form,
      ),
    );
  }
}
