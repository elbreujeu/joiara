import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import { acceptLoginResult } from "../../app/state";
import { field, fullErrorText, setButtonBusy, textInput } from "../../ui/forms";
import { toast } from "../../ui/toast";
import {
  loginWithPassword,
  registerWithPassword,
  requestEmailCode,
  requestPasswordReset,
  resetPassword,
  storeDevOtp,
} from "../auth/auth-api";

type Mode = "login" | "register" | "forgot";

export function renderPasswordPage(view: HTMLElement, router: Router): void {
  const queryMode = new URLSearchParams(window.location.search).get("mode");
  let mode: Mode =
    queryMode === "register" || queryMode === "forgot" ? queryMode : "login";
  let notice = "";
  let prefillEmail = "";
  let timer: number | undefined;

  function clearTimer() {
    if (timer) {
      window.clearInterval(timer);
      timer = undefined;
    }
  }

  function devHintElement(code: string | null, onUse: (code: string) => void): HTMLElement | null {
    if (!code) return null;
    return h(
      "div",
      { class: "dev-hint" },
      h("span", { class: "dev-hint-label" }, "Dev code:"),
      h("strong", null, code),
      h(
        "button",
        {
          type: "button",
          class: "btn btn-ghost btn-tiny",
          onclick: () => onUse(code),
        },
        "Use",
      ),
    );
  }

  function startCooldown(button: HTMLButtonElement, seconds: number, idleText: string) {
    clearTimer();
    let remaining = seconds;
    const update = () => {
      if (!button.isConnected) {
        clearTimer();
        return;
      }
      if (remaining <= 0) {
        button.disabled = false;
        button.textContent = idleText;
        clearTimer();
        return;
      }
      button.disabled = true;
      button.textContent = `Resend in ${remaining}s`;
      remaining -= 1;
    };
    update();
    timer = window.setInterval(update, 1000);
  }

  function renderTabs(): HTMLElement {
    const tabSpec: Array<{ id: Mode; label: string }> = [
      { id: "login", label: "Sign in" },
      { id: "register", label: "Create account" },
      { id: "forgot", label: "Forgot password" },
    ];
    return h(
      "div",
      { class: "segmented", role: "tablist" },
      ...tabSpec.map((tab) =>
        h(
          "button",
          {
            type: "button",
            role: "tab",
            class: `seg-tab${mode === tab.id ? " is-active" : ""}`,
            "aria-selected": mode === tab.id ? "true" : "false",
            onclick: () => {
              if (mode === tab.id) return;
              clearTimer();
              mode = tab.id;
              notice = "";
              render();
            },
          },
          tab.label,
        ),
      ),
    );
  }

  function navigateAfterLogin(profileSetupRequired: boolean) {
    router.navigate(profileSetupRequired ? "/setup-profile" : "/home", { replace: true });
  }

  function renderLoginForm(): HTMLElement {
    const emailInput = textInput({
      type: "email",
      name: "email",
      autocomplete: "email",
      placeholder: "you@example.com",
      required: true,
      value: prefillEmail,
    });
    const passwordInput = textInput({
      type: "password",
      name: "password",
      autocomplete: "current-password",
      placeholder: "Your password",
      required: true,
    });
    const errorBanner = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
    const submitBtn = h(
      "button",
      { type: "submit", class: "btn btn-primary btn-block" },
      "Sign in",
    ) as HTMLButtonElement;

    return h(
      "form",
      {
        class: "stack",
        novalidate: true,
        onsubmit: async (event: Event) => {
          event.preventDefault();
          errorBanner.hidden = true;
          const email = emailInput.value.trim();
          const password = passwordInput.value;
          if (!email || !password) {
            errorBanner.hidden = false;
            errorBanner.textContent = "Enter your email and password.";
            return;
          }
          setButtonBusy(submitBtn, true, "Signing in…", "Sign in");
          try {
            const result = await loginWithPassword(email, password);
            acceptLoginResult(result);
            toast("Welcome back!", "success");
            navigateAfterLogin(result.user.profileSetupRequired);
          } catch (error) {
            errorBanner.hidden = false;
            errorBanner.textContent = fullErrorText(error);
            setButtonBusy(submitBtn, false, "Signing in…", "Sign in");
          }
        },
      },
      field("Email", emailInput),
      field("Password", passwordInput),
      errorBanner,
      submitBtn,
    );
  }

  function renderRegisterFlow(): HTMLElement {
    let stage: "form" | "code" = "form";
    let pendingEmail = "";
    let pendingPassword = "";
    let pendingCode = "";

    const container = h("div", { class: "stack" });

    function drawCodeStep() {
      const codeInput = textInput({
        type: "text",
        inputmode: "numeric",
        maxlength: "6",
        autocomplete: "one-time-code",
        placeholder: "000000",
        class: "input input--code",
      });
      const errorBanner = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
      const devHint = devHintElement(pendingCode || null, (c) => {
        codeInput.value = c;
        codeInput.focus();
      });
      const resendBtn = h("button", { type: "button", class: "btn btn-ghost btn-small" }, "Resend code") as HTMLButtonElement;
      const verifyBtn = h("button", { type: "submit", class: "btn btn-primary btn-block" }, "Create account") as HTMLButtonElement;

      resendBtn.addEventListener("click", async () => {
        errorBanner.hidden = true;
        resendBtn.disabled = true;
        resendBtn.textContent = "Sending…";
        try {
          const result = await requestEmailCode(pendingEmail, "signup");
          if (result.devCode) {
            pendingCode = result.devCode;
            storeDevOtp({ email: pendingEmail, purpose: "signup", code: result.devCode });
            if (devHint) devHint.replaceWith(devHintElement(pendingCode, (c) => { codeInput.value = c; })!);
          }
          toast("A new code has been sent.", "success");
          startCooldown(resendBtn, 60, "Resend code");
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
            if (code.length !== 6) {
              errorBanner.hidden = false;
              errorBanner.textContent = "Enter the 6-digit code from your email.";
              return;
            }
            errorBanner.hidden = true;
            setButtonBusy(verifyBtn, true, "Creating account…", "Create account");
            try {
              const result = await registerWithPassword(pendingEmail, code, pendingPassword);
              acceptLoginResult(result);
              toast("Welcome to joiara!", "success");
              navigateAfterLogin(result.user.profileSetupRequired);
            } catch (error) {
              errorBanner.hidden = false;
              errorBanner.textContent = fullErrorText(error);
              setButtonBusy(verifyBtn, false, "Creating account…", "Create account");
            }
          },
        },
        h(
          "div",
          { class: "code-header" },
          h("p", { class: "muted" }, "Code sent to"),
          h("strong", null, pendingEmail),
        ),
        field("6-digit code", codeInput),
        devHint,
        errorBanner,
        verifyBtn,
        h(
          "div",
          { class: "resend-row" },
          resendBtn,
          h(
            "button",
            {
              type: "button",
              class: "btn btn-ghost btn-small",
              onclick: () => {
                clearTimer();
                stage = "form";
                draw();
              },
            },
            "Back",
          ),
        ),
      );
      replaceContent(container, form);
      startCooldown(resendBtn, 60, "Resend code");
      codeInput.focus();
    }

    function drawFormStep() {
      const emailInput = textInput({
        type: "email",
        autocomplete: "email",
        placeholder: "you@example.com",
        required: true,
        value: prefillEmail,
      });
      const passwordInput = textInput({
        type: "password",
        autocomplete: "new-password",
        placeholder: "At least 8 characters",
        required: true,
      });
      const confirmInput = textInput({
        type: "password",
        autocomplete: "new-password",
        placeholder: "Repeat password",
        required: true,
      });
      const errorBanner = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
      const submitBtn = h("button", { type: "submit", class: "btn btn-primary btn-block" }, "Continue") as HTMLButtonElement;

      const form = h(
        "form",
        {
          class: "stack",
          novalidate: true,
          onsubmit: async (event: Event) => {
            event.preventDefault();
            errorBanner.hidden = true;
            const email = emailInput.value.trim();
            const password = passwordInput.value;
            if (!email) {
              errorBanner.hidden = false;
              errorBanner.textContent = "Enter your email address.";
              return;
            }
            if (password.length < 8) {
              errorBanner.hidden = false;
              errorBanner.textContent = "Password must be at least 8 characters.";
              return;
            }
            if (password !== confirmInput.value) {
              errorBanner.hidden = false;
              errorBanner.textContent = "Passwords do not match.";
              return;
            }
            setButtonBusy(submitBtn, true, "Sending code…", "Continue");
            try {
              const result = await requestEmailCode(email, "signup");
              pendingEmail = email;
              pendingPassword = password;
              if (result.devCode) {
                pendingCode = result.devCode;
                storeDevOtp({ email, purpose: "signup", code: result.devCode });
              } else {
                pendingCode = "";
              }
              stage = "code";
              draw();
            } catch (error) {
              errorBanner.hidden = false;
              errorBanner.textContent = fullErrorText(error);
              setButtonBusy(submitBtn, false, "Sending code…", "Continue");
            }
          },
        },
        field("Email", emailInput),
        field("Password", passwordInput, { hint: "At least 8 characters." }),
        field("Confirm password", confirmInput),
        errorBanner,
        submitBtn,
      );
      replaceContent(container, form);
      emailInput.focus();
    }

    function draw() {
      if (stage === "code") drawCodeStep();
      else drawFormStep();
    }
    draw();
    return container;
  }

  function renderForgotFlow(): HTMLElement {
    let stage: "form" | "code" = "form";
    let pendingEmail = "";
    let pendingCode = "";

    const container = h("div", { class: "stack" });

    function drawCodeStep() {
      const codeInput = textInput({
        type: "text",
        inputmode: "numeric",
        maxlength: "6",
        autocomplete: "one-time-code",
        placeholder: "000000",
        class: "input input--code",
      });
      const passwordInput = textInput({
        type: "password",
        autocomplete: "new-password",
        placeholder: "New password (8+ characters)",
        required: true,
      });
      const confirmInput = textInput({
        type: "password",
        autocomplete: "new-password",
        placeholder: "Repeat new password",
        required: true,
      });
      const errorBanner = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
      const devHint = devHintElement(pendingCode || null, (c) => {
        codeInput.value = c;
        codeInput.focus();
      });
      const resendBtn = h("button", { type: "button", class: "btn btn-ghost btn-small" }, "Resend code") as HTMLButtonElement;
      const submitBtn = h("button", { type: "submit", class: "btn btn-primary btn-block" }, "Set new password") as HTMLButtonElement;

      resendBtn.addEventListener("click", async () => {
        errorBanner.hidden = true;
        resendBtn.disabled = true;
        resendBtn.textContent = "Sending…";
        try {
          const result = await requestPasswordReset(pendingEmail);
          if (result.devCode) {
            pendingCode = result.devCode;
            storeDevOtp({ email: pendingEmail, purpose: "password_reset", code: result.devCode });
            if (devHint) devHint.replaceWith(devHintElement(pendingCode, (c) => { codeInput.value = c; })!);
          }
          toast("A new code has been sent.", "success");
          startCooldown(resendBtn, 60, "Resend code");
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
            errorBanner.hidden = true;
            const code = codeInput.value.replace(/\D/g, "").slice(0, 6);
            if (code.length !== 6) {
              errorBanner.hidden = false;
              errorBanner.textContent = "Enter the 6-digit code from your email.";
              return;
            }
            if (passwordInput.value.length < 8) {
              errorBanner.hidden = false;
              errorBanner.textContent = "Password must be at least 8 characters.";
              return;
            }
            if (passwordInput.value !== confirmInput.value) {
              errorBanner.hidden = false;
              errorBanner.textContent = "Passwords do not match.";
              return;
            }
            setButtonBusy(submitBtn, true, "Saving…", "Set new password");
            try {
              await resetPassword(pendingEmail, code, passwordInput.value);
              notice = "Password updated. You can sign in with your new password now.";
              prefillEmail = pendingEmail;
              clearTimer();
              mode = "login";
              render();
            } catch (error) {
              errorBanner.hidden = false;
              errorBanner.textContent = fullErrorText(error);
              setButtonBusy(submitBtn, false, "Saving…", "Set new password");
            }
          },
        },
        h(
          "div",
          { class: "code-header" },
          h("p", { class: "muted" }, "If an account exists for"),
          h("strong", null, pendingEmail),
          h("p", { class: "muted small" }, "we sent a 6-digit reset code."),
        ),
        field("6-digit code", codeInput),
        devHint,
        field("New password", passwordInput, { hint: "At least 8 characters." }),
        field("Confirm new password", confirmInput),
        errorBanner,
        submitBtn,
        h(
          "div",
          { class: "resend-row" },
          resendBtn,
          h(
            "button",
            {
              type: "button",
              class: "btn btn-ghost btn-small",
              onclick: () => {
                clearTimer();
                stage = "form";
                draw();
              },
            },
            "Back",
          ),
        ),
      );
      replaceContent(container, form);
      startCooldown(resendBtn, 60, "Resend code");
      codeInput.focus();
    }

    function drawFormStep() {
      const emailInput = textInput({
        type: "email",
        autocomplete: "email",
        placeholder: "you@example.com",
        required: true,
        value: prefillEmail,
      });
      const errorBanner = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
      const submitBtn = h("button", { type: "submit", class: "btn btn-primary btn-block" }, "Send reset code") as HTMLButtonElement;

      const form = h(
        "form",
        {
          class: "stack",
          novalidate: true,
          onsubmit: async (event: Event) => {
            event.preventDefault();
            errorBanner.hidden = true;
            const email = emailInput.value.trim();
            if (!email) {
              errorBanner.hidden = false;
              errorBanner.textContent = "Enter your email address.";
              return;
            }
            setButtonBusy(submitBtn, true, "Sending…", "Send reset code");
            try {
              const result = await requestPasswordReset(email);
              pendingEmail = email;
              pendingCode = result.devCode ?? "";
              if (result.devCode) {
                storeDevOtp({ email, purpose: "password_reset", code: result.devCode });
              }
              stage = "code";
              draw();
            } catch (error) {
              errorBanner.hidden = false;
              errorBanner.textContent = fullErrorText(error);
              setButtonBusy(submitBtn, false, "Sending…", "Send reset code");
            }
          },
        },
        field("Email", emailInput, { hint: "We'll send a reset code if an account exists." }),
        errorBanner,
        submitBtn,
      );
      replaceContent(container, form);
      emailInput.focus();
    }

    function draw() {
      if (stage === "code") drawCodeStep();
      else drawFormStep();
    }
    draw();
    return container;
  }

  function render() {
    clearTimer();
    let content: HTMLElement;
    if (mode === "login") content = renderLoginForm();
    else if (mode === "register") content = renderRegisterFlow();
    else content = renderForgotFlow();

    const devExisting =
      mode === "forgot"
        ? null
        : null;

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
          h("h1", { class: "page-title" }, "Password sign-in"),
          h("p", { class: "muted" }, "Sign in, create an account, or reset your password."),
        ),
        renderTabs(),
        notice
          ? h("div", { class: "form-message form-message--success", role: "status" }, notice)
          : null,
        h("div", { class: "card" }, content),
        devExisting,
      ),
    );
  }

  render();
}
