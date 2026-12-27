import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import { appStore } from "../../app/state";
import { oauthStartUrl } from "../auth/auth-api";

function oauthButtons(): HTMLElement | null {
  const config = appStore.getState().config;
  const providers = config?.auth?.oauthProviders ?? [];
  if (!providers.length) return null;
  const wrapper = h("div", { class: "oauth-list" });
  for (const provider of providers) {
    const label = provider === "google" ? "Continue with Google" : "Continue with Apple";
    wrapper.appendChild(
      h(
        "a",
        {
          class: `btn btn-social btn-social--${provider}`,
          href: oauthStartUrl(provider as "google" | "apple"),
        },
        h("span", { class: "social-mark" }, provider === "google" ? "G" : ""),
        label,
      ),
    );
  }
  return wrapper;
}

export function renderLoginPage(view: HTMLElement, _router: Router): void {
  const params = new URLSearchParams(window.location.search);
  const oauthError = params.get("oauth_error");
  const oauthMessage = params.get("message");
  const oauthEmail = params.get("email");
  const lastMethod = params.get("lastLoginMethod");

  let errorText = "";
  if (oauthError === "login_method_conflict") {
    errorText =
      lastMethod === "email"
        ? `This email is already linked to email sign-in${oauthEmail ? ` (${oauthEmail})` : ""}. Please use email instead.`
        : `This email is linked to ${lastMethod || "another"} sign-in. Please use that method instead.`;
  } else if (oauthError) {
    errorText = oauthMessage || "Social sign-in could not be completed. Please try again.";
  }

  const social = oauthButtons();

  replaceContent(
    view,
    h(
      "section",
      { class: "page login-page" },
      h(
        "div",
        { class: "hero" },
        h("div", { class: "brand-orb brand-orb--hero" }, "j"),
        h("h1", { class: "hero-title" }, t("login.title")),
        h("p", { class: "hero-subtitle" }, t("login.subtitle")),
      ),
      errorText
        ? h("div", { class: "form-message form-message--error", role: "alert" }, errorText)
        : null,
      h(
        "div",
        { class: "card stack auth-methods" },
        h(
          "a",
          { class: "btn btn-primary btn-block", href: "/login/email", "data-link": "" },
          "Continue with email code",
        ),
        h(
          "a",
          { class: "btn btn-block", href: "/login/password", "data-link": "" },
          "Continue with password",
        ),
        social,
      ),
      h(
        "p",
        { class: "phase-note legal-note" },
        "By continuing you agree to our ",
        h("a", { href: "/legal/terms", "data-link": "", class: "link-inline" }, "Terms of Service"),
        " and ",
        h("a", { href: "/legal/privacy", "data-link": "", class: "link-inline" }, "Privacy Policy"),
        ".",
      ),
    ),
  );
}
