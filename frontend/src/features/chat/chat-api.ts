import { api } from "../../api/client";
import { postSse } from "../../api/sse";

export interface MessageCandidate {
  candidateIndex: number;
  content: string;
  createTime: string;
  selected: boolean;
}

export interface ChatMessage {
  messageId: number;
  role: "user" | "assistant" | "system";
  talkerType: string;
  content: string;
  status: string;
  msgType: string;
  payload: Record<string, unknown>;
  createTime: string;
  updatedAt: string;
  cursor: string;
  isOpening: boolean;
  clientRequestId: string | null;
  candidateCount: number;
  nextCandidateIndex: number;
  candidates: MessageCandidate[];
  canRetry: boolean;
  canEdit: boolean;
  canDelete: boolean;
  canReport: boolean;
  canRegenerate: boolean;
  canContinue: boolean;
  innerThought: { content: string; unlocked: boolean } | null;
  hasInnerThought: boolean;
  innerThoughtUnlocked: boolean;
}

export interface ChatCharacter {
  characterId: number;
  name: string;
  avatar: string;
  cover: string;
  originalImage: string;
  image: string;
  profile: string;
  identity: string;
}

export interface ChatStats {
  intimacy: number;
  intimacyLevel: number;
  intimacyStage: string;
  intimacyProgress: number;
  roundCount: number;
  firstUserMessageTime: string | null;
  nextLevelIntimacyDelta: number;
}

export interface SelectedPersona {
  personaId: number;
  name: string;
  avatarUrl: string;
  gender?: string;
  age?: string;
  about?: string;
}

export interface WalletSnapshot {
  gems: number;
  redGems: number;
  blueGems: number;
}

export interface ChatDetail {
  chatId: number;
  characterId: number;
  title: string;
  mode: string;
  pinned: boolean;
  createdAt: string;
  updatedAt: string;
  character: ChatCharacter;
  messages: ChatMessage[];
  nextCursor: string;
  hasMore: boolean;
  stats: ChatStats;
  canSend: boolean;
  unavailableReason: string;
  selectedPersona: SelectedPersona | null;
  memory: { visible: boolean; enabled: boolean };
}

export interface ChatListItem {
  chatId: number;
  characterId: number;
  title: string;
  mode: string;
  pinned: boolean;
  createdAt: string;
  updatedAt: string;
  character: ChatCharacter;
  lastMessage: {
    messageId: number;
    role: string;
    talkerType: string;
    content: string;
    createTime: string;
  } | null;
  intimacyLevel: number;
  roundCount: number;
  canSend: boolean;
  unavailableReason: string;
}

export interface ChatListPage {
  items: ChatListItem[];
  total: number;
  nextCursor: string;
  hasMore: boolean;
}

export interface StreamDoneMessage {
  type: "done";
  duplicate: boolean;
  clientRequestId: string | null;
  sendMessageId: number;
  message: ChatMessage;
  stats: ChatStats;
  wallet?: WalletSnapshot;
  gems?: number;
  candidate?: { candidateIndex: number; content: string; createTime: string; selected: boolean };
  actions?: unknown[];
  clientTrackActions?: unknown[];
  intimacyLevelUpActions?: unknown[];
  appendedMessages?: unknown[];
}

export interface StreamErrorEvent {
  type: "error";
  duplicate?: boolean;
  clientRequestId?: string | null;
  sendMessageId?: number;
  messageId?: number;
  code: string;
  message: string;
  canRetry?: boolean;
  messageInfo?: { messageId: number; canRetry: boolean };
}

export interface StreamStartEvent {
  type: "start";
  duplicate?: boolean;
  clientRequestId?: string | null;
  sendMessageId?: number;
  message?: ChatMessage | null;
}

export interface StreamDeltaEvent {
  type: "delta";
  index: number;
  content: string;
}

export interface InnerThoughtDone {
  type: "done";
  duplicate: boolean;
  messageId: number;
  message: ChatMessage;
  innerThought: { content: string; unlocked: boolean };
  stats: ChatStats;
  innerThoughtFreeRemaining: number;
  innerThoughtFreeTotal: number;
}

export interface InspirationResult {
  items: Array<{ inspirationId: string; content: string }>;
  batchId: string;
  inspirationFreeRemaining: number;
  inspirationFreeTotal: number;
  billingMode?: string;
  duplicate?: boolean;
}

export interface MemoryDetail {
  enabled: boolean;
  maxTokens: number;
  usageTokens: number;
  chatMode: { key: string; title: string; price: { gems: number; unit: string; display: string } };
  globalPolicy: { applyAll: boolean };
  limits: { min: number; max: number; step: number };
  price: { base: number; memory: number; total: number };
}

export interface CustomMemoryDetail {
  content: string;
  effectiveLimit: number;
}

export interface Persona {
  personaId: number;
  name: string;
  age: string;
  gender: string;
  about: string;
  avatarUrl: string;
  isDefault: boolean;
  createdAt?: string;
  updatedAt?: string;
}

export interface PersonaList {
  personas: Persona[];
  createLimit: number;
}

export interface IntimacyLevel {
  level: number;
  stage: string;
  completed: boolean;
  completeIntimacy: number;
  basicRewardGems: number;
  hasGift: boolean;
  giftOpened: boolean;
  giftType: string;
  gemsAmount: number;
  whisper: string;
}

export interface IntimacyDetail {
  chatId: number;
  intimacy: number;
  currentLevel: number;
  currentStage: string;
  intimacyProgress: number;
  nextLevelIntimacyDelta: number;
  roundCount: number;
  firstUserMessageTime: string | null;
  stages: Array<{
    stage: string;
    startLevel: number;
    endLevel: number;
    current: boolean;
    completed: boolean;
  }>;
  levels: IntimacyLevel[];
}

export function startChat(characterId: number, createNew = false) {
  return api.post<ChatDetail>("/chats", { characterId, createNew });
}

export function getChats(cursor = "", limit = 20) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  return api.get<ChatListPage>(`/chats?${params.toString()}`);
}

export function getChat(chatId: number) {
  return api.get<ChatDetail>(`/chats/${chatId}`);
}

export function patchChat(chatId: number, patch: { pinned?: boolean; mode?: string; title?: string }) {
  return api.patch<{ chatId: number; pinned: boolean; mode: string; title: string }>(
    `/chats/${chatId}`,
    patch,
  );
}

export function deleteChat(chatId: number) {
  return api.delete<{ deleted: boolean }>(`/chats/${chatId}`);
}

export function resetChat(chatId: number) {
  return api.post<ChatDetail>(`/chats/${chatId}/reset`);
}

export function getChatMessages(
  chatId: number,
  options: { cursor?: string; limit?: number; direction?: string; anchorMessageId?: number } = {},
) {
  const params = new URLSearchParams();
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.direction) params.set("direction", options.direction);
  if (options.anchorMessageId) params.set("anchorMessageId", String(options.anchorMessageId));
  return api.get<{ messages: ChatMessage[]; nextCursor: string; hasMore: boolean }>(
    `/chats/${chatId}/messages?${params.toString()}`,
  );
}

export function searchChatMessages(chatId: number, q: string, cursor = "", limit = 20) {
  const params = new URLSearchParams({ q, limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  return api.get<{
    messages: Array<{ messageId: number; createTime: string; talkerType: string; content: string }>;
    nextCursor: string;
    hasMore: boolean;
  }>(`/chats/${chatId}/messages/search?${params.toString()}`);
}

export function editMessage(messageId: number, content: string) {
  return api.patch<ChatMessage>(`/messages/${messageId}`, { content });
}

export function deleteMessage(messageId: number) {
  return api.delete<{ deleted: boolean }>(`/messages/${messageId}`);
}

export function getInspiration(chatId: number, clientRequestId: string) {
  return api.post<InspirationResult>(`/chats/${chatId}/inspiration`, { clientRequestId });
}

export function getMemory(chatId: number) {
  return api.get<MemoryDetail>(`/chats/${chatId}/memory`);
}

export function previewMemory(chatId: number, maxTokens: number) {
  return api.post<{ maxTokens: number; price: { base: number; memory: number; total: number } }>(
    `/chats/${chatId}/memory/preview`,
    { maxTokens },
  );
}

export function saveMemory(
  chatId: number,
  body: { enabled: boolean; maxTokens: number; applyAll: boolean; globalPolicy?: Record<string, unknown> },
) {
  return api.put<MemoryDetail>(`/chats/${chatId}/memory`, body);
}

export function getCustomMemory(chatId: number) {
  return api.get<CustomMemoryDetail>(`/chats/${chatId}/custom-memory`);
}

export function saveCustomMemory(chatId: number, content: string) {
  return api.put<CustomMemoryDetail>(`/chats/${chatId}/custom-memory`, { content });
}

export function getIntimacy(chatId: number) {
  return api.get<IntimacyDetail>(`/chats/${chatId}/intimacy`);
}

export function openIntimacyGift(chatId: number, completedLevel: number) {
  return api.post<{
    chatId: number;
    completedLevel: number;
    giftType: string;
    gemsAmount: number;
    whisper: string;
  }>(`/chats/${chatId}/intimacy/gifts/${completedLevel}/open`);
}

export function listPersonas() {
  return api.get<PersonaList>("/personas");
}

export interface PersonaPayload {
  name: string;
  age: string;
  gender: string;
  about: string;
  avatarUrl: string;
  isDefault: boolean;
}

export function createPersona(payload: PersonaPayload) {
  return api.post<Persona>("/personas", payload);
}

export function updatePersona(personaId: number, payload: PersonaPayload) {
  return api.put<Persona>(`/personas/${personaId}`, payload);
}

export function deletePersona(personaId: number) {
  return api.delete<{ deleted: boolean }>(`/personas/${personaId}`);
}

export function uploadPersonaImage(file: File) {
  const form = new FormData();
  form.append("file", file, file.name || "persona.jpg");
  return api.post<{ imageUrl: string; as: string }>("/personas/upload-image", undefined, {
    body: form,
  });
}

export function selectPersona(chatId: number, personaId: number | null) {
  return api.post<{ chatId: number; selectedPersonaId: number | null }>(
    `/chats/${chatId}/persona`,
    { personaId },
  );
}

export function newClientRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export interface StreamOptions {
  signal?: AbortSignal;
  onEvent: (data: Record<string, unknown>) => void;
}

async function consumeSse(path: string, payload: Record<string, unknown>, options: StreamOptions) {
  for await (const event of postSse(path, { json: payload, signal: options.signal })) {
    let data: Record<string, unknown>;
    try {
      data = JSON.parse(event.data) as Record<string, unknown>;
    } catch {
      continue;
    }
    if (!data.type && event.event) data.type = event.event;
    options.onEvent(data);
  }
}

export function streamSendMessage(
  chatId: number,
  body: { content: string; clientRequestId: string; inspirationId?: string },
  options: StreamOptions,
) {
  return consumeSse(`/chats/${chatId}/messages/stream`, body, options);
}

export function streamContinue(
  messageId: number,
  clientRequestId: string,
  options: StreamOptions,
) {
  return consumeSse(`/messages/${messageId}/continue/stream`, { clientRequestId }, options);
}

export function streamRetry(chatId: number, clientRequestId: string, options: StreamOptions) {
  return consumeSse(`/chats/${chatId}/retry/stream`, { clientRequestId }, options);
}

export function streamRegenerate(
  messageId: number,
  candidateIndex: number,
  options: StreamOptions,
) {
  return consumeSse(`/messages/${messageId}/regenerate/stream`, { candidateIndex }, options);
}

export function streamInnerThought(messageId: number, options: StreamOptions) {
  return consumeSse(`/messages/${messageId}/inner-thought/stream`, {}, options);
}
