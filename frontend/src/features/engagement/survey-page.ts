import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { fullErrorText, setButtonBusy } from "../../ui/forms";
import { toast } from "../../ui/toast";
import {
  surveyAction,
  surveyCheck,
  surveySubmit,
  type SurveyCheckResponse,
  type SurveyTail,
} from "./engagement-api";

export function renderSurveyPage(view: HTMLElement, router: Router): void {
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, "Survey"),
      h("div", { class: "card" }, h("div", { class: "skeleton skeleton-line" })),
    ),
  );

  void (async () => {
    try {
      const data = await surveyCheck();
      if (!data.show || !data.survey || !data.surveyId) {
        renderUnavailable();
        return;
      }
      void surveyAction(data.surveyId, "accept").catch(() => null);
      start(data, data.surveyId);
    } catch (error) {
      replaceContent(
        view,
        h(
          "section",
          { class: "page" },
          h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/home", "data-link": "" }, "‹ Home")),
          h("div", { class: "form-message form-message--error" }, fullErrorText(error)),
        ),
      );
    }
  })();

  function renderUnavailable() {
    replaceContent(
      view,
      h(
        "section",
        { class: "page gate-page" },
        h("div", { class: "brand-orb brand-orb--gate" }, "✓"),
        h("h1", { class: "gate-title" }, "No survey right now"),
        h("p", { class: "muted" }, "Thanks for stopping by!"),
        h("a", { class: "btn btn-primary", href: "/home", "data-link": "" }, "Back to home"),
      ),
    );
  }

  function start(data: SurveyCheckResponse, surveyId: number) {
    const questions = data.survey?.questions ?? [];
    const navigation = data.survey?.navigation ?? { nextText: "Next", submitText: "Submit" };
    const answers = new Map<string, string>();
    let index = 0;
    let submitting = false;

    function renderTail(tail: SurveyTail) {
      const shareBtn = tail.secondary
        ? h(
            "button",
            {
              type: "button",
              class: "btn btn-block",
              onclick: async () => {
                try {
                  await navigator.clipboard.writeText(`${window.location.origin}/`);
                } catch {
                  // ignore
                }
                toast("Thanks for sharing joiara!", "success");
              },
            },
            tail.secondary.text,
          )
        : null;
      const primaryBtn = h(
        "button",
        {
          type: "button",
          class: "btn btn-primary btn-block",
          onclick: () => router.navigate("/home", { replace: true }),
        },
        tail.primary.text,
      );
      replaceContent(
        view,
        h(
          "section",
          { class: "page survey-page" },
          h("div", { class: "card stack survey-tail-card" },
            h("div", { class: "brand-orb brand-orb--gate" }, "✦"),
            h("h1", { class: "survey-title" }, tail.title),
            h("p", { class: "muted" }, tail.description),
            primaryBtn,
            shareBtn,
          ),
        ),
      );
    }

    function paint() {
      const question = questions[index];
      if (!question) return;
      const errorEl = h("div", { class: "form-message form-message--error", hidden: true });
      const optionsEl = h("div", { class: "stack stack--sm survey-options" });
      for (const option of question.options) {
        const selected = answers.get(question.id) === option.id;
        optionsEl.appendChild(
          h(
            "button",
            {
              type: "button",
              class: `survey-option${selected ? " is-selected" : ""}`,
              "aria-pressed": selected ? "true" : "false",
              onclick: () => {
                answers.set(question.id, option.id);
                paint();
              },
            },
            h("span", { class: "survey-radio" }),
            h("span", null, option.text),
          ),
        );
      }
      const backBtn = h(
        "button",
        {
          type: "button",
          class: "btn btn-ghost",
          disabled: index === 0,
          onclick: () => {
            if (index > 0) {
              index -= 1;
              paint();
            }
          },
        },
        "Back",
      );
      const isLast = index === questions.length - 1;
      const nextBtn = h(
        "button",
        { type: "button", class: "btn btn-primary btn-grow" },
        isLast ? navigation.submitText : navigation.nextText,
      ) as HTMLButtonElement;
      nextBtn.addEventListener("click", async () => {
        if (!answers.get(question.id)) {
          errorEl.hidden = false;
          errorEl.textContent = "Please choose an answer to continue.";
          return;
        }
        if (!isLast) {
          index += 1;
          paint();
          return;
        }
        if (submitting) return;
        submitting = true;
        setButtonBusy(nextBtn, true, "Sending…", navigation.submitText);
        try {
          const res = await surveySubmit(
            surveyId,
            questions.map((q) => ({
              questionId: q.id,
              answerId: answers.get(q.id) ?? "",
            })),
          );
          const fallbackTail: SurveyTail = {
            title: "Thank you!",
            description: "Your answers have been recorded.",
            primary: { text: "Done", action: "complete" },
          };
          renderTail(res.tail ?? fallbackTail);
        } catch (error) {
          errorEl.hidden = false;
          errorEl.textContent = fullErrorText(error);
          setButtonBusy(nextBtn, false, "Sending…", navigation.submitText);
          submitting = false;
        }
      });

      replaceContent(
        view,
        h(
          "section",
          { class: "page survey-page" },
          h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/home", "data-link": "" }, "‹ Home")),
          h(
            "div",
            { class: "card stack" },
            h(
              "div",
              { class: "card-row" },
              h("span", { class: "eyebrow" }, data.surveyKey ?? "Survey"),
              h("span", { class: "muted small" }, `${index + 1} / ${questions.length}`),
            ),
            h("div", { class: "progress-bar progress-bar--thin" },
              h("div", { class: "progress-fill", style: { width: `${Math.round(((index + 1) / questions.length) * 100)}%` } }),
            ),
            h("h1", { class: "survey-title" }, question.title),
            question.subtitle ? h("p", { class: "muted" }, question.subtitle) : null,
            optionsEl,
            errorEl,
            h("div", { class: "survey-nav" }, backBtn, nextBtn),
          ),
        ),
      );
    }
    paint();
  }
}
