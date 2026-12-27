import type { Router } from "../../core/router";
import { ApiError } from "../../api/client";
import { h, replaceContent } from "../../core/dom";
import { appStore } from "../../app/state";
import {
  errorMessage,
  fieldErrors,
  fullErrorText,
  selectInput,
  setButtonBusy,
  textArea,
  textInput,
} from "../../ui/forms";
import { confirmDialog } from "../../ui/modal";
import { toast } from "../../ui/toast";
import {
  clearDraft,
  createCharacter,
  emptyCharacterPayload,
  getCharacter,
  getDraft,
  saveDraft,
  updateCharacter,
  uploadCharacterImage,
  type CharacterPayload,
} from "./characters-api";
import { validateCharacterForm } from "./validation";

const GENDER_OPTIONS = [
  { value: "", label: "Select gender" },
  { value: "female", label: "Female" },
  { value: "male", label: "Male" },
  { value: "non_binary", label: "Non-binary" },
];

export function renderCharacterCreatePage(view: HTMLElement, router: Router): void {
  void initForm(view, router, { mode: "create" });
}

export function renderCharacterEditPage(
  view: HTMLElement,
  router: Router,
  characterIdRaw: string,
): void {
  const characterId = Number(characterIdRaw);
  if (!Number.isInteger(characterId) || characterId <= 0) {
    renderEditError(view, "Character not found");
    return;
  }
  void initForm(view, router, { mode: "edit", characterId });
}

function renderEditError(view: HTMLElement, message: string): void {
  replaceContent(
    view,
    h(
      "section",
      { class: "page gate-page" },
      h("div", { class: "brand-orb brand-orb--gate" }, "!"),
      h("h1", { class: "gate-title" }, message),
      h("a", { class: "btn btn-primary", href: "/home", "data-link": "" }, "Go home"),
    ),
  );
}

function loadingView(view: HTMLElement, title: string): void {
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, title),
      h("div", { class: "card stack" },
        h("div", { class: "skeleton skeleton-line" }),
        h("div", { class: "skeleton skeleton-line" }),
        h("div", { class: "skeleton skeleton-line skeleton-line--medium" }),
      ),
    ),
  );
}

async function initForm(
  view: HTMLElement,
  router: Router,
  options: { mode: "create" } | { mode: "edit"; characterId: number },
): Promise<void> {
  const isEdit = options.mode === "edit";
  const title = isEdit ? "Edit character" : "Create character";
  loadingView(view, title);

  let payload: CharacterPayload = emptyCharacterPayload();
  let draftStatus = "";
  let backHref = "/home";

  if (isEdit && options.mode === "edit") {
    backHref = `/home/characters/${options.characterId}`;
    try {
      const detail = await getCharacter(options.characterId);
      if (!detail.owner || detail.status === "deleted") {
        renderEditError(view, "This character cannot be edited from the current account.");
        return;
      }
      payload = {
        name: detail.name,
        gender: detail.gender,
        age: detail.age,
        height: detail.height,
        identity: detail.identity,
        customIdentity: detail.customIdentity,
        tags: detail.tags,
        profile: detail.profile,
        openingMessage: detail.openingMessage,
        background: detail.background,
        visibility: detail.visibility,
        language: detail.language || "en",
        imageUrl: detail.image,
      };
    } catch (error) {
      renderEditError(view, fullErrorText(error));
      return;
    }
  } else {
    try {
      const draft = await getDraft();
      if (draft.hasDraft && draft.draft) {
        const d = draft.draft;
        payload = {
          ...payload,
          name: d.name ?? "",
          gender: d.gender ?? "",
          age: d.age ?? "",
          height: d.height ?? "",
          identity: d.identity ?? "",
          customIdentity: d.customIdentity ?? "",
          tags: Array.isArray(d.tags) ? d.tags : [],
          profile: d.profile ?? "",
          openingMessage: d.openingMessage ?? "",
          background: d.background ?? "",
          visibility: d.visibility === "private" ? "private" : "public",
          language: d.language ?? "en",
          imageUrl: d.imageUrl ?? "",
        };
        draftStatus = "Draft restored.";
      }
    } catch {
      draftStatus = "Draft could not be loaded. You can still create a character.";
    }
  }

  buildForm(view, router, options, payload, draftStatus, backHref);
}

function buildForm(
  view: HTMLElement,
  router: Router,
  options: { mode: "create" } | { mode: "edit"; characterId: number },
  initialPayload: CharacterPayload,
  initialDraftStatus: string,
  backHref: string,
): void {
  const isEdit = options.mode === "edit";
  const configTags = appStore.getState().config?.tags ?? [];
  const availableTags = [...new Set([...configTags, ...initialPayload.tags])];
  const selectedTags = new Set(initialPayload.tags);
  let avatarUrl = initialPayload.imageUrl;
  let hasUserEdited = false;
  let draftTimer: number | undefined;

  const errorEls: Record<string, HTMLElement> = {};
  function makeError(key: string): HTMLElement {
    const el = h("span", { class: "field-error", hidden: true });
    errorEls[key] = el;
    return el;
  }
  function fieldBlock(label: string, control: Node, key: string, hint?: string, required = false): HTMLElement {
    return h(
      "label",
      { class: "field" },
      h("span", { class: "field-label" }, label, required ? h("span", { class: "required-star" }, " *") : null),
      control,
      hint ? h("span", { class: "field-hint" }, hint) : null,
      makeError(key),
    );
  }
  function setErrors(map: Record<string, string>, general = "") {
    for (const el of Object.values(errorEls)) {
      el.hidden = true;
      el.textContent = "";
    }
    let unknown = false;
    for (const [key, message] of Object.entries(map)) {
      const el = errorEls[key];
      if (el) {
        el.hidden = false;
        el.textContent = message;
      } else {
        unknown = true;
      }
    }
    if (general) {
      banner.hidden = false;
      banner.textContent = general;
    } else if (unknown) {
      banner.hidden = false;
      banner.textContent = "Please review the highlighted fields.";
    } else {
      banner.hidden = true;
      banner.textContent = "";
    }
  }

  const avatarPreview = h("div", { class: "avatar-upload-preview character-avatar-preview" });
  const renderPreview = () => {
    avatarPreview.replaceChildren(
      avatarUrl
        ? h("img", { src: avatarUrl, alt: "Character image", class: "avatar-image" })
        : h("span", { class: "avatar-initial" }, "✦"),
    );
  };
  renderPreview();

  const avatarInput = h("input", {
    type: "file",
    accept: "image/jpeg,image/png,image/webp",
    class: "file-input",
  }) as HTMLInputElement;

  const nameInput = textInput({
    value: initialPayload.name,
    maxlength: "20",
    autocomplete: "off",
    placeholder: "Character name",
  });
  const genderSelect = selectInput(GENDER_OPTIONS, { value: initialPayload.gender });
  const ageInput = textInput({
    value: initialPayload.age,
    type: "number",
    min: "18",
    max: "120",
    inputmode: "numeric",
    placeholder: "18+",
  });
  const heightInput = textInput({
    value: initialPayload.height,
    type: "number",
    min: "50",
    max: "260",
    inputmode: "numeric",
    placeholder: "cm (optional)",
  });
  const identityInput = textInput({
    value: initialPayload.identity,
    maxlength: "50",
    placeholder: "e.g. Starship Engineer",
  });
  const customIdentityInput = textInput({
    value: initialPayload.customIdentity,
    maxlength: "50",
    placeholder: "Optional custom occupation",
  });
  const profileInput = textArea({
    value: initialPayload.profile,
    rows: "4",
    maxlength: "2000",
    placeholder: "Who is this character?",
  });
  const openingInput = textArea({
    value: initialPayload.openingMessage,
    rows: "3",
    maxlength: "500",
    placeholder: "The first message they send you",
  });
  const backgroundInput = textArea({
    value: initialPayload.background,
    rows: "3",
    maxlength: "3000",
    placeholder: "Backstory and world details (optional)",
  });
  const visibilitySelect = selectInput(
    [
      { value: "public", label: "Public — visible in Discover and search" },
      { value: "private", label: "Private — only visible to you" },
    ],
    { value: initialPayload.visibility },
  );
  const copyrightInput = h("input", { type: "checkbox" }) as HTMLInputElement;

  const tagChips = h("div", { class: "tag-select" });
  function renderTags() {
    replaceContent(
      tagChips,
      ...availableTags.map((tag) => {
        const active = selectedTags.has(tag);
        return h(
          "button",
          {
            type: "button",
            class: `chip chip--select${active ? " is-selected" : ""}`,
            "aria-pressed": active ? "true" : "false",
            onclick: () => {
              markEdited();
              if (selectedTags.has(tag)) selectedTags.delete(tag);
              else if (selectedTags.size >= 10) {
                setErrors({ tags: "Select 10 tags or fewer" });
                return;
              } else selectedTags.add(tag);
              if (errorEls.tags) errorEls.tags.hidden = true;
              renderTags();
            },
          },
          tag,
        );
      }),
    );
  }
  renderTags();

  const banner = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const draftNote = h("span", { class: "draft-status muted small" }, initialDraftStatus);
  const submitBtn = h(
    "button",
    { type: "submit", class: "btn btn-primary btn-block" },
    isEdit ? "Save changes" : "Publish character",
  ) as HTMLButtonElement;

  function readPayload(): CharacterPayload {
    return {
      name: nameInput.value,
      gender: genderSelect.value,
      age: ageInput.value,
      height: heightInput.value,
      identity: identityInput.value,
      customIdentity: customIdentityInput.value,
      tags: [...selectedTags],
      profile: profileInput.value,
      openingMessage: openingInput.value,
      background: backgroundInput.value,
      visibility: visibilitySelect.value === "private" ? "private" : "public",
      language: "en",
      imageUrl: avatarUrl,
    };
  }

  function markEdited() {
    hasUserEdited = true;
    if (isEdit) return;
    if (draftTimer) window.clearTimeout(draftTimer);
    draftTimer = window.setTimeout(() => void persistDraft(false), 1200);
  }

  async function persistDraft(manual: boolean) {
    if (!hasUserEdited && !manual) return;
    draftNote.textContent = "Saving draft…";
    try {
      await saveDraft(readPayload());
      draftNote.textContent = "Draft saved.";
    } catch {
      draftNote.textContent = "Draft save failed.";
    }
  }

  for (const control of [
    nameInput,
    genderSelect,
    ageInput,
    heightInput,
    identityInput,
    customIdentityInput,
    profileInput,
    openingInput,
    backgroundInput,
    visibilitySelect,
  ]) {
    control.addEventListener("input", markEdited);
    control.addEventListener("change", markEdited);
  }

  avatarInput.addEventListener("change", async () => {
    const file = avatarInput.files?.[0];
    if (!file) return;
    banner.hidden = true;
    avatarPreview.classList.add("is-busy");
    try {
      const result = await uploadCharacterImage(file);
      avatarUrl = result.imageUrl;
      renderPreview();
      if (errorEls.imageUrl) errorEls.imageUrl.hidden = true;
      markEdited();
      toast("Image uploaded.", "success");
    } catch (error) {
      setErrors(fieldErrors(error), fullErrorText(error));
    } finally {
      avatarPreview.classList.remove("is-busy");
      avatarInput.value = "";
    }
  });

  const form = h(
    "form",
    {
      class: "stack character-form",
      novalidate: true,
      onsubmit: async (event: Event) => {
        event.preventDefault();
        banner.hidden = true;
        const current = readPayload();
        const errors = validateCharacterForm(current, {
          allowedTags: configTags,
          requireImage: true,
        });
        if (!isEdit && !copyrightInput.checked) {
          errors.copyright = "Confirm copyright ownership";
        }
        if (Object.keys(errors).length > 0) {
          setErrors(errors, "Please fix the highlighted fields.");
          return;
        }
        setErrors({});
        const idleLabel = isEdit ? "Save changes" : "Publish character";
        setButtonBusy(submitBtn, true, "Saving…", idleLabel);
        try {
          if (isEdit && options.mode === "edit") {
            await updateCharacter(options.characterId, current);
            toast("Changes saved.", "success");
            router.navigate(`/home/characters/${options.characterId}`, { replace: true });
          } else {
            const result = await createCharacter(current);
            toast("Character published!", "success");
            router.navigate(`/home/characters/${result.characterId}`, { replace: true });
          }
        } catch (error) {
          const fields = fieldErrors(error);
          const message =
            error instanceof ApiError && error.code === "text_rejected"
              ? error.message
              : fields && Object.keys(fields).length
                ? errorMessage(error)
                : fullErrorText(error);
          setErrors(fields, message);
          setButtonBusy(submitBtn, false, "Saving…", idleLabel);
        }
      },
    },
    h(
      "div",
      { class: "card stack" },
      h(
        "div",
        { class: "avatar-upload" },
        avatarPreview,
        h(
          "div",
          { class: "avatar-upload-side" },
          h("label", { class: "btn btn-ghost btn-small upload-trigger" }, avatarUrl ? "Change image" : "Upload image", avatarInput),
          makeError("imageUrl"),
        ),
      ),
      fieldBlock("Name", nameInput, "name", "Up to 20 characters. No @ # $ % & < > / ; : quotes.", true),
      h(
        "div",
        { class: "form-row" },
        fieldBlock("Gender", genderSelect, "gender", undefined, true),
        fieldBlock("Age", ageInput, "age", undefined, true),
      ),
      h(
        "div",
        { class: "form-row" },
        fieldBlock("Occupation", identityInput, "identity", undefined, true),
        fieldBlock("Height (cm)", heightInput, "height"),
      ),
      fieldBlock("Custom occupation", customIdentityInput, "customIdentity"),
      h(
        "div",
        { class: "field" },
        h("span", { class: "field-label" }, "Tags", h("span", { class: "required-star" }, " *")),
        tagChips,
        h("span", { class: "field-hint" }, "Choose 1 to 10 tags."),
        makeError("tags"),
      ),
      fieldBlock("Profile", profileInput, "profile", "Up to 2000 characters.", true),
      fieldBlock("Opening message", openingInput, "openingMessage", "Up to 500 characters. This is the first message you'll see in chat.", true),
      fieldBlock("Background", backgroundInput, "background", "Optional backstory, up to 3000 characters."),
      fieldBlock("Visibility", visibilitySelect, "visibility"),
      !isEdit
        ? h(
            "label",
            { class: "checkbox-row" },
            copyrightInput,
            h("span", null, "I confirm I own the rights to this character and its content."),
          )
        : null,
      !isEdit ? makeError("copyright") : null,
      banner,
      submitBtn,
      !isEdit
        ? h(
            "div",
            { class: "draft-actions" },
            h(
              "button",
              {
                type: "button",
                class: "btn btn-ghost btn-small",
                onclick: async () => {
                  hasUserEdited = true;
                  await persistDraft(true);
                  toast("Draft saved.", "success");
                },
              },
              "Save draft",
            ),
            h(
              "button",
              {
                type: "button",
                class: "btn btn-ghost btn-small",
                onclick: async () => {
                  const ok = await confirmDialog({
                    title: "Clear draft?",
                    message: "This removes your saved draft and resets the form.",
                    confirmText: "Clear draft",
                    danger: true,
                  });
                  if (!ok) return;
                  try {
                    await clearDraft();
                    if (draftTimer) window.clearTimeout(draftTimer);
                    hasUserEdited = false;
                    selectedTags.clear();
                    avatarUrl = "";
                    renderPreview();
                    nameInput.value = "";
                    genderSelect.value = "";
                    ageInput.value = "";
                    heightInput.value = "";
                    identityInput.value = "";
                    customIdentityInput.value = "";
                    profileInput.value = "";
                    openingInput.value = "";
                    backgroundInput.value = "";
                    visibilitySelect.value = "public";
                    copyrightInput.checked = false;
                    renderTags();
                    setErrors({});
                    draftNote.textContent = "Draft cleared.";
                    toast("Draft cleared.", "info");
                  } catch (error) {
                    toast(fullErrorText(error), "error");
                  }
                },
              },
              "Clear draft",
            ),
            draftNote,
          )
        : null,
    ),
  );

  replaceContent(
    view,
    h(
      "section",
      { class: "page character-form-page" },
      h(
        "div",
        { class: "page-top" },
        h("a", { class: "back-link", href: backHref, "data-link": "" }, "‹ Back"),
      ),
      h("h1", { class: "page-title" }, isEdit ? "Edit character" : "Create character"),
      h(
        "p",
        { class: "muted" },
        isEdit
          ? "Update the details of your character."
          : "Bring a character to life. Your progress is saved as a draft.",
      ),
      form,
    ),
  );

  nameInput.focus();
}
