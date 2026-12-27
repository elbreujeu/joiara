import { h } from "../core/dom";

export interface ConfirmOptions {
  title: string;
  message: string;
  confirmText?: string;
  cancelText?: string;
  danger?: boolean;
}

export function confirmDialog(options: ConfirmOptions): Promise<boolean> {
  return new Promise((resolve) => {
    const dialog = h("dialog", { class: "app-dialog" }) as HTMLDialogElement;
    let resolved = false;
    const close = (value: boolean) => {
      if (resolved) return;
      resolved = true;
      resolve(value);
      dialog.close();
      dialog.remove();
    };

    const cancelBtn = h(
      "button",
      { type: "button", class: "btn btn-ghost", onclick: () => close(false) },
      options.cancelText ?? "Cancel",
    );
    const okBtn = h(
      "button",
      {
        type: "button",
        class: `btn ${options.danger ? "btn-danger" : "btn-primary"}`,
        onclick: () => close(true),
      },
      options.confirmText ?? "Confirm",
    );

    dialog.appendChild(
      h(
        "div",
        { class: "dialog-content" },
        h("h2", { class: "dialog-title" }, options.title),
        h("p", { class: "muted dialog-message" }, options.message),
        h("div", { class: "dialog-actions" }, cancelBtn, okBtn),
      ),
    );
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      close(false);
    });
    document.body.appendChild(dialog);
    dialog.showModal();
  });
}

export function openModal(
  content: HTMLElement,
  options: { onClose?: () => void } = {},
): () => void {
  const dialog = h("dialog", { class: "app-dialog" }) as HTMLDialogElement;
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    dialog.close();
    dialog.remove();
    options.onClose?.();
  };
  dialog.appendChild(h("div", { class: "dialog-content dialog-content--wide" }, content));
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    close();
  });
  document.body.appendChild(dialog);
  dialog.showModal();
  return close;
}
