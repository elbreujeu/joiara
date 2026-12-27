import { api } from "../../api/client";

export interface CharacterItem {
  characterId: number;
  name: string;
  profile: string;
  identity: string;
  image: string;
  avatar: string;
  cover: string;
  originalImage: string;
  tags: string[];
  heat: number;
  favorited: boolean;
  age: string;
  gender: string;
  customIdentity?: string;
}

export interface ActivityCard {
  position: number;
  title: string;
  imageUrl: string;
  target: string;
  type: string;
  value: string;
  params?: Record<string, unknown>;
  enabled?: boolean;
  endAt?: string;
}

export interface FeedPage {
  items: CharacterItem[];
  nextCursor: string;
  hasMore: boolean;
  empty: boolean;
  total: number;
  activityCards: ActivityCard[];
}

export interface SearchPage {
  items: CharacterItem[];
  sid: string;
  nextCursor: string;
  hasMore: boolean;
  empty: boolean;
  total: number;
}

export interface CharacterDetail {
  characterId: number;
  name: string;
  avatar: string;
  cover: string;
  originalImage: string;
  image: string;
  tags: string[];
  profile: string;
  gender: string;
  age: string;
  height: string;
  identity: string;
  customIdentity: string;
  heat: number;
  favorited: boolean;
  favoritedCount: number;
  owner: boolean;
  status: string;
  deleteTime: number | null;
  canStartConversation: boolean;
  unavailableReason: string;
  visibility: "public" | "private";
  language: string;
  openingMessage: string;
  background: string;
  createdAt: string;
  updatedAt: string;
}

export interface CharacterListItem {
  characterId: number;
  originalImage: string;
  image: string;
  name: string;
  actions: string[];
  moreActions: string[];
  tags: string[];
  profile: string;
  heat: number;
  status: string;
  visibility: string;
  updatedAt: string;
}

export interface CharacterListPage {
  items: CharacterListItem[];
  total: number;
  nextCursor: string;
  hasMore: boolean;
}

export interface CharacterPayload {
  name: string;
  gender: string;
  age: string;
  height: string;
  identity: string;
  customIdentity: string;
  tags: string[];
  profile: string;
  openingMessage: string;
  background: string;
  visibility: "public" | "private";
  language: string;
  imageUrl: string;
}

export interface DraftResponse {
  hasDraft: boolean;
  draft: (Partial<CharacterPayload> & { draftId?: string; updateTime?: string }) | null;
}

export interface DraftPayload extends Partial<CharacterPayload> {
  characterId?: string | number | null;
}

export function emptyCharacterPayload(): CharacterPayload {
  return {
    name: "",
    gender: "",
    age: "",
    height: "",
    identity: "",
    customIdentity: "",
    tags: [],
    profile: "",
    openingMessage: "",
    background: "",
    visibility: "public",
    language: "en",
    imageUrl: "",
  };
}

export function getFeed(cursor = "", limit = 12) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  return api.get<FeedPage>(`/feed?${params.toString()}`);
}

export function searchCharacters(options: {
  q?: string;
  sid?: string;
  cursor?: string;
  limit?: number;
}) {
  const params = new URLSearchParams();
  if (options.q) params.set("q", options.q);
  if (options.sid) params.set("sid", options.sid);
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.limit) params.set("limit", String(options.limit));
  return api.get<SearchPage>(`/search?${params.toString()}`);
}

export function getCharacter(characterId: number) {
  return api.get<CharacterDetail>(`/characters/${characterId}`);
}

export function createCharacter(payload: CharacterPayload) {
  return api.post<{ characterId: number; status: string; visibility: string }>(
    "/characters",
    payload,
  );
}

export function updateCharacter(characterId: number, payload: Partial<CharacterPayload>) {
  return api.patch<{
    characterId: number;
    status: string;
    visibility: string;
    updateTime: string;
  }>(`/characters/${characterId}`, payload);
}

export function deleteCharacter(characterId: number) {
  return api.delete<{ deleted: boolean }>(`/characters/${characterId}`);
}

export function favoriteCharacter(characterId: number) {
  return api.post<{ favorited: boolean; favoritedCount: number }>(
    `/characters/${characterId}/favorite`,
  );
}

export function unfavoriteCharacter(characterId: number) {
  return api.delete<{ favorited: boolean; favoritedCount: number }>(
    `/characters/${characterId}/favorite`,
  );
}

export function uploadCharacterImage(file: File) {
  const form = new FormData();
  form.append("file", file, file.name || "character.jpg");
  return api.post<{ imageUrl: string; as: string }>("/characters/upload-image", undefined, {
    body: form,
  });
}

export function getDraft() {
  return api.get<DraftResponse>("/characters/draft");
}

export function saveDraft(payload: DraftPayload) {
  return api.put<{ draftId: string; updateTime: string }>("/characters/draft", payload);
}

export function clearDraft() {
  return api.delete<{ cleared: boolean }>("/characters/draft");
}

export function getMyCharacters(cursor = "", limit = 20) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  return api.get<CharacterListPage>(`/me/characters?${params.toString()}`);
}

export function getFavorites(cursor = "", limit = 20) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  return api.get<CharacterListPage>(`/me/favorites?${params.toString()}`);
}

export interface ReportPayload {
  targetType: "character" | "message" | "whisper" | "user";
  targetId: string | number;
  reason: string;
  detail?: string;
}

export function reportContent(payload: ReportPayload) {
  return api.post<{ reported: boolean }>("/reports", {
    ...payload,
    detail: payload.detail ?? "",
  });
}
