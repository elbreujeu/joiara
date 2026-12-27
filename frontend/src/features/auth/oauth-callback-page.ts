import type { Router } from "../../core/router";
import { h, replaceContent } from "../../core/dom";
import { refreshMe } from "../../app/state";
import { toast } from "../../ui/toast";

export function renderOAuthCallbackPage(view: HTMLElement, router: Router): void {
  replaceContent(
    view,
    h(
      "section",
      { class: "page gate-page" },
      h("div", { class: "brand-orb brand-orb--pulse" }, "j"),
      h("h1", { class: "gate-title" }, "Completing sign-in…"),
      h("p", { class: "muted" }, "One moment while we set up your session."),
    ),
  );

  const params = new URLSearchParams(window.location.search);
  const status = params.get("status");
  if (status !== "success") {
    const error = params.get("oauth_error") ?? "oauth_failed";
    router.navigate(`/login?oauth_error=${encodeURIComponent(error)}`, { replace: true });
    return;
  }

  void refreshMe()
    .then((user) => {
      if (!user) {
        router.navigate("/login?oauth_error=oauth_failed", { replace: true });
        return;
      }
      toast("Signed in.", "success");
      router.navigate(user.profileSetupRequired ? "/setup-profile" : "/home", {
        replace: true,
      });
    })
    .catch(() => {
      router.navigate("/login?oauth_error=oauth_failed", { replace: true });
    });
}
