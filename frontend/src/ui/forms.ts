import { h, type Child } from "../core/dom";
import { ApiError } from "../api/client";

export function field(
  label: string,
  control: Node,
  options: { hint?: string; error?: string } = {},
): HTMLElement {
  return h(
    "label",
    { class: "field" },
    h("span", { class: "field-label" }, label),
    control,
    options.hint ? h("span", { class: "field-hint" }, options.hint) : null,
    options.error ? h("span", { class: "field-error" }, options.error) : null,
  );
}

export function textInput(
  props: Record<string, unknown> = {},
): HTMLInputElement {
  return h("input", { class: "input", ...props }) as HTMLInputElement;
}

export function textArea(
  props: Record<string, unknown> = {},
): HTMLTextAreaElement {
  return h("textarea", { class: "input textarea", ...props }) as HTMLTextAreaElement;
}

export function selectInput(
  options: Array<{ value: string; label: string }>,
  props: Record<string, unknown> = {},
): HTMLSelectElement {
  const { value, ...rest } = props;
  const select = h("select", { class: "input select", ...rest }) as HTMLSelectElement;
  for (const opt of options) {
    const option = document.createElement("option");
    option.value = opt.value;
    option.textContent = opt.label;
    select.appendChild(option);
  }
  select.value = value === undefined || value === null ? "" : String(value);
  return select;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "login_method_conflict") {
      const method = String(error.data?.lastLoginMethod ?? "");
      if (method) {
        return `This email is linked to ${method} sign-in. Please use that method instead.`;
      }
    }
    if (error.code === "network_error") {
      return "Network error. Please check your connection and try again.";
    }
    return error.message;
  }
  if (error instanceof Error) return error.message;
  return "Something went wrong. Please try again.";
}

export function fieldErrors(error: unknown): Record<string, string> {
  return error instanceof ApiError && error.fields ? error.fields : {};
}

export function fullErrorText(error: unknown): string {
  const base = errorMessage(error);
  const fields = fieldErrors(error);
  const entries = Object.entries(fields);
  if (!entries.length) return base;
  return `${base}: ${entries.map(([key, value]) => `${key} — ${value}`).join("; ")}`;
}

export function formMessage(
  view: HTMLElement,
  message: string,
  kind: "error" | "success" | "info" = "error",
): void {
  view.textContent = message;
  view.className = `form-message form-message--${kind}`;
  view.hidden = !message;
}

export function clearFormMessage(view: HTMLElement): void {
  view.textContent = "";
  view.hidden = true;
}

export function setButtonBusy(
  button: HTMLButtonElement,
  busy: boolean,
  busyText: string,
  idleText: string,
): void {
  button.disabled = busy;
  button.classList.toggle("is-busy", busy);
  button.textContent = busy ? busyText : idleText;
}

export function buttonContent(...children: Child[]): HTMLButtonElement {
  return h("button", { class: "btn btn-primary btn-block", type: "submit" }, ...children) as HTMLButtonElement;
}

export function createErrorBanner(): HTMLElement {
  return h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
}

export function createNoticeBanner(): HTMLElement {
  return h("div", { class: "form-message form-message--info", hidden: true });
}
