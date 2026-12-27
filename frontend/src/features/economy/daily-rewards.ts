import { h, replaceContent } from "../../core/dom";
import { appStore, applyWallet, refreshMe } from "../../app/state";
import { toast } from "../../ui/toast";
import { claimCheckin, claimDailyTask } from "./economy-api";
import { fullErrorText } from "../../ui/forms";

const TASK_LABELS: Record<string, { title: string; hint: string }> = {
  round: { title: "Chat rounds", hint: "Send messages to characters" },
  gift_open: { title: "Open a gift", hint: "Open an intimacy gift" },
  level_up: { title: "Level up intimacy", hint: "Grow closer with a character" },
  purchase: { title: "Make a purchase", hint: "Buy gems or a membership" },
};

export function createDailyRewards(): HTMLElement {
  const container = h("div", { class: "stack daily-rewards" });
  let busy = false;

  function paint() {
    const user = appStore.getState().user;
    if (!user) return;
    const checkin = user.dailyCheckin;
    const tasks = user.dailyTask;
    const checkinBtn = h(
      "button",
      {
        type: "button",
        class: "btn btn-primary btn-small",
        disabled: !checkin?.canClaim || busy,
        onclick: async () => {
          if (busy || !checkin) return;
          busy = true;
          const reward = checkin.nextReward;
          try {
            const res = await claimCheckin();
            applyWallet({ gems: res.gems, redGems: res.redGems, blueGems: res.blueGems });
            await refreshMe();
            toast(`Daily reward claimed: +${reward} sapphires`, "success");
          } catch (error) {
            toast(fullErrorText(error), "error");
          } finally {
            busy = false;
            paint();
          }
        },
      },
      checkin?.todayClaimed ? "Checked in today" : `Claim +${checkin?.nextReward ?? 0} ◆`,
    );

    const rewardCells = (checkin?.rewards ?? []).map((reward) =>
      h(
        "div",
        {
          class: `reward-cell${reward.claimed ? " is-claimed" : ""}${checkin?.nextClaimDay === reward.day && !reward.claimed ? " is-next" : ""}`,
          title: `Day ${reward.day}`,
        },
        h("span", { class: "reward-day" }, `D${reward.day}`),
        h("strong", null, String(reward.amount)),
        reward.claimed ? h("span", { class: "reward-check" }, "✓") : null,
      ),
    );

    const checkinCard = h(
      "div",
      { class: "card daily-card" },
      h(
        "div",
        { class: "card-row" },
        h("div", null, h("h2", { class: "section-title" }, "Daily check-in"), h("span", { class: "muted small" }, `Day ${checkin?.currentDay ?? 0} of 7`)),
        checkinBtn,
      ),
      h("div", { class: "reward-row" }, ...rewardCells),
      h(
        "p",
        { class: "muted small" },
        checkin?.rewardMultiplier && checkin.rewardMultiplier > 1
          ? `Membership multiplier ×${checkin.rewardMultiplier} · sapphires expire in ${checkin.blueExpireDays} days`
          : `Sapphires expire in ${checkin?.blueExpireDays ?? 30} days`,
      ),
    );

    const taskRows = (tasks?.tasks ?? []).map((task) => {
      const label = TASK_LABELS[task.metric] ?? { title: task.metric, hint: "" };
      const percent = Math.min(100, Math.round((task.progress / Math.max(1, task.target)) * 100));
      const action =
        task.status === "claim"
          ? h(
              "button",
              {
                type: "button",
                class: "btn btn-primary btn-tiny",
                disabled: busy,
                onclick: async () => {
                  if (busy) return;
                  busy = true;
                  try {
                    const res = await claimDailyTask(task.taskId);
                    await refreshMe();
                    toast(`Task reward claimed: +${res.rewardSapphire} sapphires`, "success");
                  } catch (error) {
                    toast(fullErrorText(error), "error");
                  } finally {
                    busy = false;
                    paint();
                  }
                },
              },
              "Claim",
            )
          : task.status === "finished"
            ? h("span", { class: "badge badge--ok" }, "Claimed")
            : h("span", { class: "chip chip--tiny" }, `${task.progress}/${task.target}`);
      return h(
        "div",
        { class: "task-row" },
        h(
          "div",
          { class: "task-main" },
          h("div", { class: "task-head" }, h("strong", null, label.title), h("span", { class: "muted small" }, `+${task.rewardSapphire} ◆`)),
          h("div", { class: "progress-bar progress-bar--thin" }, h("div", { class: "progress-fill", style: { width: `${percent}%` } })),
        ),
        action,
      );
    });

    const tasksCard = h(
      "div",
      { class: "card daily-card" },
      h(
        "div",
        { class: "card-row" },
        h("h2", { class: "section-title" }, "Daily tasks"),
        tasks?.redDot ? h("span", { class: "red-dot", "aria-label": "Rewards available" }) : null,
      ),
      h("div", { class: "stack stack--sm" }, ...taskRows),
    );

    replaceContent(container, checkinCard, tasksCard);
  }

  paint();
  return container;
}
