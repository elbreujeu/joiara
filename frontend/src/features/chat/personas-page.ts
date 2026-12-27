import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import {
  field,
  fullErrorText,
  selectInput,
  setButtonBusy,
  textArea,
  textInput,
} from "../../ui/forms";
import { confirmDialog } from "../../ui/modal";
import { toast } from "../../ui/toast";
import {
  createPersona,
  deletePersona,
  listPersonas,
  updatePersona,
  uploadPersonaImage,
  type Persona,
  type PersonaPayload,
} from "./chat-api";

const GENDERS = [
  { value: "", label: "Select gender" },
  { value: "female", label: "Female" },
  { value: "male", label: "Male" },
  { value: "non_binary", label: "Non-binary" },
];

export function renderPersonasPage(view: HTMLElement, _router: Router): void {
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, "Personas"),
      h("div", { class: "card" }, h("div", { class: "skeleton skeleton-line" })),
    ),
  );
  void load();

  async function load() {
    try {
      const data = await listPersonas();
      render(data.personas, data.createLimit);
    } catch (error) {
      replaceContent(
        view,
        h(
          "section",
          { class: "page" },
          h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/my", "data-link": "" }, "‹ Me")),
          h("div", { class: "form-message form-message--error" }, fullErrorText(error)),
        ),
      );
    }
  }

  function render(personas: Persona[], createLimit: number) {
    const list = h("div", { class: "stack" });
    if (!personas.length) {
      list.appendChild(
        h(
          "div",
          { class: "empty-state card" },
          h("div", { class: "empty-orb" }, "✦"),
          h("h2", null, "No personas yet"),
          h("p", { class: "muted" }, "Create a persona to tell characters who you are in the story."),
        ),
      );
    } else {
      for (const persona of personas) {
        const deleteBtn = h(
          "button",
          {
            type: "button",
            class: "link-btn link-btn--danger",
            onclick: async () => {
              const ok = await confirmDialog({
                title: `Delete ${persona.name}?`,
                message: "This persona will be removed from your chats.",
                confirmText: "Delete",
                danger: true,
              });
              if (!ok) return;
              try {
                await deletePersona(persona.personaId);
                toast("Persona deleted.", "info");
                await load();
              } catch (error) {
                toast(fullErrorText(error), "error");
              }
            },
          },
          "Delete",
        );
        list.appendChild(
          h(
            "div",
            { class: "card persona-card" },
            h(
              "div",
              { class: "persona-head" },
              h(
                "div",
                { class: "persona-avatar" },
                persona.avatarUrl
                  ? h("img", { src: persona.avatarUrl, alt: "", class: "avatar-image" })
                  : h("span", { class: "avatar-initial" }, persona.name[0]?.toUpperCase() ?? "P"),
              ),
              h(
                "div",
                { class: "persona-info" },
                h(
                  "div",
                  { class: "card-row" },
                  h("strong", null, persona.name),
                  persona.isDefault ? h("span", { class: "badge badge--ok" }, "Default") : null,
                ),
                h(
                  "span",
                  { class: "muted small" },
                  [persona.gender.replace("_", " "), persona.age].filter(Boolean).join(" · "),
                ),
              ),
            ),
            persona.about ? h("p", { class: "persona-about" }, persona.about) : null,
            h(
              "div",
              { class: "owned-card-actions" },
              h(
                "a",
                {
                  class: "link-btn",
                  href: `/my/personas/${persona.personaId}/edit`,
                  "data-link": "",
                },
                "Edit",
              ),
              deleteBtn,
            ),
          ),
        );
      }
    }

    replaceContent(
      view,
      h(
        "section",
        { class: "page" },
        h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/my", "data-link": "" }, "‹ Me")),
        h(
          "div",
          { class: "home-toolbar" },
          h("h1", { class: "page-title" }, "Personas"),
          h(
            "a",
            { class: "btn btn-primary btn-small", href: "/my/personas/new", "data-link": "" },
            "+ New",
          ),
        ),
        h(
          "p",
          { class: "muted" },
          `${personas.length} of ${createLimit} personas used on your plan.`,
        ),
        list,
      ),
    );
  }
}

export function renderPersonaEditPage(
  view: HTMLElement,
  router: Router,
  personaIdRaw: string | null,
): void {
  const personaId = personaIdRaw ? Number(personaIdRaw) : null;
  if (personaIdRaw && (!Number.isInteger(personaId) || Number(personaId) <= 0)) {
    router.navigate("/my/personas", { replace: true });
    return;
  }
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, personaId ? "Edit persona" : "New persona"),
      h("div", { class: "card" }, h("div", { class: "skeleton skeleton-line" })),
    ),
  );

  if (personaId) {
    void listPersonas()
      .then((data) => {
        const persona = data.personas.find((p) => p.personaId === personaId);
        if (!persona) {
          toast("Persona not found.", "error");
          router.navigate("/my/personas", { replace: true });
          return;
        }
        renderForm(persona);
      })
      .catch((error) => {
        replaceContent(
          view,
          h(
            "section",
            { class: "page" },
            h("div", { class: "form-message form-message--error" }, fullErrorText(error)),
          ),
        );
      });
  } else {
    renderForm(null);
  }

  function renderForm(existing: Persona | null) {
    let avatarUrl = existing?.avatarUrl ?? "";
    const preview = h("div", { class: "avatar-upload-preview persona-avatar-preview" });
    const paintPreview = () => {
      preview.replaceChildren(
        avatarUrl
          ? h("img", { src: avatarUrl, alt: "", class: "avatar-image" })
          : h("span", { class: "avatar-initial" }, (existing?.name || "P")[0]!.toUpperCase()),
      );
    };
    paintPreview();

    const avatarInput = h("input", {
      type: "file",
      accept: "image/jpeg,image/png,image/webp",
      class: "file-input",
    }) as HTMLInputElement;

    const nameInput = textInput({ value: existing?.name ?? "", maxlength: "30", placeholder: "Persona name" });
    const ageInput = textInput({
      value: existing?.age ?? "",
      type: "number",
      min: "1",
      max: "120",
      placeholder: "Age (optional)",
    });
    const genderSelect = selectInput(GENDERS, { value: existing?.gender ?? "" });
    const aboutInput = textArea({
      value: existing?.about ?? "",
      rows: "4",
      maxlength: "500",
      placeholder: "A little about this persona",
    });
    const defaultInput = h("input", { type: "checkbox", checked: existing?.isDefault ?? false }) as HTMLInputElement;
    const errorEl = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
    const saveBtn = h(
      "button",
      { type: "submit", class: "btn btn-primary btn-block" },
      existing ? "Save changes" : "Create persona",
    ) as HTMLButtonElement;

    avatarInput.addEventListener("change", async () => {
      const file = avatarInput.files?.[0];
      if (!file) return;
      errorEl.hidden = true;
      preview.classList.add("is-busy");
      try {
        const result = await uploadPersonaImage(file);
        avatarUrl = result.imageUrl;
        paintPreview();
        toast("Avatar uploaded.", "success");
      } catch (error) {
        errorEl.hidden = false;
        errorEl.textContent = fullErrorText(error);
      } finally {
        preview.classList.remove("is-busy");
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
          errorEl.hidden = true;
          const payload: PersonaPayload = {
            name: nameInput.value.trim(),
            age: ageInput.value.trim(),
            gender: genderSelect.value,
            about: aboutInput.value.trim(),
            avatarUrl,
            isDefault: defaultInput.checked,
          };
          if (!payload.name) {
            errorEl.hidden = false;
            errorEl.textContent = "Please enter a name.";
            return;
          }
          if (!payload.gender) {
            errorEl.hidden = false;
            errorEl.textContent = "Please choose a gender.";
            return;
          }
          setButtonBusy(saveBtn, true, "Saving…", existing ? "Save changes" : "Create persona");
          try {
            if (existing) await updatePersona(existing.personaId, payload);
            else await createPersona(payload);
            toast(existing ? "Persona updated." : "Persona created.", "success");
            router.navigate("/my/personas", { replace: true });
          } catch (error) {
            errorEl.hidden = false;
            errorEl.textContent = fullErrorText(error);
            setButtonBusy(saveBtn, false, "Saving…", existing ? "Save changes" : "Create persona");
          }
        },
      },
      h(
        "div",
        { class: "avatar-upload" },
        preview,
        h("label", { class: "btn btn-ghost btn-small upload-trigger" }, "Upload avatar", avatarInput),
      ),
      field("Name", nameInput),
      h("div", { class: "form-row" }, field("Age", ageInput), field("Gender", genderSelect)),
      field("About", aboutInput),
      h("label", { class: "checkbox-row" }, defaultInput, h("span", null, "Use as my default persona")),
      errorEl,
      saveBtn,
    );

    replaceContent(
      view,
      h(
        "section",
        { class: "page" },
        h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/my/personas", "data-link": "" }, "‹ Personas")),
        h("h1", { class: "page-title" }, existing ? "Edit persona" : "New persona"),
        h("div", { class: "card" }, form),
      ),
    );
    nameInput.focus();
  }
}
