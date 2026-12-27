import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { fullErrorText, selectInput, setButtonBusy, textArea, textInput } from "../../ui/forms";
import { openModal } from "../../ui/modal";
import { toast } from "../../ui/toast";
import {
  adminAuditEvents,
  adminConfig,
  adminCreateNotification,
  adminFeedback,
  adminLlmRequestDetail,
  adminLlmRequests,
  adminNotifications,
  adminOverview,
  adminReports,
  adminSetConfig,
  adminUpdateReport,
  adminUsers,
  getAdminToken,
  isAdminAuthError,
  setAdminToken,
  type AdminOverview,
} from "./admin-api";

type AdminTab =
  | "overview"
  | "llm"
  | "users"
  | "audit"
  | "reports"
  | "feedback"
  | "notifications"
  | "config";

const TABS: Array<{ id: AdminTab; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "llm", label: "LLM logs" },
  { id: "users", label: "Users" },
  { id: "audit", label: "Audit" },
  { id: "reports", label: "Reports" },
  { id: "feedback", label: "Feedback" },
  { id: "notifications", label: "Notifications" },
  { id: "config", label: "Config" },
];

function fmt(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

export function renderAdminPage(view: HTMLElement, router: Router): void {
  let activeTab: AdminTab = "overview";
  let llmKind = "";
  let llmStatus = "";

  function renderTokenForm(message = "") {
    const tokenInput = textInput({
      type: "password",
      placeholder: "Admin token",
      autocomplete: "off",
      value: getAdminToken() ? "" : "",
    });
    const errorEl = h("div", { class: "form-message form-message--error", hidden: !message, role: "alert" }, message);
    const form = h(
      "form",
      {
        class: "stack",
        onsubmit: (event: Event) => {
          event.preventDefault();
          const token = tokenInput.value.trim();
          if (!token) {
            errorEl.hidden = false;
            errorEl.textContent = "Enter the admin token.";
            return;
          }
          setAdminToken(token);
          renderMain();
        },
      },
      h("label", { class: "field" }, h("span", { class: "field-label" }, "Admin token"), tokenInput),
      errorEl,
      h("button", { type: "submit", class: "btn btn-primary btn-block" }, "Open admin"),
    );
    replaceContent(
      view,
      h(
        "section",
        { class: "page admin-page" },
        h("h1", { class: "page-title" }, "Admin"),
        h(
          "p",
          { class: "muted" },
          "Enter the token from ADMIN_TOKEN in backend/.env. Dev default: dev-admin-token-change-me",
        ),
        h("div", { class: "card" }, form),
        h("a", { class: "link-btn", href: "/home", "data-link": "" }, "← Back to app"),
      ),
    );
    tokenInput.focus();
  }

  function renderMain() {
    const tabsEl = h("div", { class: "admin-tabs" });
    const contentEl = h("div", { class: "admin-content" });

    function paintTabs() {
      replaceContent(
        tabsEl,
        ...TABS.map((tab) =>
          h(
            "button",
            {
              type: "button",
              class: `admin-tab${activeTab === tab.id ? " is-active" : ""}`,
              onclick: () => {
                activeTab = tab.id;
                paintTabs();
                void loadTab();
              },
            },
            tab.label,
          ),
        ),
      );
    }

    function handleError(error: unknown) {
      if (isAdminAuthError(error)) {
        setAdminToken("");
        renderTokenForm("Invalid admin token. Please try again.");
        return;
      }
      replaceContent(
        contentEl,
        h("div", { class: "form-message form-message--error" }, fullErrorText(error)),
      );
    }

    function setLoading() {
      replaceContent(
        contentEl,
        h(
          "div",
          { class: "stack" },
          h("div", { class: "skeleton skeleton-line" }),
          h("div", { class: "skeleton skeleton-line" }),
          h("div", { class: "skeleton skeleton-line skeleton-line--medium" }),
        ),
      );
    }

    async function loadTab() {
      setLoading();
      try {
        if (activeTab === "overview") await loadOverview();
        else if (activeTab === "llm") await loadLlm();
        else if (activeTab === "users") await loadUsers();
        else if (activeTab === "audit") await loadAudit();
        else if (activeTab === "reports") await loadReports();
        else if (activeTab === "feedback") await loadFeedback();
        else if (activeTab === "notifications") await loadNotifications();
        else if (activeTab === "config") await loadConfig();
      } catch (error) {
        handleError(error);
      }
    }

    async function loadOverview() {
      const data: AdminOverview = await adminOverview();
      const labels: Array<[keyof AdminOverview, string]> = [
        ["users", "Active users"],
        ["characters", "Characters"],
        ["chats", "Chats"],
        ["messages", "Messages"],
        ["llmRequests", "LLM requests"],
        ["llmErrors", "LLM errors"],
        ["orders", "Orders"],
        ["deliveredOrders", "Delivered orders"],
        ["feedback", "Feedback"],
        ["openReports", "Open reports"],
        ["notifications", "Notifications"],
        ["deletedUsers", "Deleted users"],
      ];
      replaceContent(
        contentEl,
        h(
          "div",
          { class: "admin-stats" },
          ...labels.map(([key, label]) =>
            h(
              "div",
              { class: "admin-stat card" },
              h("span", { class: "eyebrow" }, label),
              h("strong", null, String(data[key] ?? 0)),
            ),
          ),
        ),
      );
    }

    async function openLlmDetail(requestId: string) {
      let close = () => {};
      const body = h("div", { class: "stack" }, h("p", { class: "muted" }, "Loading…"));
      close = openModal(
        h(
          "div",
          { class: "stack" },
          h("div", { class: "card-row" }, h("h2", { class: "dialog-title" }, "LLM request"), h("button", { type: "button", class: "link-btn", onclick: () => close() }, "Close")),
          body,
        ),
      );
      try {
        const detail = await adminLlmRequestDetail(requestId);
        const meta = detail.metadata;
        replaceContent(
          body,
          h(
            "div",
            { class: "card stack stack--sm" },
            h("div", { class: "card-row" }, h("span", { class: "muted" }, "Request ID"), h("code", { class: "small" }, meta.requestId)),
            h("div", { class: "card-row" }, h("span", { class: "muted" }, "User / chat"), h("span", null, `${meta.userId} / ${meta.chatId ?? "—"}`)),
            h("div", { class: "card-row" }, h("span", { class: "muted" }, "Kind / status"), h("span", null, `${meta.kind} / ${meta.status}`)),
            h("div", { class: "card-row" }, h("span", { class: "muted" }, "Model"), h("span", null, `${meta.provider} · ${meta.model}`)),
            h("div", { class: "card-row" }, h("span", { class: "muted" }, "Tokens in/out/reasoning/total"), h("span", null, `${meta.promptTokens ?? 0} / ${meta.completionTokens ?? 0} / ${meta.reasoningTokens ?? 0} / ${meta.totalTokens ?? 0}`)),
            h("div", { class: "card-row" }, h("span", { class: "muted" }, "Latency"), h("span", null, `${meta.latencyMs ?? 0} ms`)),
            h("div", { class: "card-row" }, h("span", { class: "muted" }, "IP / UA"), h("span", { class: "small" }, `${meta.ip} · ${meta.userAgent}`)),
            h("div", { class: "card-row" }, h("span", { class: "muted" }, "Files"), h("span", { class: "small" }, `${meta.requestFile} / ${meta.responseFile}`)),
            meta.errorMessage ? h("div", { class: "form-message form-message--error" }, `${meta.errorCode}: ${meta.errorMessage}`) : null,
          ),
          h("span", { class: "eyebrow" }, "Raw request"),
          h("pre", { class: "admin-json" }, JSON.stringify(detail.request, null, 2)),
          h("span", { class: "eyebrow" }, "Raw response"),
          h("pre", { class: "admin-json" }, JSON.stringify(detail.response, null, 2)),
        );
      } catch (error) {
        replaceContent(body, h("div", { class: "form-message form-message--error" }, fullErrorText(error)));
      }
    }

    async function loadLlm() {
      const data = await adminLlmRequests({ kind: llmKind || undefined, status: llmStatus || undefined });
      const kindSelect = selectInput(
        [
          { value: "", label: "All kinds" },
          { value: "completion", label: "completion" },
          { value: "continue", label: "continue" },
          { value: "retry", label: "retry" },
          { value: "regenerate", label: "regenerate" },
          { value: "inspiration", label: "inspiration" },
          { value: "inner_thought", label: "inner_thought" },
        ],
        { value: llmKind },
      );
      const statusSelect = selectInput(
        [
          { value: "", label: "All statuses" },
          { value: "success", label: "success" },
          { value: "error", label: "error" },
          { value: "cancelled", label: "cancelled" },
        ],
        { value: llmStatus },
      );
      kindSelect.addEventListener("change", () => {
        llmKind = kindSelect.value;
        void loadTab();
      });
      statusSelect.addEventListener("change", () => {
        llmStatus = statusSelect.value;
        void loadTab();
      });
      replaceContent(
        contentEl,
        h(
          "div",
          { class: "stack" },
          h(
            "div",
            { class: "card-row" },
            h("strong", null, `${data.items.length} LLM requests`),
            h("div", { class: "admin-filters" }, kindSelect, statusSelect),
          ),
          ...data.items.map((item) =>
            h(
              "div",
              { class: "admin-row card" },
              h(
                "div",
                { class: "admin-row-main" },
                h("div", { class: "card-row" }, h("strong", null, `${item.kind} · user ${item.userId}`), h("span", { class: `badge${item.status === "success" ? " badge--ok" : item.status === "error" ? " badge--danger" : ""}` }, item.status)),
                h("span", { class: "muted small" }, `${fmt(item.createdAt)} · ${item.model} · tokens ${item.promptTokens ?? 0}/${item.completionTokens ?? 0} · ${item.latencyMs ?? 0}ms · chat ${item.chatId ?? "—"}`),
                h("span", { class: "muted small admin-mono" }, item.requestId),
              ),
              h("button", { type: "button", class: "btn btn-ghost btn-small", onclick: () => void openLlmDetail(item.requestId) }, "View"),
            ),
          ),
        ),
      );
    }

    async function loadUsers() {
      const data = await adminUsers();
      replaceContent(
        contentEl,
        h(
          "div",
          { class: "stack" },
          ...data.items.map((user) =>
            h(
              "div",
              { class: "card admin-row" },
              h(
                "div",
                { class: "admin-row-main" },
                h("div", { class: "card-row" }, h("strong", null, user.email || `deleted-${user.uid}`), h("span", { class: "badge" }, `#${user.uid}`)),
                h("span", { class: "muted small" }, `${user.name || "No name"} · ${user.loginProvider} · created ${fmt(user.createdAt)}${user.deletedAt ? " · DELETED" : ""}`),
              ),
            ),
          ),
        ),
      );
    }

    async function loadAudit() {
      const data = await adminAuditEvents(150);
      replaceContent(
        contentEl,
        h(
          "div",
          { class: "stack" },
          ...data.items.map((ev) =>
            h(
              "div",
              { class: "card admin-row" },
              h(
                "div",
                { class: "admin-row-main" },
                h("div", { class: "card-row" }, h("strong", null, ev.event_type), h("span", { class: "badge" }, ev.user_id ? `user ${ev.user_id}` : "system")),
                h("span", { class: "muted small" }, `${fmt(ev.created_at)} · ${ev.ip} · ${ev.method} ${ev.path} · ${ev.user_agent}`),
                ev.metadata && Object.keys(ev.metadata).length
                  ? h("code", { class: "admin-meta" }, JSON.stringify(ev.metadata))
                  : null,
              ),
            ),
          ),
        ),
      );
    }

    async function loadReports() {
      const data = await adminReports();
      replaceContent(
        contentEl,
        h(
          "div",
          { class: "stack" },
          ...data.items.map((report) =>
            h(
              "div",
              { class: "card stack stack--sm" },
              h("div", { class: "card-row" }, h("strong", null, `${report.target_type} #${report.target_id}`), h("span", { class: "badge" }, report.status)),
              h("span", { class: "muted small" }, `${report.reason} · reporter ${report.reporter_id} · ${fmt(report.created_at)}`),
              report.detail ? h("p", { class: "prose" }, report.detail) : null,
              h(
                "div",
                { class: "row-wrap" },
                ...(["reviewed", "dismissed", "open"] as const).map((status) =>
                  h(
                    "button",
                    {
                      type: "button",
                      class: "btn btn-ghost btn-small",
                      disabled: report.status === status,
                      onclick: async () => {
                        try {
                          await adminUpdateReport(report.id, status);
                          toast(`Report marked ${status}.`, "success");
                          await loadReports();
                        } catch (error) {
                          handleError(error);
                        }
                      },
                    },
                    `Mark ${status}`,
                  ),
                ),
              ),
            ),
          ),
        ),
      );
    }

    async function loadFeedback() {
      const data = await adminFeedback();
      if (!data.items.length) {
        replaceContent(contentEl, h("p", { class: "muted" }, "No feedback yet."));
        return;
      }
      replaceContent(
        contentEl,
        h(
          "div",
          { class: "stack" },
          ...data.items.map((item) =>
            h(
              "div",
              { class: "card stack stack--sm" },
              h("div", { class: "card-row" }, h("strong", null, `Feedback #${item.id}`), h("span", { class: "muted small" }, `user ${item.userId} · ${fmt(item.createdAt)}`)),
              h("p", { class: "prose" }, item.description),
              item.screenshotUrls.length
                ? h(
                    "div",
                    { class: "row-wrap" },
                    ...item.screenshotUrls.map((url) =>
                      h("a", { href: url, target: "_blank", rel: "noopener noreferrer", class: "link-btn" }, "View screenshot"),
                    ),
                  )
                : null,
            ),
          ),
        ),
      );
    }

    async function loadNotifications() {
      const data = await adminNotifications();
      const titleInput = textInput({ maxlength: "120", placeholder: "Notification title" });
      const bodyInput = textArea({ rows: "3", maxlength: "5000", placeholder: "Markdown message body" });
      const categorySelect = selectInput(
        [
          { value: "announcements", label: "Announcement" },
          { value: "product_update", label: "Product update" },
          { value: "event_promotion", label: "Event / promotion" },
        ],
        { value: "announcements" },
      );
      const sendBtn = h("button", { type: "submit", class: "btn btn-primary btn-block" }, "Send to all users") as HTMLButtonElement;
      const errorEl = h("div", { class: "form-message form-message--error", hidden: true });
      const form = h(
        "form",
        {
          class: "card stack",
          onsubmit: async (event: Event) => {
            event.preventDefault();
            errorEl.hidden = true;
            if (!titleInput.value.trim() || !bodyInput.value.trim()) {
              errorEl.hidden = false;
              errorEl.textContent = "Title and body are required.";
              return;
            }
            setButtonBusy(sendBtn, true, "Sending…", "Send to all users");
            try {
              const res = await adminCreateNotification({
                title: titleInput.value.trim(),
                body: bodyInput.value.trim(),
                category: categorySelect.value,
                broadcast: true,
              });
              toast(`Notification sent to ${res.recipientCount} user(s).`, "success");
              await loadNotifications();
            } catch (error) {
              errorEl.hidden = false;
              errorEl.textContent = fullErrorText(error);
              setButtonBusy(sendBtn, false, "Sending…", "Send to all users");
            }
          },
        },
        h("h2", { class: "section-title" }, "New notification"),
        h("label", { class: "field" }, h("span", { class: "field-label" }, "Title"), titleInput),
        h("label", { class: "field" }, h("span", { class: "field-label" }, "Body (Markdown)"), bodyInput),
        h("label", { class: "field" }, h("span", { class: "field-label" }, "Category"), categorySelect),
        errorEl,
        sendBtn,
      );
      replaceContent(
        contentEl,
        h(
          "div",
          { class: "stack" },
          form,
          h("h2", { class: "section-title" }, "Sent notifications"),
          ...data.items.map((item) =>
            h(
              "div",
              { class: "card stack stack--sm" },
              h("div", { class: "card-row" }, h("strong", null, item.title), h("span", { class: "badge" }, item.category)),
              h("p", { class: "prose" }, item.body),
              h("span", { class: "muted small" }, `${fmt(item.createdAt)} · ${item.recipientCount} recipients · ${item.readCount} read`),
            ),
          ),
        ),
      );
    }

    async function loadConfig() {
      const data = await adminConfig();
      replaceContent(
        contentEl,
        h(
          "div",
          { class: "stack" },
          ...data.items.map((item) => {
            const area = textArea({
              rows: String(Math.min(12, Math.max(4, JSON.stringify(item.value, null, 2).split("\n").length))),
              value: JSON.stringify(item.value, null, 2),
              class: "input textarea admin-json-input",
            }) as HTMLTextAreaElement;
            const saveBtn = h("button", { type: "button", class: "btn btn-primary btn-small" }, "Save") as HTMLButtonElement;
            saveBtn.addEventListener("click", async () => {
              let parsed: unknown;
              try {
                parsed = JSON.parse(area.value);
              } catch {
                toast("Invalid JSON.", "error");
                return;
              }
              if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
                toast("Config value must be a JSON object.", "error");
                return;
              }
              saveBtn.disabled = true;
              try {
                await adminSetConfig(item.key, parsed as Record<string, unknown>);
                toast(`Saved ${item.key}.`, "success");
              } catch (error) {
                handleError(error);
              } finally {
                saveBtn.disabled = false;
              }
            });
            return h(
              "div",
              { class: "card stack stack--sm" },
              h("div", { class: "card-row" }, h("strong", null, item.key), h("span", { class: "muted small" }, fmt(item.updatedAt))),
              area,
              h("div", { class: "row-wrap row-wrap--end" }, saveBtn),
            );
          }),
        ),
      );
    }

    replaceContent(
      view,
      h(
        "section",
        { class: "page admin-page" },
        h(
          "div",
          { class: "home-toolbar" },
          h("div", null, h("p", { class: "eyebrow" }, "joiara"), h("h1", { class: "page-title" }, "Admin")),
          h(
            "div",
            { class: "toolbar-actions" },
            h("a", { class: "icon-btn", href: "/home", "data-link": "", title: "Back to app" }, "⌂"),
            h(
              "button",
              {
                type: "button",
                class: "icon-btn",
                title: "Sign out of admin",
                onclick: () => {
                  setAdminToken("");
                  renderTokenForm();
                },
              },
              "⎋",
            ),
          ),
        ),
        tabsEl,
        contentEl,
      ),
    );
    paintTabs();
    void loadTab();
    void router;
  }

  if (!getAdminToken()) renderTokenForm();
  else renderMain();
}
