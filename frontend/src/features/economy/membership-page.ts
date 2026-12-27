import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { appStore, refreshMe } from "../../app/state";
import { fullErrorText } from "../../ui/forms";
import { toast } from "../../ui/toast";
import {
  clearPendingOrder,
  getOrder,
  getSubscriptionProducts,
  mockCompleteOrder,
  readPendingOrder,
  type SubscriptionProduct,
} from "./economy-api";
import {
  paymentErrorMessage,
  pollOrder,
  purchaseProduct,
} from "./payment-flow";

const BENEFIT_LABELS: Array<[string, string]> = [
  ["monthlyGemAmount", "Monthly gems"],
  ["checkinRewardMultiplier", "Check-in multiplier"],
  ["chatPersonaLimit", "Persona slots"],
  ["customMemoryLimit", "Custom memory characters"],
  ["conversationMemoryLimit", "Conversation memory tokens"],
  ["dailyFreeInspirationReplyLimit", "Free inspirations / day"],
  ["dailyFreeRegenerateLimit", "Free regenerations / day"],
  ["pinnedCharacterLimit", "Pinned chats"],
  ["fasterReply", "Faster replies"],
  ["advancedModel", "Advanced model"],
  ["earlyFeatureAccess", "Early features"],
];

export function renderMembershipPage(view: HTMLElement, router: Router): void {
  let products: SubscriptionProduct[] = [];
  let selectedTier: "plus" | "ultra" = "plus";
  let selectedCycle: "monthly" | "yearly" = "monthly";
  let busy = false;
  let processingOrder = false;

  const statusBanner = h("div", { class: "form-message", hidden: true, role: "status" });

  function activeMembership(): { tier: string; cycle: string; active: boolean } {
    const user = appStore.getState().user;
    const m = user?.membership;
    if (!m || !["plus", "ultra"].includes(m.tier)) {
      return { tier: "none", cycle: "", active: false };
    }
    const active = !m.expireTime || m.expireTime * 1000 > Date.now();
    return { tier: m.tier, cycle: m.billingCycle, active };
  }

  function showStatus(kind: "info" | "success" | "error", text: string) {
    statusBanner.hidden = !text;
    statusBanner.className = `form-message form-message--${kind}`;
    statusBanner.textContent = text;
  }

  function currentMembershipCard(): HTMLElement {
    const user = appStore.getState().user;
    const m = user?.membership;
    const current = activeMembership();
    if (!m || current.tier === "none") {
      return h(
        "div",
        { class: "card membership-current" },
        h("span", { class: "eyebrow" }, "Current plan"),
        h("strong", { class: "membership-current-tier" }, "Free"),
        h("p", { class: "muted small" }, "Upgrade to unlock more gems, personas and memory."),
      );
    }
    const expiry = m.expireTime
      ? new Date(m.expireTime * 1000).toLocaleDateString([], { year: "numeric", month: "short", day: "numeric" })
      : "—";
    return h(
      "div",
      { class: "card membership-current" },
      h(
        "div",
        { class: "card-row" },
        h("div", null, h("span", { class: "eyebrow" }, "Current plan"), h("strong", { class: "membership-current-tier" }, m.tier === "plus" ? "joiara Plus" : "joiara Ultra")),
        h("span", { class: `badge${current.active ? " badge--ok" : ""}` }, current.active ? "Active" : "Expired"),
      ),
      h(
        "div",
        { class: "membership-current-meta muted small" },
        `${m.billingCycle || "—"} · ${m.autoRenew ? "auto-renews" : "does not auto-renew"} · ${current.active ? `renews/expires ${expiry}` : `expired ${expiry}`} · via ${m.provider || "web"}`,
      ),
    );
  }

  function findProduct(): SubscriptionProduct | null {
    return (
      products.find((p) => p.tier === selectedTier && p.billingCycle === selectedCycle) ?? null
    );
  }

  function paint() {
    const product = findProduct();
    const current = activeMembership();
    const isCurrent =
      current.active && current.tier === selectedTier && current.cycle === selectedCycle;
    const benefitsCfg =
      appStore.getState().config?.membershipBenefits?.[selectedTier] ?? {};

    const tierTabs = h(
      "div",
      { class: "segmented segmented--two" },
      ...(["plus", "ultra"] as const).map((tier) =>
        h(
          "button",
          {
            type: "button",
            class: `seg-tab${selectedTier === tier ? " is-active" : ""}`,
            onclick: () => {
              selectedTier = tier;
              paint();
            },
          },
          tier === "plus" ? "Plus" : "Ultra",
        ),
      ),
    );
    const cycleTabs = h(
      "div",
      { class: "segmented segmented--two" },
      ...(["monthly", "yearly"] as const).map((cycle) =>
        h(
          "button",
          {
            type: "button",
            class: `seg-tab${selectedCycle === cycle ? " is-active" : ""}`,
            onclick: () => {
              selectedCycle = cycle;
              paint();
            },
          },
          cycle === "monthly" ? "Monthly" : "Yearly",
        ),
      ),
    );

    const benefitRows = BENEFIT_LABELS.map(([key, label]) => {
      const raw = benefitsCfg[key];
      if (raw === undefined) return null;
      const value =
        typeof raw === "boolean"
          ? raw
            ? "Yes"
            : "No"
          : String(raw);
      return h("div", { class: "card-row" }, h("span", { class: "muted" }, label), h("span", null, value));
    }).filter(Boolean);

    const buyBtn = h(
      "button",
      {
        type: "button",
        class: "btn btn-primary btn-block",
        disabled: busy || processingOrder || isCurrent || !product,
        onclick: () => {
          if (product) void buy(product);
        },
      },
      isCurrent
        ? "Current plan"
        : busy
          ? "Starting…"
          : current.active
            ? `Switch to ${selectedTier === "plus" ? "Plus" : "Ultra"} ${selectedCycle}`
            : `Subscribe to ${selectedTier === "plus" ? "Plus" : "Ultra"}`,
    );

    replaceContent(
      view,
      h(
        "section",
        { class: "page membership-page" },
        h("div", { class: "page-top" }, h("a", { class: "back-link", href: "/my", "data-link": "" }, "‹ Me")),
        h("h1", { class: "page-title" }, "Membership"),
        h("p", { class: "muted" }, "More gems, more personas, deeper memory."),
        currentMembershipCard(),
        statusBanner,
        h("div", { class: "card stack" },
          tierTabs,
          cycleTabs,
          product
            ? h(
                "div",
                { class: "membership-plan" },
                h("div", { class: "card-row" },
                  h("div", null, h("strong", null, product.title), h("div", { class: "muted small" }, product.description)),
                  h("div", { class: "membership-price" }, h("strong", null, product.priceDisplay), product.originalPriceCents > product.priceCents ? h("span", { class: "muted small gem-original" }, `${product.currencySymbol}${(product.originalPriceCents / 100).toFixed(2)}`) : null),
                ),
                h("div", { class: "membership-includes" }, h("span", { class: "eyebrow" }, "Includes"),
                  h("div", { class: "stack stack--sm" }, ...benefitRows),
                ),
              )
            : h("p", { class: "muted" }, "This plan is currently unavailable."),
          buyBtn,
        ),
        h(
          "a",
          { class: "link-btn", href: "/my/paywall", "data-link": "" },
          "Need gems instead? Visit the gem shop",
        ),
      ),
    );
  }

  async function buy(product: SubscriptionProduct) {
    if (busy || processingOrder) return;
    busy = true;
    showStatus("info", "");
    paint();
    try {
      const result = await purchaseProduct(
        { productId: product.productId, title: product.title, priceDisplay: product.priceDisplay },
        "/my/membership",
      );
      if (result.status === "delivered") {
        await refreshMe();
        showStatus("success", `Welcome to ${product.title}! Your membership is active.`);
        toast("Membership updated!", "success");
      } else if (result.status === "cancelled") {
        showStatus("info", "Purchase cancelled.");
      }
    } catch (error) {
      showStatus("error", paymentErrorMessage(error));
      toast(paymentErrorMessage(error), "error");
    } finally {
      busy = false;
      paint();
    }
  }

  async function handleOrder(orderId: string, label = "Checking payment status…") {
    if (processingOrder) return;
    processingOrder = true;
    showStatus("info", label);
    paint();
    try {
      const order = await pollOrder(orderId);
      if (order.status === "delivered") {
        clearPendingOrder();
        await refreshMe();
        showStatus("success", "Membership payment complete!");
        toast("Membership updated!", "success");
      } else if (["failed", "closed", "refunded"].includes(order.status)) {
        clearPendingOrder();
        showStatus("error", `Payment ${order.status}. You were not charged.`);
      } else if (order.isMock) {
        showStatus("info", "You have a pending demo order.");
        const resumeBtn = h(
          "button",
          {
            type: "button",
            class: "btn btn-primary btn-small",
            onclick: async () => {
              try {
                showStatus("info", "Completing demo payment…");
                const paid = await mockCompleteOrder(orderId);
                if (paid.status === "delivered") {
                  clearPendingOrder();
                  await refreshMe();
                  showStatus("success", "Membership payment complete!");
                  paint();
                }
              } catch (error) {
                showStatus("error", paymentErrorMessage(error));
              }
            },
          },
          "Complete pending demo payment",
        );
        statusBanner.appendChild(document.createTextNode(" "));
        statusBanner.appendChild(resumeBtn);
      } else {
        showStatus("info", "Payment is still processing. Refresh in a moment to check again.");
      }
    } catch (error) {
      showStatus("error", paymentErrorMessage(error));
    } finally {
      processingOrder = false;
      paint();
    }
  }

  async function recovery() {
    const query = new URLSearchParams(window.location.search);
    const queryOrder = query.get("orderId");
    if (queryOrder) {
      await handleOrder(queryOrder, "Confirming your membership payment…");
      return;
    }
    const pending = readPendingOrder();
    if (pending) {
      try {
        const order = await getOrder(pending);
        if (order.status === "delivered") {
          clearPendingOrder();
          await refreshMe();
          showStatus("success", "Previous membership payment completed.");
        } else if (["failed", "closed", "refunded"].includes(order.status)) {
          clearPendingOrder();
        } else {
          await handleOrder(pending, "Recovering pending payment…");
        }
      } catch {
        clearPendingOrder();
      }
    }
  }

  replaceContent(
    view,
    h(
      "section",
      { class: "page" },
      h("h1", { class: "page-title" }, "Membership"),
      h("div", { class: "card" }, h("div", { class: "skeleton skeleton-line" })),
    ),
  );

  void (async () => {
    try {
      const data = await getSubscriptionProducts();
      products = data.items;
      const current = activeMembership();
      if (current.active) {
        selectedTier = current.tier === "ultra" ? "ultra" : "plus";
        selectedCycle = current.cycle === "yearly" ? "yearly" : "monthly";
      }
      paint();
      void recovery();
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
  })();
  void router;
}
