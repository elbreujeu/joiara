import { h, replaceContent } from "../../core/dom";
import { applyWallet, refreshMe } from "../../app/state";
import { fullErrorText, setButtonBusy, textInput } from "../../ui/forms";
import { toast } from "../../ui/toast";
import {
  getInvitationDetail,
  redeemInvitation,
  type InvitationDetail,
} from "./engagement-api";

export function createInvitationCard(): HTMLElement {
  const container = h("div", { class: "card invitation-card" });
  let busy = false;

  async function load() {
    replaceContent(
      container,
      h("div", { class: "card-row" }, h("strong", null, "Invite friends"), h("span", { class: "muted small" }, "Loading…")),
    );
    try {
      const detail = await getInvitationDetail();
      render(detail);
    } catch (error) {
      replaceContent(
        container,
        h("div", { class: "card-row" }, h("strong", null, "Invite friends"), h("span", { class: "muted small" }, fullErrorText(error))),
      );
    }
  }

  function render(detail: InvitationDetail) {
    const code = detail.inviteCard.invitationCode;
    const copyBtn = h(
      "button",
      {
        type: "button",
        class: "btn btn-ghost btn-small",
        onclick: async () => {
          try {
            await navigator.clipboard.writeText(code);
            toast("Invitation code copied!", "success");
          } catch {
            toast(`Your code: ${code}`, "info");
          }
        },
      },
      "Copy code",
    );

    const redeemInput = textInput({
      maxlength: "6",
      placeholder: "Enter a 6-character code",
      autocomplete: "off",
      class: "input input--code input--code-small",
      style: "text-transform: uppercase;",
    }) as HTMLInputElement;
    const redeemBtn = h(
      "button",
      { type: "button", class: "btn btn-primary btn-small" },
      "Redeem",
    ) as HTMLButtonElement;
    redeemBtn.addEventListener("click", async () => {
      if (busy) return;
      const value = redeemInput.value.trim().toUpperCase();
      if (!/^[A-Z0-9]{6}$/.test(value)) {
        toast("Enter a valid 6-character invitation code.", "error");
        return;
      }
      busy = true;
      setButtonBusy(redeemBtn, true, "Redeeming…", "Redeem");
      try {
        const result = await redeemInvitation(value);
        applyWallet({ gems: result.redGemsBalanceAfter, redGems: result.redGemsBalanceAfter });
        await refreshMe();
        toast(`Invitation redeemed: +${result.receivedGems} gems!`, "success");
        await load();
      } catch (error) {
        toast(fullErrorText(error), "error");
        setButtonBusy(redeemBtn, false, "Redeeming…", "Redeem");
      } finally {
        busy = false;
      }
    });

    const redeemSection = detail.redeemedInvitationCode
      ? h(
          "div",
          { class: "invite-redeemed" },
          h("span", { class: "badge badge--ok" }, "Redeemed"),
          h("span", { class: "muted small" }, `Code ${detail.redeemedInvitationCode} · +${detail.redeemCard.rewardGems} gems received`),
        )
      : h(
          "div",
          { class: "redeem-row" },
          redeemInput,
          redeemBtn,
        );

    replaceContent(
      container,
      h(
        "div",
        { class: "card-row" },
        h("div", null, h("h2", { class: "section-title" }, "Invite friends"), h("span", { class: "muted small" }, `Earn ${detail.inviteCard.inviterRewardGems} gems per friend`)),
        h("span", { class: "badge" }, `${detail.inviteCard.todayRewardedCount}/${detail.inviteCard.todayRewardLimit} today`),
      ),
      h(
        "div",
        { class: "invite-code-row" },
        h("span", { class: "invite-code" }, code),
        copyBtn,
      ),
      h("p", { class: "muted small" }, "Share your code. When a friend redeems it, you both get gems."),
      redeemSection,
    );
  }

  void load();
  return container;
}
