import { h, icon, replaceContent } from "../core/dom";
import { t } from "../core/i18n";

export type Tab = "home" | "chat" | "me";

export interface Shell {
  element: HTMLElement;
  main: HTMLElement;
  setActiveTab(tab: Tab | null): void;
}

const NAV_ITEMS: Array<{
  tab: Tab;
  href: string;
  labelKey: string;
  iconPath: string;
}> = [
  {
    tab: "home",
    href: "/home",
    labelKey: "nav.home",
    iconPath: "M3 10.5 12 3l9 7.5V21a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z",
  },
  {
    tab: "chat",
    href: "/chat",
    labelKey: "nav.chats",
    iconPath:
      "M21 12a8.5 8.5 0 0 1-8.5 8.5c-1.4 0-2.7-.3-3.9-.9L3 21l1.4-5.1A8.5 8.5 0 1 1 21 12z",
  },
  {
    tab: "me",
    href: "/my",
    labelKey: "nav.me",
    iconPath: "M20 21a8 8 0 0 0-16 0M12 13a5 5 0 1 0 0-10 5 5 0 0 0 0 10z",
  },
];

export function createShell(mount: HTMLElement): Shell {
  const header = h(
    "header",
    { class: "app-header" },
    h(
      "div",
      { class: "brand" },
      h("span", { class: "brand-orb brand-orb--small" }, "j"),
      h("span", { class: "brand-word" }, t("app.name")),
      h("span", { class: "badge badge--phase" }, t("common.phase")),
    ),
    h("span", { class: "header-spark", "aria-hidden": "true" }, "✦"),
  );

  const main = h("main", { class: "app-main", id: "main" });

  const navItems = NAV_ITEMS.map((item) => {
    const link = h(
      "a",
      {
        class: "nav-item",
        href: item.href,
        "data-link": "",
        "data-tab": item.tab,
      },
      icon(item.iconPath),
      h("span", { class: "nav-label" }, t(item.labelKey)),
    );
    return link;
  });
  const nav = h("nav", { class: "bottom-nav", "aria-label": "Main" }, ...navItems);

  const shellEl = h(
    "div",
    { class: "app-shell" },
    header,
    main,
    nav,
  );

  replaceContent(mount, shellEl);

  function setActiveTab(tab: Tab | null): void {
    nav.hidden = tab === null;
    for (const item of navItems) {
      const active = item.dataset.tab === tab;
      item.classList.toggle("is-active", active);
      if (active) item.setAttribute("aria-current", "page");
      else item.removeAttribute("aria-current");
    }
  }

  return { element: shellEl, main, setActiveTab };
}
