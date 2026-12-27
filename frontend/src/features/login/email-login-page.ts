import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import {
  field,
  fullErrorText,
  setButtonBusy,
  textInput,
} from "../../ui/forms";
import { requestEmailCode, storeDevOtp } from "../auth/auth-api";

export function renderEmailLoginPage(view: HTMLElement, router: Router): void {
  const emailInput = textInput({
    type: "email",
    name: "email",
    autocomplete: "email",
    placeholder: "you@example.com",
    required: true,
    value: new URLSearchParams(window.location.search).get("email") ?? "",
  });
  const errorBanner = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const submitBtn = h(
    "button",
    { type: "submit", class: "btn btn-primary btn-block" },
    "Send code",
  ) as HTMLButtonElement;

  const form = h(
    "form",
    {
      class: "stack",
      novalidate: true,
      onsubmit: async (event: Event) => {
        event.preventDefault();
        const email = emailInput.value.trim();
        if (!email) {
          errorBanner.hidden = false;
          errorBanner.textContent = "Please enter your email address.";
          emailInput.focus();
          return;
        }
        errorBanner.hidden = true;
        setButtonBusy(submitBtn, true, "Sending…", "Send code");
        try {
          const result = await requestEmailCode(email, "login");
          if (result.devCode) {
            storeDevOtp({ email, purpose: "login", code: result.devCode });
          }
          router.navigate(`/login/email-code?email=${encodeURIComponent(email)}`);
        } catch (error) {
          errorBanner.hidden = false;
          errorBanner.textContent = fullErrorText(error);
          setButtonBusy(submitBtn, false, "Sending…", "Send code");
        }
      },
    },
    field("Email", emailInput, { hint: "We'll send you a 6-digit one-time code." }),
    errorBanner,
    submitBtn,
  );

  replaceContent(
    view,
    h(
      "section",
      { class: "page auth-page" },
      h(
        "div",
        { class: "page-top" },
        h("a", { class: "back-link", href: "/login", "data-link": "" }, "‹ " + t("settings.back")),
      ),
      h(
        "div",
        { class: "auth-heading" },
        h("h1", { class: "page-title" }, "Sign in with email"),
        h("p", { class: "muted" }, "We'll email you a code to verify it's really you."),
      ),
      h("div", { class: "card" }, form),
      h(
        "div",
        { class: "auth-alt-links" },
        h("a", { href: "/login/password", "data-link": "" }, "Use a password instead"),
      ),
    ),
  );
  emailInput.focus();
}
