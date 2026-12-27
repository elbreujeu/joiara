import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { appStore, refreshMe } from "../../app/state";
import { fullErrorText } from "../../ui/forms";
import { toast } from "../../ui/toast";
import {
  clearPendingOrder,
  getGemProducts,
  getOrder,
  mockCompleteOrder,
  readPendingOrder,
  type GemCatalog,
  type GemProduct,
} from "./economy-api";
import {
  paymentErrorMessage,
  pollOrder,
  purchaseProduct,
} from "./payment-flow";

export function renderPaywallPage(view: HTMLElement, router: Router): void {
  let catalog: GemCatalog | null = null;
  let busyProductId: string | null = null;
  let processingOrder = false;

  const statusBanner = h("div", { class: "form-message", hidden: true, role: "status" });
  const walletCard = h("div", { class: "card wallet-card" });
  const catalogEl = h("div", { class: "product-grid" });
  const root = h(
    "section",
    { class: "page paywall-page" },
    h(
      "div",
      { class: "page-top" },
      h("a", { class: "back-link", href: "/my", "data-link": "" }, "‹ Me"),
    ),
    h("h1", { class: "page-title" }, "Gems"),
    h("p", { class: "muted" }, "Top up your gems to keep the conversations going."),
    walletCard,
    statusBanner,
    h(
      "div",
      { class: "card-row paywall-links" },
      h("a", { class: "link-btn", href: "/my/membership", "data-link": "" }, "Membership plans"),
      h("span", { class: "muted small" }, "Instant delivery · mock dev checkout when Stripe keys are absent"),
    ),
    catalogEl,
  );

  function showStatus(kind: "info" | "success" | "error", text: string) {
    statusBanner.hidden = !text;
    statusBanner.className = `form-message form-message--${kind}`;
    statusBanner.textContent = text;
  }

  function paintWallet() {
    const user = appStore.getState().user;
    replaceContent(
      walletCard,
      h(
        "div",
        { class: "wallet-balance-row" },
        h(
          "div",
          { class: "wallet-balance-main" },
          h("span", { class: "eyebrow" }, "Your balance"),
          h("strong", { class: "wallet-big" }, `◆ ${user?.redGems ?? 0}`),
          h("span", { class: "muted small" }, "gems"),
        ),
        h(
          "div",
          { class: "wallet-balance-side" },
          h("span", { class: "chip chip--tiny" }, `◆ ${user?.blueGems ?? 0} sapphires`),
          user?.membership?.tier && user.membership.tier !== "none"
            ? h("span", { class: "badge badge--ok" }, user.membership.tier)
            : h("span", { class: "badge" }, "Free"),
        ),
      ),
    );
  }

  function productCard(product: GemProduct): HTMLElement {
    const buyBtn = h(
      "button",
      {
        type: "button",
        class: "btn btn-primary btn-block",
        disabled: busyProductId !== null || processingOrder,
        onclick: () => void buy(product),
      },
      busyProductId === product.productId ? "Starting…" : `Buy ${product.priceDisplay}`,
    ) as HTMLButtonElement;
    return h(
      "div",
      { class: `gem-card${product.isBestValue ? " is-best" : ""}` },
      h(
        "div",
        { class: "gem-card-badges" },
        product.discountPercent > 0
          ? h("span", { class: "badge badge--phase" }, `-${product.discountPercent}%`)
          : null,
        product.isBestValue ? h("span", { class: "badge badge--ok" }, "Best value") : null,
      ),
      h("div", { class: "gem-visual" }, "◆"),
      h("h3", { class: "gem-title" }, product.title),
      h(
        "p",
        { class: "gem-amount" },
        `${product.baseGems.toLocaleString()} gems`,
        product.bonusGems > 0 ? h("span", { class: "gem-bonus" }, ` +${product.bonusGems} bonus`) : null,
      ),
      h("p", { class: "muted small gem-desc" }, product.description),
      h(
        "div",
        { class: "gem-price-row" },
        h("strong", null, product.priceDisplay),
        product.originalPriceCents > product.priceCents
          ? h(
              "span",
              { class: "muted small gem-original" },
              `${product.currencySymbol}${(product.originalPriceCents / 100).toFixed(2)}`,
            )
          : null,
      ),
      buyBtn,
    );
  }

  function paintCatalog() {
    if (!catalog) return;
    replaceContent(catalogEl, ...catalog.items.map(productCard));
  }

  async function buy(product: GemProduct) {
    if (busyProductId !== null || processingOrder) return;
    busyProductId = product.productId;
    showStatus("info", "");
    paintCatalog();
    try {
      const result = await purchaseProduct(
        { productId: product.productId, title: product.title, priceDisplay: product.priceDisplay },
        "/my/paywall",
      );
      if (result.status === "delivered") {
        await refreshMe();
        paintWallet();
        showStatus("success", `${product.title} added to your balance.`);
        toast("Purchase complete!", "success");
      } else if (result.status === "cancelled") {
        showStatus("info", "Purchase cancelled.");
      }
    } catch (error) {
      showStatus("error", paymentErrorMessage(error));
      toast(paymentErrorMessage(error), "error");
    } finally {
      busyProductId = null;
      paintCatalog();
    }
  }

  async function handleOrder(orderId: string, label = "Checking payment status…") {
    if (processingOrder) return;
    processingOrder = true;
    showStatus("info", label);
    paintCatalog();
    try {
      const order = await pollOrder(orderId);
      if (order.status === "delivered") {
        clearPendingOrder();
        await refreshMe();
        paintWallet();
        showStatus("success", "Payment complete! Gems added to your balance.");
        toast("Payment complete!", "success");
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
                  paintWallet();
                  showStatus("success", "Payment complete! Gems added to your balance.");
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
      paintCatalog();
    }
  }

  async function checkPendingRecovery() {
    const query = new URLSearchParams(window.location.search);
    const queryOrder = query.get("orderId");
    if (queryOrder) {
      await handleOrder(queryOrder, "Confirming your payment…");
      return;
    }
    const pending = readPendingOrder();
    if (pending) {
      try {
        const order = await getOrder(pending);
        if (order.status === "delivered") {
          clearPendingOrder();
          await refreshMe();
          paintWallet();
          showStatus("success", "Previous payment completed. Gems added.");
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
      h("h1", { class: "page-title" }, "Gems"),
      h("div", { class: "card" }, h("div", { class: "skeleton skeleton-line" })),
    ),
  );

  paintWallet();
  void (async () => {
    try {
      catalog = await getGemProducts();
      replaceContent(view, root);
      paintWallet();
      paintCatalog();
      void checkPendingRecovery();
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
