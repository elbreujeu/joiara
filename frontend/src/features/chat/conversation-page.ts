import type { Router } from "../../core/router";
import { ApiError } from "../../api/client";
import { h, replaceContent } from "../../core/dom";
import { appStore, applyEntitlements, applyWallet } from "../../app/state";
import { fullErrorText, textArea } from "../../ui/forms";
import { confirmDialog, openModal } from "../../ui/modal";
import { toast } from "../../ui/toast";
import { reportContent } from "../characters/characters-api";
import { setMarkdown } from "./markdown";
import {
  deleteChat,
  deleteMessage,
  editMessage,
  getChat,
  getChatMessages,
  getInspiration,
  listPersonas,
  newClientRequestId,
  patchChat,
  resetChat,
  selectPersona,
  streamContinue,
  streamInnerThought,
  streamRegenerate,
  streamRetry,
  streamSendMessage,
  type ChatDetail,
  type ChatMessage,
  type InspirationResult,
  type Persona,
  type StreamErrorEvent,
  type StreamStartEvent,
  type WalletSnapshot,
} from "./chat-api";

const REPORT_REASONS = [
  { value: "sexual", label: "Sexual content" },
  { value: "violence", label: "Violence" },
  { value: "political", label: "Political content" },
  { value: "copyright", label: "Copyright violation" },
  { value: "minor", label: "Involves a minor" },
  { value: "other", label: "Other" },
];

interface StreamState {
  kind: string;
  assistantId: number | null;
  content: string;
  hideMessageId: number | null;
  controller: AbortController;
}

function modeLabel(key: string): string {
  const modes = appStore.getState().config?.chatModes ?? [];
  return modes.find((m) => m.key === key)?.title ?? key;
}

function modePriceDisplay(key: string): string {
  const modes = appStore.getState().config?.chatModes ?? [];
  return modes.find((m) => m.key === key)?.price.display ?? "";
}

function optimisticUserMessage(content: string, clientRequestId: string): ChatMessage {
  const now = new Date().toISOString();
  const tempId = -Date.now();
  return {
    messageId: tempId,
    role: "user",
    talkerType: "user",
    content,
    status: "complete",
    msgType: "text",
    payload: {},
    createTime: now,
    updatedAt: now,
    cursor: String(tempId),
    isOpening: false,
    clientRequestId,
    candidateCount: 0,
    nextCandidateIndex: 0,
    candidates: [],
    canRetry: false,
    canEdit: false,
    canDelete: false,
    canReport: false,
    canRegenerate: false,
    canContinue: false,
    innerThought: null,
    hasInnerThought: false,
    innerThoughtUnlocked: false,
  };
}

export function renderConversationPage(
  view: HTMLElement,
  router: Router,
  chatIdRaw: string,
): void {
  const chatId = Number(chatIdRaw);
  if (!Number.isInteger(chatId) || chatId <= 0) {
    replaceContent(
      view,
      h(
        "section",
        { class: "page gate-page" },
        h("h1", { class: "gate-title" }, "Chat not found"),
        h("a", { class: "btn btn-primary", href: "/chat", "data-link": "" }, "Back to chats"),
      ),
    );
    return;
  }

  let detail: ChatDetail | null = null;
  let messages: ChatMessage[] = [];
  let olderCursor = "";
  let hasMoreOlder = false;
  let streaming: StreamState | null = null;
  let streamErrorText = "";
  let innerDraft: { messageId: number; content: string } | null = null;
  let inspirationItems: InspirationResult["items"] = [];
  let pendingInspirationId: string | null = null;
  let inspirationLoading = false;
  let loadingOlder = false;
  let anchorMessageId: number | null = null;
  const anchorParam = new URLSearchParams(window.location.search).get("anchor");
  if (anchorParam && Number.isInteger(Number(anchorParam))) {
    anchorMessageId = Number(anchorParam);
  }

  const headerEl = h("div", { class: "conv-header" });
  const errorBanner = h("div", { class: "form-message form-message--error", hidden: true, role: "alert" });
  const messagesEl = h("div", { class: "messages" });
  const inspirationPanel = h("div", { class: "inspiration-panel", hidden: true });
  const composerInput = textArea({
    class: "input textarea composer-input",
    rows: "1",
    placeholder: "Write a message…",
    maxlength: "4000",
  }) as HTMLTextAreaElement;
  const inspirationBtn = h(
    "button",
    { type: "button", class: "icon-btn composer-icon", title: "Inspiration", "aria-label": "Generate inspiration" },
    "✦",
  ) as HTMLButtonElement;
  const sendBtn = h(
    "button",
    { type: "button", class: "icon-btn icon-btn--accent composer-send", title: "Send", "aria-label": "Send message" },
    "➤",
  ) as HTMLButtonElement;
  const cancelBtn = h(
    "button",
    { type: "button", class: "btn btn-small btn-ghost composer-cancel", hidden: true },
    "Cancel",
  ) as HTMLButtonElement;
  const composerHint = h("span", { class: "composer-hint muted small" });
  const composerWrap = h(
    "div",
    { class: "composer-wrap" },
    inspirationPanel,
    h(
      "div",
      { class: "composer" },
      h(
        "div",
        { class: "composer-row" },
        inspirationBtn,
        composerInput,
        sendBtn,
        cancelBtn,
      ),
      h(
        "div",
        { class: "composer-meta" },
        composerHint,
        h("span", { class: "composer-wallet muted small" }),
      ),
    ),
  );
  const root = h(
    "section",
    { class: "page conversation-page" },
    headerEl,
    errorBanner,
    messagesEl,
    composerWrap,
  );
  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("div", { class: "card stack" },
        h("div", { class: "skeleton skeleton-line" }),
        h("div", { class: "skeleton skeleton-line" }),
        h("div", { class: "skeleton skeleton-line skeleton-line--medium" }),
      ),
    ),
  );

  void loadInitial();

  async function loadInitial() {
    try {
      detail = await getChat(chatId);
      if (anchorMessageId) {
        try {
          const page = await getChatMessages(chatId, {
            direction: "around",
            anchorMessageId,
            limit: 40,
          });
          messages = page.messages;
          hasMoreOlder = page.hasMore;
          olderCursor = page.nextCursor;
        } catch {
          messages = detail.messages;
          hasMoreOlder = detail.hasMore;
          olderCursor = detail.nextCursor;
        }
      } else {
        messages = detail.messages;
        hasMoreOlder = detail.hasMore;
        olderCursor = detail.nextCursor;
      }
      replaceContent(view, root);
      bindEvents();
      renderAll();
      if (anchorMessageId) {
        window.setTimeout(() => {
          document.getElementById(`msg-${anchorMessageId}`)?.scrollIntoView({ block: "center" });
        }, 40);
      } else {
        scrollToBottom();
      }
    } catch (error) {
      replaceContent(
        view,
        h(
          "section",
          { class: "page" },
          h(
            "div",
            { class: "page-top" },
            h("a", { class: "back-link", href: "/chat", "data-link": "" }, "‹ Chats"),
          ),
          h(
            "div",
            { class: "empty-state card" },
            h("div", { class: "empty-orb" }, "!"),
            h("h2", null, "Could not load chat"),
            h("p", { class: "muted" }, fullErrorText(error)),
            h(
              "a",
              { class: "btn btn-primary", href: "/chat", "data-link": "" },
              "Back to chats",
            ),
          ),
        ),
      );
    }
  }

  async function reloadDetail(keepScroll = false) {
    try {
      const fresh = await getChat(chatId);
      detail = fresh;
      messages = fresh.messages;
      olderCursor = fresh.nextCursor;
      hasMoreOlder = fresh.hasMore;
      if (!keepScroll) {
        renderHeaderAndComposer();
        renderMessages();
        scrollToBottom();
      }
    } catch (error) {
      showBanner(fullErrorText(error));
    }
  }

  function bindEvents() {
    sendBtn.addEventListener("click", () => void handleSend());
    cancelBtn.addEventListener("click", () => {
      streaming?.controller.abort();
    });
    inspirationBtn.addEventListener("click", () => void handleInspiration());
    composerInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        void handleSend();
      }
    });
    composerInput.addEventListener("input", () => {
      composerInput.style.height = "auto";
      composerInput.style.height = `${Math.min(composerInput.scrollHeight, 150)}px`;
    });
    errorBanner.addEventListener("click", () => {
      errorBanner.hidden = true;
      streamErrorText = "";
    });
  }

  function showBanner(message: string) {
    streamErrorText = message;
    errorBanner.hidden = !message;
    errorBanner.textContent = message;
  }

  function scrollToBottom() {
    requestAnimationFrame(() => {
      const anchor = messagesEl.querySelector(".scroll-anchor");
      anchor?.scrollIntoView({ block: "end" });
    });
  }

  function renderHeaderAndComposer() {
    if (!detail) return;
    const user = appStore.getState().user;
    const modeChip = h(
      "button",
      {
        type: "button",
        class: "mini-badge mini-badge--button",
        title: "Change chat mode",
        onclick: () => openModeSheet(),
      },
      modeLabel(detail.mode),
    );
    const menuBtn = h(
      "button",
      {
        type: "button",
        class: "icon-btn icon-btn--small",
        title: "Chat options",
        "aria-label": "Chat options",
        onclick: () => openMenuSheet(),
      },
      "⋯",
    );
    replaceContent(
      headerEl,
      h(
        "a",
        { class: "icon-btn icon-btn--small", href: "/chat", "data-link": "", "aria-label": "Back to chats" },
        "‹",
      ),
      h(
        "a",
        { class: "conv-character", href: `/home/characters/${detail.characterId}`, "data-link": "" },
        h(
          "div",
          { class: "conv-avatar" },
          h("img", { src: detail.character.avatar, alt: "", loading: "lazy" }),
        ),
        h(
          "div",
          { class: "conv-title" },
          h("strong", null, detail.character.name),
          h(
            "span",
            { class: "muted small" },
            [
              detail.selectedPersona ? `as ${detail.selectedPersona.name}` : "",
              `Lv.${detail.stats.intimacyLevel} · ${detail.stats.intimacyStage}`,
            ]
              .filter(Boolean)
              .join(" · "),
          ),
        ),
      ),
      h("div", { class: "conv-actions" }, modeChip, h("span", { class: "conv-gems" }, `◆ ${user?.redGems ?? 0}`), menuBtn),
    );
    composerHint.textContent = detail.canSend
      ? `${modePriceDisplay(detail.mode)}${detail.memory.enabled ? " · memory on" : ""}`
      : detail.unavailableReason || "Character unavailable";
    const walletEl = composerWrap.querySelector(".composer-wallet");
    if (walletEl) walletEl.textContent = `◆ ${user?.redGems ?? 0} gems`;
    composerInput.disabled = !detail.canSend;
    inspirationBtn.disabled = !detail.canSend || inspirationLoading;
    updateComposerState();
  }

  function updateComposerState() {
    const active = streaming !== null;
    sendBtn.hidden = active;
    cancelBtn.hidden = !active;
    inspirationBtn.disabled = active || inspirationLoading || !detail?.canSend;
    sendBtn.disabled = active || !detail?.canSend;
    renderInspirationPanel();
  }

  function updateWalletDisplay() {
    const user = appStore.getState().user;
    const gemsEl = headerEl.querySelector(".conv-gems");
    if (gemsEl) gemsEl.textContent = `◆ ${user?.redGems ?? 0}`;
    const walletEl = composerWrap.querySelector(".composer-wallet");
    if (walletEl) walletEl.textContent = `◆ ${user?.redGems ?? 0} gems`;
  }

  function renderAll() {
    renderHeaderAndComposer();
    renderMessages();
    errorBanner.hidden = !streamErrorText;
    errorBanner.textContent = streamErrorText;
  }

  function renderInspirationPanel() {
    if (!inspirationItems.length) {
      inspirationPanel.hidden = true;
      replaceContent(inspirationPanel);
      return;
    }
    inspirationPanel.hidden = false;
    replaceContent(
      inspirationPanel,
      h(
        "div",
        { class: "inspiration-head" },
        h("span", { class: "eyebrow" }, "Inspiration"),
        h(
          "button",
          {
            type: "button",
            class: "link-btn",
            onclick: () => {
              inspirationItems = [];
              pendingInspirationId = null;
              renderInspirationPanel();
            },
          },
          "Dismiss",
        ),
      ),
      h(
        "div",
        { class: "inspiration-items" },
        ...inspirationItems.map((item) =>
          h(
            "button",
            {
              type: "button",
              class: `inspiration-item${pendingInspirationId === item.inspirationId ? " is-selected" : ""}`,
              onclick: () => {
                composerInput.value = item.content;
                pendingInspirationId = item.inspirationId;
                composerInput.focus();
                renderInspirationPanel();
              },
            },
            item.content,
          ),
        ),
      ),
    );
  }

  function messageActions(msg: ChatMessage): HTMLElement | null {
    if (msg.status === "deleted") return null;
    const buttons: HTMLElement[] = [];
    if (msg.role === "user" && msg.canEdit) {
      buttons.push(
        h(
          "button",
          { type: "button", class: "msg-action", onclick: () => openEditMessageModal(msg) },
          "Edit",
        ),
      );
    }
    if (msg.role === "assistant" && msg.status === "complete") {
      if (msg.canRegenerate) {
        buttons.push(
          h(
            "button",
            {
              type: "button",
              class: "msg-action",
              disabled: streaming !== null,
              onclick: () =>
                void runMessageStream(
                  "regenerate",
                  (signal, onEvent) =>
                    streamRegenerate(msg.messageId, msg.nextCandidateIndex, { signal, onEvent }),
                  { assistantId: msg.messageId, hideMessageId: msg.messageId },
                ),
            },
            "Regenerate",
          ),
        );
      }
      if (msg.canContinue) {
        buttons.push(
          h(
            "button",
            {
              type: "button",
              class: "msg-action",
              disabled: streaming !== null,
              onclick: () =>
                void runMessageStream(
                  "continue",
                  (signal, onEvent) =>
                    streamContinue(msg.messageId, newClientRequestId(), { signal, onEvent }),
                  {
                    assistantId: msg.messageId,
                    hideMessageId: msg.messageId,
                    initialContent: msg.content,
                  },
                ),
            },
            "Continue",
          ),
        );
      }
      if (!msg.innerThoughtUnlocked) {
        buttons.push(
          h(
            "button",
            {
              type: "button",
              class: "msg-action",
              disabled: streaming !== null || innerDraft !== null,
              onclick: () => void unlockInnerThought(msg.messageId),
            },
            "Inner thought",
          ),
        );
      }
    }
    if (msg.canDelete) {
      buttons.push(
        h(
          "button",
          {
            type: "button",
            class: "msg-action",
            onclick: () => void handleDeleteMessage(msg),
          },
          "Delete",
        ),
      );
    }
    if (msg.canReport) {
      buttons.push(
        h(
          "button",
          { type: "button", class: "msg-action", onclick: () => openReportModal(msg) },
          "Report",
        ),
      );
    }
    if (!buttons.length) return null;
    return h("div", { class: "msg-actions" }, ...buttons);
  }

  function messageRow(msg: ChatMessage): HTMLElement {
    if (streaming?.hideMessageId === msg.messageId) return h("div", { hidden: true });
    const isUser = msg.role === "user";
    const bubble = h("div", { class: "bubble" });
    if (msg.status === "failed") {
      bubble.classList.add("bubble--failed");
      bubble.appendChild(h("p", { class: "bubble-text" }, msg.content || "Message failed to generate."));
      bubble.appendChild(
        h(
          "div",
          { class: "msg-failed" },
          h("span", null, "Generation failed."),
          h(
            "button",
            {
              type: "button",
              class: "link-btn",
              onclick: () => {
                if (!detail) return;
                void runMessageStream(
                  "retry",
                  (signal, onEvent) =>
                    streamRetry(chatId, newClientRequestId(), { signal, onEvent }),
                  { assistantId: msg.messageId, hideMessageId: msg.messageId },
                );
              },
            },
            "Retry",
          ),
        ),
      );
    } else if (isUser) {
      bubble.appendChild(h("p", { class: "bubble-text" }, msg.content));
    } else {
      if (msg.isOpening) bubble.appendChild(h("span", { class: "opening-badge" }, "Opening"));
      const textEl = h("div", { class: "bubble-text markdown" });
      if (msg.status === "streaming") {
        textEl.textContent = msg.content;
      } else {
        setMarkdown(textEl, msg.content);
      }
      bubble.appendChild(textEl);
    }

    if (msg.innerThought?.content) {
      bubble.appendChild(
        h(
          "div",
          { class: "inner-thought-box" },
          h("span", { class: "inner-thought-label" }, "Inner thought"),
          h("p", null, msg.innerThought.content),
        ),
      );
    } else if (innerDraft && innerDraft.messageId === msg.messageId) {
      bubble.appendChild(
        h(
          "div",
          { class: "inner-thought-box inner-thought-box--live" },
          h("span", { class: "inner-thought-label" }, "Inner thought…"),
          h("p", null, innerDraft.content || "…"),
        ),
      );
    }

    const actions = messageActions(msg);
    return h(
      "div",
      { class: `message-row ${isUser ? "message-row--user" : "message-row--assistant"}`, id: `msg-${msg.messageId}` },
      bubble,
      actions,
    );
  }

  function renderMessages() {
    const nodes: Node[] = [];
    if (hasMoreOlder) {
      nodes.push(
        h(
          "div",
          { class: "load-older-wrap" },
          h(
            "button",
            {
              type: "button",
              class: "btn btn-ghost btn-small",
              disabled: loadingOlder,
              onclick: () => void loadOlder(),
            },
            loadingOlder ? "Loading…" : "Load older messages",
          ),
        ),
      );
    }
    for (const msg of messages) {
      nodes.push(messageRow(msg));
    }
    if (innerDraft && !messages.some((m) => m.messageId === innerDraft?.messageId)) {
      nodes.push(h("div", { class: "message-row message-row--assistant" }, h("div", { class: "bubble" }, innerDraft.content)));
    }
    if (streaming) {
      nodes.push(
        h(
          "div",
          { class: "message-row message-row--assistant message-row--streaming" },
          h(
            "div",
            { class: "bubble bubble--streaming" },
            h("div", { class: "bubble-text markdown streaming-bubble-text" }, streaming.content),
            h("span", { class: "typing-caret", "aria-hidden": "true" }, "▍"),
          ),
        ),
      );
    }
    nodes.push(h("div", { class: "scroll-anchor" }));
    replaceContent(messagesEl, ...nodes);
    updateStreamBubbleText();
  }

  function updateStreamBubbleText() {
    const el = messagesEl.querySelector(".streaming-bubble-text");
    if (el && streaming) {
      el.textContent = streaming.content;
      const anchor = messagesEl.querySelector(".scroll-anchor");
      anchor?.scrollIntoView({ block: "end" });
    }
  }

  async function loadOlder() {
    if (loadingOlder || !olderCursor || !detail) return;
    loadingOlder = true;
    renderMessages();
    try {
      const page = await getChatMessages(chatId, { cursor: olderCursor, limit: 30 });
      messages = [...page.messages, ...messages];
      olderCursor = page.nextCursor;
      hasMoreOlder = page.hasMore;
    } catch (error) {
      toast(fullErrorText(error), "error");
    } finally {
      loadingOlder = false;
      renderMessages();
    }
  }

  async function handleSend() {
    if (streaming || !detail) return;
    const content = composerInput.value.trim();
    if (!content) return;
    if (!detail.canSend) {
      toast(detail.unavailableReason || "Character unavailable", "error");
      return;
    }
    const clientRequestId = newClientRequestId();
    const temp = optimisticUserMessage(content, clientRequestId);
    const inspirationId = pendingInspirationId ?? undefined;
    composerInput.value = "";
    composerInput.style.height = "auto";
    inspirationItems = [];
    pendingInspirationId = null;
    await runMessageStream(
      "completion",
      (signal, onEvent) =>
        streamSendMessage(
          chatId,
          { content, clientRequestId, ...(inspirationId ? { inspirationId } : {}) },
          { signal, onEvent },
        ),
      { optimisticUser: temp },
    );
  }

  async function runMessageStream(
    kind: string,
    starter: (signal: AbortSignal, onEvent: (data: Record<string, unknown>) => void) => Promise<void>,
    intent: { optimisticUser?: ChatMessage; hideMessageId?: number; initialContent?: string; assistantId?: number | null },
  ) {
    if (streaming) return;
    const controller = new AbortController();
    streaming = {
      kind,
      assistantId: intent.assistantId ?? null,
      content: intent.initialContent ?? "",
      hideMessageId: intent.hideMessageId ?? null,
      controller,
    };
    if (intent.optimisticUser) messages.push(intent.optimisticUser);
    streamErrorText = "";
    errorBanner.hidden = true;
    renderMessages();
    updateComposerState();

    let eventError: { code: string; message: string; data?: Record<string, unknown> } | null = null;
    try {
      await starter(controller.signal, (data) => {
        const type = String(data.type ?? "");
        if (type === "start") {
          const start = data as unknown as StreamStartEvent;
          if (typeof start.sendMessageId === "number") streaming!.assistantId = start.sendMessageId;
        } else if (type === "delta") {
          streaming!.content += String(data.content ?? "");
          updateStreamBubbleText();
        } else if (type === "done") {
          const wallet = data.wallet as WalletSnapshot | undefined;
          if (wallet) applyWallet(wallet);
          updateWalletDisplay();
        } else if (type === "error") {
          const err = data as unknown as StreamErrorEvent;
          eventError = { code: err.code, message: err.message };
        }
      });
    } catch (error) {
      if ((error as Error)?.name === "AbortError") {
        eventError = { code: "cancelled", message: "Generation cancelled." };
      } else if (error instanceof ApiError) {
        let message = error.message;
        if (error.code === "insufficient_gems") {
          const required = String(error.data?.required ?? "");
          const balance = String(error.data?.balance ?? "");
          message = `Not enough gems${required ? ` (need ${required}, you have ${balance})` : ""}.`;
        }
        eventError = { code: error.code, message, data: error.data };
      } else {
        eventError = { code: "error", message: fullErrorText(error) };
      }
    }

    streaming = null;
    await reloadDetail(true);
    renderHeaderAndComposer();
    renderMessages();
    updateWalletDisplay();
    const err = eventError as { code: string; message: string } | null;
    if (err) {
      if (err.code === "cancelled") {
        toast("Generation cancelled.", "info");
      } else {
        showBanner(err.message);
        toast(err.message, "error");
      }
    }
  }

  async function unlockInnerThought(messageId: number) {
    if (innerDraft) return;
    innerDraft = { messageId, content: "" };
    renderMessages();
    let errorMessage = "";
    try {
      await streamInnerThought(messageId, {
        onEvent: (data) => {
          const type = String(data.type ?? "");
          if (type === "delta") {
            innerDraft!.content += String(data.content ?? "");
            renderMessages();
          } else if (type === "done") {
            const msg = data.message as ChatMessage | undefined;
            if (msg) {
              const idx = messages.findIndex((m) => m.messageId === messageId);
              if (idx >= 0) messages[idx] = msg;
            }
            applyEntitlements({
              innerThoughtFreeRemaining: Number(data.innerThoughtFreeRemaining ?? 0),
              innerThoughtFreeTotal: Number(data.innerThoughtFreeTotal ?? 0),
            });
            innerDraft = null;
            renderMessages();
          } else if (type === "error") {
            errorMessage = String(data.message ?? "Inner thought unlock failed");
            innerDraft = null;
            renderMessages();
          }
        },
      });
    } catch (error) {
      innerDraft = null;
      renderMessages();
      errorMessage = fullErrorText(error);
    }
    if (errorMessage) toast(errorMessage, "error");
  }

  async function handleInspiration() {
    if (inspirationLoading || !detail) return;
    inspirationLoading = true;
    updateComposerState();
    try {
      const result = await getInspiration(chatId, newClientRequestId());
      inspirationItems = result.items;
      pendingInspirationId = null;
      applyEntitlements({
        inspirationFreeRemaining: result.inspirationFreeRemaining,
        inspirationFreeTotal: result.inspirationFreeTotal,
      });
      renderInspirationPanel();
    } catch (error) {
      let message = fullErrorText(error);
      if (error instanceof ApiError && error.code === "insufficient_gems") {
        message = "Not enough gems to generate inspiration.";
      }
      toast(message, "error");
    } finally {
      inspirationLoading = false;
      updateComposerState();
    }
  }

  function openModeSheet() {
    if (!detail) return;
    const modes = appStore.getState().config?.chatModes ?? [];
    let close = () => {};
    const content = h(
      "div",
      { class: "stack" },
      h("h2", { class: "dialog-title" }, "Chat mode"),
      ...modes.map((mode) =>
        h(
          "button",
          {
            type: "button",
            class: `option-row${detail!.mode === mode.key ? " is-selected" : ""}`,
            onclick: async () => {
              try {
                const res = await patchChat(chatId, { mode: mode.key });
                detail!.mode = res.mode;
                close();
                renderHeaderAndComposer();
                toast(`Mode: ${mode.title}`, "success");
              } catch (error) {
                toast(fullErrorText(error), "error");
              }
            },
          },
          h("div", null, h("strong", null, mode.title), h("div", { class: "muted small" }, mode.subtitle)),
          h("span", { class: "chip chip--tiny" }, mode.price.display),
        ),
      ),
    );
    close = openModal(content);
  }

  function openMenuSheet() {
    if (!detail) return;
    let close = () => {};
    const sheet = h(
      "div",
      { class: "stack" },
      h("h2", { class: "dialog-title" }, "Chat options"),
      h(
        "a",
        { class: "option-row", href: `/chat/conversations/${chatId}/memory`, "data-link": "", onclick: () => close() },
        h("strong", null, "Memory settings"),
        h("span", { class: "muted small" }, detail.memory.enabled ? "On" : "Off"),
      ),
      h(
        "a",
        { class: "option-row", href: `/chat/conversations/${chatId}/custom-memory`, "data-link": "", onclick: () => close() },
        h("strong", null, "Custom memory"),
        h("span", { class: "muted small" }, "›"),
      ),
      h(
        "a",
        { class: "option-row", href: `/chat/conversations/${chatId}/intimacy`, "data-link": "", onclick: () => close() },
        h("strong", null, "Intimacy"),
        h("span", { class: "muted small" }, `Lv.${detail.stats.intimacyLevel} ›`),
      ),
      h(
        "a",
        { class: "option-row", href: `/chat/conversations/${chatId}/memory-reels`, "data-link": "", onclick: () => close() },
        h("strong", null, "Memory reels"),
        h("span", { class: "muted small" }, "Placeholder ›"),
      ),
      h(
        "button",
        {
          type: "button",
          class: "option-row",
          onclick: () => {
            close();
            openPersonaModal();
          },
        },
        h("strong", null, "Persona"),
        h("span", { class: "muted small" }, detail.selectedPersona ? detail.selectedPersona.name : "None"),
      ),
      h(
        "a",
        { class: "option-row", href: `/chat/conversations/${chatId}/search`, "data-link": "", onclick: () => close() },
        h("strong", null, "Search messages"),
        h("span", { class: "muted small" }, "›"),
      ),
      h(
        "a",
        { class: "option-row", href: "/my/personas", "data-link": "", onclick: () => close() },
        h("strong", null, "Manage personas"),
        h("span", { class: "muted small" }, "›"),
      ),
      h(
        "button",
        {
          type: "button",
          class: "option-row",
          onclick: async () => {
            close();
            const ok = await confirmDialog({
              title: "Reset this chat?",
              message: "All messages will be cleared and the opening message restored.",
              confirmText: "Reset chat",
              danger: true,
            });
            if (!ok) return;
            try {
              const fresh = await resetChat(chatId);
              detail = fresh;
              messages = fresh.messages;
              olderCursor = fresh.nextCursor;
              hasMoreOlder = fresh.hasMore;
              inspirationItems = [];
              renderAll();
              scrollToBottom();
              toast("Chat reset.", "info");
            } catch (error) {
              toast(fullErrorText(error), "error");
            }
          },
        },
        h("strong", null, "Reset chat"),
        h("span", { class: "muted small" }, "Clear messages"),
      ),
      h(
        "button",
        {
          type: "button",
          class: "option-row option-row--danger",
          onclick: async () => {
            close();
            const ok = await confirmDialog({
              title: "Delete chat?",
              message: "This conversation will be removed from your chat list.",
              confirmText: "Delete chat",
              danger: true,
            });
            if (!ok) return;
            try {
              await deleteChat(chatId);
              toast("Chat deleted.", "info");
              router.navigate("/chat", { replace: true });
            } catch (error) {
              toast(fullErrorText(error), "error");
            }
          },
        },
        h("strong", null, "Delete chat"),
      ),
    );
    close = openModal(sheet);
  }

  async function openPersonaModal() {
    let close = () => {};
    const listEl = h("div", { class: "stack" }, h("p", { class: "muted small" }, "Loading personas…"));
    const choose = async (persona: Persona | null) => {
      try {
        await selectPersona(chatId, persona ? persona.personaId : null);
        detail!.selectedPersona = persona
          ? {
              personaId: persona.personaId,
              name: persona.name,
              avatarUrl: persona.avatarUrl,
              gender: persona.gender,
              age: persona.age,
              about: persona.about,
            }
          : null;
        close();
        renderHeaderAndComposer();
        toast(persona ? `Persona: ${persona.name}` : "Persona cleared.", "success");
      } catch (error) {
        toast(fullErrorText(error), "error");
      }
    };
    const content = h(
      "div",
      { class: "stack" },
      h("h2", { class: "dialog-title" }, "Choose a persona"),
      listEl,
      h("a", { class: "link-btn", href: "/my/personas", "data-link": "", onclick: () => close() }, "Manage personas"),
    );
    close = openModal(content);
    try {
      const data = await listPersonas();
      if (!data.personas.length) {
        replaceContent(
          listEl,
          h("p", { class: "muted small" }, "You haven't created any personas yet."),
        );
      } else {
        replaceContent(
          listEl,
          ...data.personas.map((p) =>
            h(
              "button",
              {
                type: "button",
                class: `option-row${detail?.selectedPersona?.personaId === p.personaId ? " is-selected" : ""}`,
                onclick: () => void choose(p),
              },
              h("div", null, h("strong", null, p.name), h("div", { class: "muted small" }, [p.gender.replace("_", " "), p.age, p.about].filter(Boolean).join(" · "))),
            ),
          ),
          h(
            "button",
            {
              type: "button",
              class: `option-row${detail?.selectedPersona ? "" : " is-selected"}`,
              onclick: () => void choose(null),
            },
            h("strong", null, "No persona"),
          ),
        );
      }
    } catch (error) {
      replaceContent(listEl, h("p", { class: "form-message form-message--error" }, fullErrorText(error)));
    }
  }

  function openEditMessageModal(msg: ChatMessage) {
    const input = textArea({ rows: "3", maxlength: "4000", value: msg.content });
    const errorEl = h("div", { class: "form-message form-message--error", hidden: true });
    const saveBtn = h("button", { type: "submit", class: "btn btn-primary btn-block" }, "Save") as HTMLButtonElement;
    let close = () => {};
    const form = h(
      "form",
      {
        class: "stack",
        onsubmit: async (event: Event) => {
          event.preventDefault();
          const content = input.value.trim();
          if (!content) {
            errorEl.hidden = false;
            errorEl.textContent = "Message cannot be empty.";
            return;
          }
          saveBtn.disabled = true;
          try {
            const updated = await editMessage(msg.messageId, content);
            const idx = messages.findIndex((m) => m.messageId === msg.messageId);
            if (idx >= 0) messages[idx] = updated;
            close();
            renderMessages();
            toast("Message updated.", "success");
          } catch (error) {
            errorEl.hidden = false;
            errorEl.textContent = fullErrorText(error);
            saveBtn.disabled = false;
          }
        },
      },
      h("h2", { class: "dialog-title" }, "Edit message"),
      input,
      errorEl,
      saveBtn,
    );
    close = openModal(form);
    input.focus();
  }

  async function handleDeleteMessage(msg: ChatMessage) {
    const ok = await confirmDialog({
      title: "Delete message?",
      message: "The message will be removed from the conversation.",
      confirmText: "Delete",
      danger: true,
    });
    if (!ok) return;
    try {
      await deleteMessage(msg.messageId);
      messages = messages.filter((m) => m.messageId !== msg.messageId);
      renderMessages();
      toast("Message deleted.", "info");
    } catch (error) {
      toast(fullErrorText(error), "error");
    }
  }

  function openReportModal(msg: ChatMessage) {
    const select = h("select", { class: "input select" });
    for (const reason of REPORT_REASONS) {
      const opt = document.createElement("option");
      opt.value = reason.value;
      opt.textContent = reason.label;
      select.appendChild(opt);
    }
    const detailInput = textArea({ rows: "3", maxlength: "1000", placeholder: "Optional details" });
    const errorEl = h("div", { class: "form-message form-message--error", hidden: true });
    const submitBtn = h("button", { type: "submit", class: "btn btn-danger btn-block" }, "Submit report") as HTMLButtonElement;
    let close = () => {};
    const form = h(
      "form",
      {
        class: "stack",
        onsubmit: async (event: Event) => {
          event.preventDefault();
          submitBtn.disabled = true;
          try {
            await reportContent({
              targetType: "message",
              targetId: msg.messageId,
              reason: select.value,
              detail: detailInput.value.trim(),
            });
            toast("Report submitted. Thank you.", "success");
            close();
          } catch (error) {
            errorEl.hidden = false;
            errorEl.textContent = fullErrorText(error);
            submitBtn.disabled = false;
          }
        },
      },
      h("h2", { class: "dialog-title" }, "Report message"),
      h("label", { class: "field" }, h("span", { class: "field-label" }, "Reason"), select),
      h("label", { class: "field" }, h("span", { class: "field-label" }, "Details"), detailInput),
      errorEl,
      submitBtn,
    );
    close = openModal(form);
  }

}
