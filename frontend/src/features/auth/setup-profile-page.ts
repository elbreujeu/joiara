import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { appStore, logout, setUser } from "../../app/state";
import {
  field,
  fullErrorText,
  selectInput,
  setButtonBusy,
  textArea,
  textInput,
} from "../../ui/forms";
import { toast } from "../../ui/toast";
import { updateProfile, uploadAvatar } from "./auth-api";

export function renderSetupProfilePage(view: HTMLElement, router: Router): void {
  const user = appStore.getState().user;
  if (!user) {
    router.navigate("/login", { replace: true });
    return;
  }
  if (!user.profileSetupRequired) {
    router.navigate("/home", { replace: true });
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
    name: "name",
    autocomplete: "name",
    placeholder: "Your name",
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
    { name: "gender", value: user.gender || "" },
  );
  const ageInput = textInput({
    name: "age",
    type: "number",
    inputmode: "numeric",
    min: "18",
    max: "120",
    placeholder: "e.g. 25",
    required: true,
    value: user.age,
  });
  const introInput = textArea({
    name: "introduction",
    rows: "3",
    maxlength: "500",
    placeholder: "A little about you (optional)",
    value: user.introduction,
  });

  const errorBanner = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const submitBtn = h(
    "button",
    { type: "submit", class: "btn btn-primary btn-block" },
    "Complete setup",
  ) as HTMLButtonElement;

  avatarInput.addEventListener("change", async () => {
    const file = avatarInput.files?.[0];
    if (!file) return;
    errorBanner.hidden = true;
    avatarPreview.classList.add("is-busy");
    try {
      const result = await uploadAvatar(file);
      avatarUrl = result.imageUrl;
      renderPreview();
      toast("Photo uploaded.", "success");
    } catch (error) {
      errorBanner.hidden = false;
      errorBanner.textContent = fullErrorText(error);
    } finally {
      avatarPreview.classList.remove("is-busy");
      avatarInput.value = "";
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
        const name = nameInput.value.trim();
        const gender = genderSelect.value;
        const age = ageInput.value.trim();
        if (!name) {
          errorBanner.hidden = false;
          errorBanner.textContent = "Please enter your name.";
          nameInput.focus();
          return;
        }
        if (!gender) {
          errorBanner.hidden = false;
          errorBanner.textContent = "Please choose a gender.";
          genderSelect.focus();
          return;
        }
        if (!/^\d+$/.test(age) || Number(age) < 18 || Number(age) > 120) {
          errorBanner.hidden = false;
          errorBanner.textContent = "Age must be a number between 18 and 120.";
          ageInput.focus();
          return;
        }
        setButtonBusy(submitBtn, true, "Saving…", "Complete setup");
        try {
          const updated = await updateProfile({
            name,
            gender,
            age,
            introduction: introInput.value.trim(),
            ...(avatarUrl ? { avatarUrl } : {}),
            completeProfileSetup: true,
          });
          setUser(updated);
          toast("You're all set!", "success");
          router.navigate("/home", { replace: true });
        } catch (error) {
          errorBanner.hidden = false;
          errorBanner.textContent = fullErrorText(error);
          setButtonBusy(submitBtn, false, "Saving…", "Complete setup");
        }
      },
    },
    h(
      "div",
      { class: "avatar-upload" },
      avatarPreview,
      h(
        "label",
        { class: "btn btn-ghost btn-small upload-trigger" },
        "Upload photo",
        avatarInput,
      ),
    ),
    field("Name", nameInput, { hint: "Letters, numbers, spaces, apostrophes and hyphens." }),
    field("Gender", genderSelect),
    field("Age", ageInput, { hint: "You must be 18 or older to use joiara." }),
    field("About you", introInput, { hint: "Optional — up to 500 characters." }),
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
        { class: "auth-heading" },
        h("p", { class: "eyebrow" }, "Welcome"),
        h("h1", { class: "page-title" }, "Set up your profile"),
        h("p", { class: "muted" }, "Tell us a little about yourself before you start."),
      ),
      h("div", { class: "card" }, form),
      h(
        "button",
        {
          type: "button",
          class: "btn btn-ghost btn-block",
          onclick: async () => {
            await logout();
            router.navigate("/login", { replace: true });
          },
        },
        "Sign out",
      ),
    ),
  );

  nameInput.focus();
}
