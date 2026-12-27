import { getJson, setJson } from "../../core/storage";

const KEY = "recentSearches";
const MAX_RECENT = 8;

export function readRecentSearches(): string[] {
  const value = getJson<unknown>(KEY, []);
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string").slice(0, MAX_RECENT);
}

export function addRecentSearch(query: string): string[] {
  const clean = query.trim();
  if (!clean) return readRecentSearches();
  const next = [clean, ...readRecentSearches().filter((q) => q.toLowerCase() !== clean.toLowerCase())].slice(
    0,
    MAX_RECENT,
  );
  setJson(KEY, next);
  return next;
}

export function clearRecentSearches(): void {
  setJson(KEY, []);
}
