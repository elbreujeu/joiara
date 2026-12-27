import type { CharacterPayload } from "./characters-api";

const BANNED_NAME_CHARS = new Set("@#￥%&<>/';:~。\"\\".split(""));
const ALLOWED_GENDERS = new Set(["male", "female", "non_binary"]);

export interface ValidateOptions {
  allowedTags?: string[];
  requireImage?: boolean;
}

export function validateCharacterForm(
  payload: CharacterPayload,
  options: ValidateOptions = {},
): Record<string, string> {
  const errors: Record<string, string> = {};

  const name = payload.name.trim();
  if (!name) errors.name = "Name is required";
  else if (name.length > 20) errors.name = "Name must be 20 characters or fewer";
  else if ([...name].some((ch) => BANNED_NAME_CHARS.has(ch))) {
    errors.name = "Name contains disallowed characters";
  }

  if (!ALLOWED_GENDERS.has(payload.gender)) errors.gender = "Choose a valid gender";

  const age = payload.age.trim();
  if (!/^\d+$/.test(age) || age.length > 5 || Number(age) < 18 || Number(age) > 120) {
    errors.age = "Age must be a number between 18 and 120";
  }

  const height = payload.height.trim();
  if (
    height &&
    (!/^\d+$/.test(height) || height.length > 5 || Number(height) < 50 || Number(height) > 260)
  ) {
    errors.height = "Height must be a number between 50 and 260 cm";
  }

  const identity = payload.identity.trim();
  if (!identity) errors.identity = "Enter an occupation";
  else if (identity.length < 2) errors.identity = "Identity must be at least 2 characters";
  else if (identity.length > 50) errors.identity = "Identity must be 50 characters or fewer";

  if (payload.customIdentity.trim().length > 50) {
    errors.customIdentity = "Custom identity must be 50 characters or fewer";
  }

  const tags = payload.tags.map((t) => t.trim()).filter(Boolean);
  if (tags.length < 1) errors.tags = "Select at least 1 tag";
  else if (tags.length > 10) errors.tags = "Select 10 tags or fewer";
  else if (new Set(tags).size !== tags.length) errors.tags = "Tags must not contain duplicates";
  else if (tags.some((t) => t.length > 30)) errors.tags = "Each tag must be 30 characters or fewer";
  else if (options.allowedTags?.length && tags.some((t) => !options.allowedTags!.includes(t))) {
    errors.tags = "One or more tags are not available";
  }

  const profile = payload.profile.trim();
  if (!profile) errors.profile = "Profile is required";
  else if (profile.length > 2000) errors.profile = "Profile must be 2000 characters or fewer";

  const opening = payload.openingMessage.trim();
  if (!opening) errors.openingMessage = "Opening message is required";
  else if (opening.length > 500) {
    errors.openingMessage = "Opening message must be 500 characters or fewer";
  }

  if (payload.background.trim().length > 3000) {
    errors.background = "Background must be 3000 characters or fewer";
  }

  if (options.requireImage !== false && !payload.imageUrl.trim()) {
    errors.imageUrl = "Upload an image before publishing";
  }

  return errors;
}
