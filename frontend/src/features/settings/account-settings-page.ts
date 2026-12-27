import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { t } from "../../core/i18n";
import { appStore, clearSessionHintCookie, refreshMe, setUser } from "../../app/state";
import { confirmDialog } from "../../ui/modal";
import { toast } from "../../ui/toast";
import {
  field,
  fullErrorText,
  selectInput,
  setButtonBusy,
  textArea,
  textInput,
} from "../../ui/forms";
import {
  changePassword,
  deleteAccount,
  updateProfile,
  uploadAvatar,
} from "../auth/auth-api";

export function renderAccountSettingsPage(view: HTMLElement, router: Router): void {
  const user = appStore.getState().user;
  if (!user) {
    router.navigate("/login", { replace: true });
    return;
  }

  let avatarUrl = user.avatar || "";
  const avatarPreview = h("div", { class: "avatar-upload-preview" });
  const renderPreview = () => {
    avatarPreview.replaceChildren(
      avatarUrl
        ? h("img", { src: avatarUrl, alt: "Avatar preview", class: "avatar-image" })
        : h("span", { class: "avatar-initial" }, (user.name || user.email || "J")[0]!.toUpperCase()),
    );
  };
  renderPreview();

  const avatarInput = h("input", {
    type: "file",
    accept: "image/jpeg,image/png,image/webp",
    class: "file-input",
  }) as HTMLInputElement;

  const nameInput = textInput({
    autocomplete: "name",
    maxlength: "30",
    required: true,
    value: user.name,
  });
  const genderSelect = selectInput(
    [
      { value: "", label: "Select gender" },
      { value: "female", label: "Female" },
      { value: "male", label: "Male" },
      { value: "non_binary", label: "Non-binary" },
      { value: "other", label: "Other" },
    ],
    { value: user.gender || "" },
  );
  const ageInput = textInput({
    type: "number",
    min: "18",
    max: "120",
    value: user.age,
  });
  const introInput = textArea({
    rows: "3",
    maxlength: "500",
    value: user.introduction,
  });
  const profileError = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const profileSuccess = h("div", { class: "form-message form-message--success", hidden: true, role: "status" });
  const saveBtn = h("button", { type: "submit", class: "btn btn-primary btn-block" }, "Save profile") as HTMLButtonElement;

  avatarInput.addEventListener("change", async () => {
    const file = avatarInput.files?.[0];
    if (!file) return;
    profileError.hidden = true;
    avatarPreview.classList.add("is-busy");
    try {
      const result = await uploadAvatar(file);
      avatarUrl = result.imageUrl;
      renderPreview();
      toast("Photo uploaded. Remember to save your profile.", "success");
    } catch (error) {
      profileError.hidden = false;
      profileError.textContent = fullErrorText(error);
    } finally {
      avatarPreview.classList.remove("is-busy");
      avatarInput.value = "";
    }
  });

  const profileForm = h(
    "form",
    {
      class: "stack",
      novalidate: true,
      onsubmit: async (event: Event) => {
        event.preventDefault();
        profileError.hidden = true;
        profileSuccess.hidden = true;
        const name = nameInput.value.trim();
        const gender = genderSelect.value;
        const age = ageInput.value.trim();
        setButtonBusy(saveBtn, true, "Saving…", "Save profile");
        try {
          const updated = await updateProfile({
            name,
            gender,
            age,
            introduction: introInput.value.trim(),
            ...(avatarUrl ? { avatarUrl } : {}),
          });
          setUser(updated);
          profileSuccess.hidden = false;
          profileSuccess.textContent = "Profile saved.";
          toast("Profile saved.", "success");
        } catch (error) {
          profileError.hidden = false;
          profileError.textContent = fullErrorText(error);
        } finally {
          setButtonBusy(saveBtn, false, "Saving…", "Save profile");
        }
      },
    },
    h(
      "div",
      { class: "avatar-upload" },
      avatarPreview,
      h("label", { class: "btn btn-ghost btn-small upload-trigger" }, "Change photo", avatarInput),
    ),
    field("Name", nameInput),
    field("Gender", genderSelect),
    field("Age", ageInput),
    field("About you", introInput),
    profileError,
    profileSuccess,
    saveBtn,
  );

  // Password section
  const currentPwInput = textInput({
    type: "password",
    autocomplete: "current-password",
    placeholder: "Current password",
  });
  const newPwInput = textInput({
    type: "password",
    autocomplete: "new-password",
    placeholder: "New password (8+ characters)",
  });
  const confirmPwInput = textInput({
    type: "password",
    autocomplete: "new-password",
    placeholder: "Repeat new password",
  });
  const pwError = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const pwSuccess = h("div", { class: "form-message form-message--success", hidden: true, role: "status" });
  const pwBtn = h(
    "button",
    { type: "submit", class: "btn btn-block" },
    user.hasPassword ? "Change password" : "Set password",
  ) as HTMLButtonElement;

  const passwordForm = h(
    "form",
    {
      class: "stack",
      novalidate: true,
      onsubmit: async (event: Event) => {
        event.preventDefault();
        pwError.hidden = true;
        pwSuccess.hidden = true;
        if (user.hasPassword && !currentPwInput.value) {
          pwError.hidden = false;
          pwError.textContent = "Enter your current password.";
          return;
        }
        if (newPwInput.value.length < 8) {
          pwError.hidden = false;
          pwError.textContent = "New password must be at least 8 characters.";
          return;
        }
        if (newPwInput.value !== confirmPwInput.value) {
          pwError.hidden = false;
          pwError.textContent = "New passwords do not match.";
          return;
        }
        setButtonBusy(pwBtn, true, "Saving…", user.hasPassword ? "Change password" : "Set password");
        try {
          await changePassword(
            user.hasPassword ? currentPwInput.value : null,
            newPwInput.value,
          );
          currentPwInput.value = "";
          newPwInput.value = "";
          confirmPwInput.value = "";
          await refreshMe();
          pwSuccess.hidden = false;
          pwSuccess.textContent = "Password updated.";
          toast("Password updated.", "success");
        } catch (error) {
          pwError.hidden = false;
          pwError.textContent = fullErrorText(error);
        } finally {
          setButtonBusy(pwBtn, false, "Saving…", user.hasPassword ? "Change password" : "Set password");
        }
      },
    },
    user.hasPassword ? field("Current password", currentPwInput) : null,
    field("New password", newPwInput, { hint: "At least 8 characters." }),
    field("Confirm new password", confirmPwInput),
    pwError,
    pwSuccess,
    pwBtn,
  );

  const deleteBtn = h(
    "button",
    {
      type: "button",
      class: "btn btn-danger btn-block",
      onclick: async () => {
        const confirmed = await confirmDialog({
          title: "Delete your account?",
          message:
            "This permanently deletes your profile, characters, chats and wallet. This action cannot be undone.",
          confirmText: "Delete account",
          danger: true,
        });
        if (!confirmed) return;
        try {
          await deleteAccount();
          clearSessionHintCookie();
          appStore.setState({ user: null });
          toast("Account deleted.", "info");
          router.navigate("/login", { replace: true });
        } catch (error) {
          toast(fullErrorText(error), "error");
        }
      },
    },
    "Delete account",
  );

  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h(
        "div",
        { class: "page-top" },
        h("a", { class: "back-link", href: "/my/settings", "data-link": "" }, "‹ " + t("settings.back")),
      ),
      h("h1", { class: "page-title" }, "Account"),
      h(
        "div",
        { class: "card list-card" },
        h("div", { class: "list-row" }, h("span", { class: "muted" }, "Email"), h("span", null, user.email)),
        h("div", { class: "list-row" }, h("span", { class: "muted" }, "User ID"), h("span", null, String(user.uid))),
        h("div", { class: "list-row" }, h("span", { class: "muted" }, "Sign-in method"), h("span", null, user.loginProvider)),
      ),
      h("h2", { class: "section-title" }, "Profile"),
      h("div", { class: "card" }, profileForm),
      h("h2", { class: "section-title" }, "Password"),
      h("div", { class: "card" }, passwordForm),
      h("h2", { class: "section-title section-title--danger" }, "Danger zone"),
      h(
        "div",
        { class: "card card--danger" },
        h(
          "p",
          { class: "muted small" },
          "Your personal data will be anonymized and all sessions revoked. Audit and LLM logs stay linked to an internal id only.",
        ),
        deleteBtn,
      ),
    ),
  );
}
