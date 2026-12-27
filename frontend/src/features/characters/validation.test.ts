import { describe, expect, it } from "vitest";
import { emptyCharacterPayload } from "./characters-api";
import { validateCharacterForm } from "./validation";
import { addRecentSearch, clearRecentSearches, readRecentSearches } from "../search/recent";

function validPayload() {
  return {
    ...emptyCharacterPayload(),
    name: "Nova",
    gender: "female",
    age: "27",
    identity: "Pilot",
    tags: ["Sci-Fi"],
    profile: "A pilot.",
    openingMessage: "Ready?",
    imageUrl: "/uploads/x.webp",
  };
}

describe("validateCharacterForm", () => {
  it("accepts a valid payload", () => {
    expect(validateCharacterForm(validPayload(), { allowedTags: ["Sci-Fi"] })).toEqual({});
  });

  it("reports all required fields for an empty payload", () => {
    const errors = validateCharacterForm(emptyCharacterPayload());
    expect(Object.keys(errors).sort()).toEqual(
      ["age", "gender", "identity", "imageUrl", "name", "openingMessage", "profile", "tags"].sort(),
    );
  });

  it("validates name characters and length", () => {
    expect(validateCharacterForm({ ...validPayload(), name: "Bad@Name" }).name).toBeTruthy();
    expect(validateCharacterForm({ ...validPayload(), name: "x".repeat(21) }).name).toBeTruthy();
  });

  it("validates age, height, identity and tags", () => {
    const errors = validateCharacterForm(
      {
        ...validPayload(),
        age: "17",
        height: "999",
        identity: "A",
        tags: ["Nope"],
      },
      { allowedTags: ["Sci-Fi"] },
    );
    expect(errors.age).toBeTruthy();
    expect(errors.height).toBeTruthy();
    expect(errors.identity).toBeTruthy();
    expect(errors.tags).toBeTruthy();
  });

  it("requires image only when requested", () => {
    const payload = { ...validPayload(), imageUrl: "" };
    expect(validateCharacterForm(payload, { requireImage: false })).toEqual({});
    expect(validateCharacterForm(payload, { requireImage: true }).imageUrl).toBeTruthy();
  });
});

describe("recent searches", () => {
  it("deduplicates, orders newest first and caps history", () => {
    clearRecentSearches();
    expect(readRecentSearches()).toEqual([]);
    for (let i = 0; i < 10; i += 1) addRecentSearch(`query ${i}`);
    addRecentSearch("QUERY 5");
    const list = readRecentSearches();
    expect(list[0]).toBe("QUERY 5");
    expect(list).toHaveLength(8);
    clearRecentSearches();
    expect(readRecentSearches()).toEqual([]);
  });
});
