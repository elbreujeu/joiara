import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";

export function renderAboutPage(view: HTMLElement, _router: Router): void {
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/my/settings", "data-link": "" }, "‹ Settings")),
      h("h1", { class: "page-title" }, "About joiara"),
      h(
        "div",
        { class: "card about-hero" },
        h("div", { class: "brand-orb brand-orb--hero" }, "j"),
        h("strong", { class: "about-name" }, "joiara"),
        h("span", { class: "muted small" }, "Stories that feel alive. · v0.9.0"),
        h(
          "p",
          { class: "muted small about-desc" },
          "Chat with characters, create your own, and build stories together. Your conversations stay private to your account.",
        ),
      ),
      h(
        "div",
        { class: "card list-card" },
        h(
          "a",
          { class: "list-row", href: "/legal/terms", "data-link": "" },
          h("span", null, "Terms of Service"),
          h("span", { class: "chevron" }, "›"),
        ),
        h(
          "a",
          { class: "list-row", href: "/legal/privacy", "data-link": "" },
          h("span", null, "Privacy Policy"),
          h("span", { class: "chevron" }, "›"),
        ),
        h(
          "a",
          { class: "list-row", href: "/my/settings/feedback", "data-link": "" },
          h("span", null, "Send feedback"),
          h("span", { class: "chevron" }, "›"),
        ),
      ),
      h(
        "p",
        { class: "phase-note" },
        "Account, notifications and data controls are available in Settings. Contact support from the Feedback page.",
      ),
    ),
  );
}

export function renderLegalPage(view: HTMLElement, router: Router, page: string): void {
  const isPrivacy = page === "privacy";
  const title = isPrivacy ? "Privacy Policy" : "Terms of Service";
  const body = isPrivacy
    ? [
        "joiara stores the account details you provide (email, display name, profile fields and avatar), your characters, chats, wallets and audit records needed to operate the service.",
        "We log security-relevant actions and LLM requests with your account id, IP address and basic device context so we can prevent abuse and debug issues. Raw LLM request and response contents are stored privately for service operation and are only accessible to administrators.",
        "You can edit your profile, change your password, enable notification preferences, or delete your account from Settings. Deleting your account anonymizes your personal data and revokes your sessions; security and LLM logs remain linked to an internal id.",
        "We do not sell personal data. Payment processing is handled by Stripe when configured; in development mode payments are simulated locally.",
      ]
    : [
        "By using joiara you agree to use it lawfully and respectfully. You are responsible for the characters you create, the content you share and how you interact with AI-generated responses.",
        "AI-generated content can be inaccurate or unexpected. Do not rely on joiara for medical, legal or financial advice. Adult romantic and NSFW content between consenting adults is permitted where indicated; content involving minors or illegal activity is prohibited.",
        "You retain ownership of the characters and feedback you create. We may remove content that violates these terms or applicable law and may suspend accounts used for abuse.",
        "Paid features use gems and memberships. In production, payments are processed by Stripe and purchases grant virtual items only; when Stripe keys are not configured, a local mock payment flow is used for development.",
      ];
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h(
        "div",
        { class: "page-top" },
        h(
          "button",
          { type: "button", class: "back-link", onclick: () => window.history.length > 1 ? router.navigate("/my/settings/about") : router.navigate("/home") },
          "‹ Back",
        ),
      ),
      h("h1", { class: "page-title" }, title),
      h("div", { class: "card stack" }, ...body.map((paragraph) => h("p", { class: "prose" }, paragraph))),
      h("p", { class: "phase-note" }, "Last updated: December 2026. This is placeholder legal copy for the joiara rebuild; replace it before a public launch."),
    ),
  );
}
