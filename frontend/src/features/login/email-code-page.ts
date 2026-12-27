import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import { acceptLoginResult } from "../../app/state";
import {
  field,
  fullErrorText,
  setButtonBusy,
  textInput,
} from "../../ui/forms";
import { toast } from "../../ui/toast";
import {
  loginWithEmailCode,
  readDevOtp,
  requestEmailCode,
  storeDevOtp,
} from "../auth/auth-api";

export function renderEmailCodePage(view: HTMLElement, router: Router): void {
  const params = new URLSearchParams(window.location.search);
  const email = (params.get("email") ?? "").trim().toLowerCase();
  if (!email) {
    router.navigate("/login/email", { replace: true });
    return;
  }

  const codeInput = textInput({
    type: "text",
    name: "code",
    inputmode: "numeric",
    pattern: "[0-9]*",
    maxlength: "6",
    autocomplete: "one-time-code",
    placeholder: "000000",
    class: "input input--code",
  });
  const errorBanner = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const devHint = h("div", { class: "dev-hint", hidden: true });
  const resendBtn = h(
    "button",
    { type: "button", class: "btn btn-ghost btn-small" },
    "Resend code",
  ) as HTMLButtonElement;
  const verifyBtn = h(
    "button",
    { type: "submit", class: "btn btn-primary btn-block" },
    "Verify & sign in",
  ) as HTMLButtonElement;

  let cooldownTimer: number | undefined;

  function showDevHint(code: string) {
    devHint.hidden = false;
    devHint.replaceChildren(
      h("span", { class: "dev-hint-label" }, "Dev code:"),
      h("strong", null, code),
      h(
        "button",
        {
          type: "button",
          class: "btn btn-ghost btn-tiny",
          onclick: () => {
            codeInput.value = code;
            codeInput.focus();
          },
        },
        "Use",
      ),
    );
  }

  function startCooldown(seconds: number) {
    if (cooldownTimer) window.clearInterval(cooldownTimer);
    let remaining = seconds;
    const update = () => {
      if (!resendBtn.isConnected) {
        if (cooldownTimer) window.clearInterval(cooldownTimer);
        return;
      }
      if (remaining <= 0) {
        resendBtn.disabled = false;
        resendBtn.textContent = "Resend code";
        if (cooldownTimer) window.clearInterval(cooldownTimer);
        return;
      }
      resendBtn.disabled = true;
      resendBtn.textContent = `Resend in ${remaining}s`;
      remaining -= 1;
    };
    update();
    cooldownTimer = window.setInterval(update, 1000);
  }

  const existingDev = readDevOtp(email, "login");
  if (existingDev) showDevHint(existingDev);

  resendBtn.addEventListener("click", async () => {
    errorBanner.hidden = true;
    resendBtn.disabled = true;
    resendBtn.textContent = "Sending…";
    try {
      const result = await requestEmailCode(email, "login");
      if (result.devCode) {
        storeDevOtp({ email, purpose: "login", code: result.devCode });
        showDevHint(result.devCode);
      }
      toast("A new code has been sent.", "success");
      startCooldown(60);
    } catch (error) {
      errorBanner.hidden = false;
      errorBanner.textContent = fullErrorText(error);
      resendBtn.disabled = false;
      resendBtn.textContent = "Resend code";
    }
  });

  const form = h(
    "form",
    {
      class: "stack",
      novalidate: true,
      onsubmit: async (event: Event) => {
        event.preventDefault();
        const code = codeInput.value.replace(/\D/g, "").slice(0, 6);
        codeInput.value = code;
        if (code.length !== 6) {
          errorBanner.hidden = false;
          errorBanner.textContent = "Enter the 6-digit code from your email.";
          codeInput.focus();
          return;
        }
        errorBanner.hidden = true;
        setButtonBusy(verifyBtn, true, "Verifying…", "Verify & sign in");
        try {
          const result = await loginWithEmailCode(email, code);
          acceptLoginResult(result);
          toast(result.isNewUser ? "Welcome to joiara!" : "Welcome back!", "success");
          router.navigate(
            result.user.profileSetupRequired ? "/setup-profile" : "/home",
            { replace: true },
          );
        } catch (error) {
          errorBanner.hidden = false;
          errorBanner.textContent = fullErrorText(error);
          setButtonBusy(verifyBtn, false, "Verifying…", "Verify & sign in");
        }
      },
    },
    h(
      "div",
      { class: "code-header" },
      h("p", { class: "muted" }, "Code sent to"),
      h("strong", null, email),
      h("a", { class: "link-small", href: "/login/email", "data-link": "" }, "Change email"),
    ),
    field("6-digit code", codeInput),
    devHint,
    errorBanner,
    verifyBtn,
    h("div", { class: "resend-row" }, resendBtn),
  );

  replaceContent(
    view,
    h(
      "section",
      { class: "page auth-page" },
      h(
        "div",
        { class: "page-top" },
        h("a", { class: "back-link", href: "/login/email", "data-link": "" }, "‹ " + t("settings.back")),
      ),
      h("h1", { class: "page-title" }, "Enter your code"),
      h("div", { class: "card" }, form),
    ),
  );
  startCooldown(60);
  codeInput.focus();
}
