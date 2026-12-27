import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { fullErrorText, setButtonBusy, textArea } from "../../ui/forms";
import { toast } from "../../ui/toast";
import { submitFeedback, uploadFeedbackImage } from "../engagement/engagement-api";

interface Shot {
  id: number;
  name: string;
  status: "uploading" | "uploaded" | "failed";
  url: string;
}

export function renderFeedbackPage(view: HTMLElement, _router: Router): void {
  let nextId = 1;
  const shots: Shot[] = [];
  const descInput = textArea({
    rows: "5",
    maxlength: "2000",
    placeholder: "Tell us what you like, what feels off, or what you'd love to see next…",
  }) as HTMLTextAreaElement;
  const fileInput = h("input", {
    type: "file",
    accept: "image/jpeg,image/png,image/webp",
    multiple: true,
    class: "file-input",
  }) as HTMLInputElement;
  const shotsEl = h("div", { class: "feedback-shots" });
  const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const submitBtn = h(
    "button",
    { type: "submit", class: "btn btn-primary btn-block" },
    "Send feedback",
  ) as HTMLButtonElement;

  function paintShots() {
    if (!shots.length) {
      replaceContent(shotsEl);
      return;
    }
    replaceContent(
      shotsEl,
      ...shots.map((shot) =>
        h(
          "div",
          { class: "feedback-shot" },
          shot.url
            ? h("img", { src: shot.url, alt: shot.name })
            : h("span", { class: "shot-placeholder" }, shot.status === "uploading" ? "…" : "!"),
          h(
            "div",
            { class: "feedback-shot-meta" },
            h("span", { class: "small" }, shot.name),
            h("span", { class: `small ${shot.status === "failed" ? "field-error" : "muted"}` }, shot.status),
          ),
          h(
            "button",
            {
              type: "button",
              class: "link-btn link-btn--danger",
              onclick: () => {
                const idx = shots.findIndex((s) => s.id === shot.id);
                if (idx >= 0) shots.splice(idx, 1);
                paintShots();
              },
            },
            "Remove",
          ),
        ),
      ),
    );
  }

  fileInput.addEventListener("change", () => {
    const files = Array.from(fileInput.files ?? []).slice(0, Math.max(0, 5 - shots.length));
    fileInput.value = "";
    for (const file of files) {
      const shot: Shot = { id: nextId++, name: file.name || "screenshot", status: "uploading", url: "" };
      shots.push(shot);
      paintShots();
      void uploadFeedbackImage(file)
        .then((res) => {
          shot.url = res.imageUrl;
          shot.status = "uploaded";
        })
        .catch(() => {
          shot.status = "failed";
        })
        .finally(() => paintShots());
    }
  });

  const form = h(
    "form",
    {
      class: "stack",
      novalidate: true,
      onsubmit: async (event: Event) => {
        event.preventDefault();
        errorEl.hidden = true;
        const description = descInput.value.trim();
        if (!description) {
          errorEl.hidden = false;
          errorEl.textContent = "Please write a short message.";
          descInput.focus();
          return;
        }
        if (shots.some((s) => s.status === "uploading")) {
          errorEl.hidden = false;
          errorEl.textContent = "Please wait for screenshots to finish uploading.";
          return;
        }
        const urls = shots.filter((s) => s.status === "uploaded" && s.url).map((s) => s.url);
        setButtonBusy(submitBtn, true, "Sending…", "Send feedback");
        try {
          await submitFeedback(description, urls);
          descInput.value = "";
          shots.length = 0;
          paintShots();
          toast("Thank you for your feedback!", "success");
        } catch (error) {
          errorEl.hidden = false;
          errorEl.textContent = fullErrorText(error);
        } finally {
          setButtonBusy(submitBtn, false, "Sending…", "Send feedback");
        }
      },
    },
    h(
      "label",
      { class: "field" },
      h("span", { class: "field-label" }, "Message"),
      descInput,
    ),
    h(
      "div",
      { class: "field" },
      h("span", { class: "field-label" }, "Screenshots (optional, up to 5)"),
      h("label", { class: "btn btn-ghost btn-small upload-trigger" }, "Attach images", fileInput),
      shotsEl,
    ),
    errorEl,
    submitBtn,
  );

  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/my/settings", "data-link": "" }, "‹ Settings")),
      h("h1", { class: "page-title" }, "Feedback"),
      h("p", { class: "muted" }, "We read every message. Bugs, ideas, or just say hi."),
      h("div", { class: "card" }, form),
    ),
  );
}
