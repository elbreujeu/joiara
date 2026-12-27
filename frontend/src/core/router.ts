export type RouteParams = Record<string, string>;

export interface RouteContext {
  path: string;
  params: RouteParams;
  query: URLSearchParams;
}

export type RouteHandler = (ctx: RouteContext) => void | Promise<void>;

function normalizePathname(pathname: string): string {
  if (!pathname) return "/";
  let out = pathname;
  if (!out.startsWith("/")) out = "/" + out;
  if (out.length > 1 && out.endsWith("/")) out = out.slice(0, -1);
  return out;
}

export function matchPath(pattern: string, pathname: string): RouteParams | null {
  const pat = normalizePathname(pattern);
  const path = normalizePathname(pathname);

  const patParts = pat === "/" ? [] : pat.slice(1).split("/");
  const pathParts = path === "/" ? [] : path.slice(1).split("/");
  const params: RouteParams = {};

  for (let i = 0; i < patParts.length; i += 1) {
    const part = patParts[i];
    if (part === "*") {
      params["*"] = pathParts.slice(i).map(decodeURIComponent).join("/");
      return params;
    }
    const value = pathParts[i];
    if (value === undefined) return null;
    if (part.startsWith(":")) {
      const key = part.slice(1);
      if (!key) return null;
      try {
        params[key] = decodeURIComponent(value);
      } catch {
        return null;
      }
    } else if (part !== value) {
      return null;
    }
  }

  if (pathParts.length !== patParts.length) return null;
  return params;
}

export function parseQuery(search: string): URLSearchParams {
  return new URLSearchParams(search.startsWith("?") ? search.slice(1) : search);
}

interface Route {
  pattern: string;
  handler: RouteHandler;
}

export interface NavigateOptions {
  replace?: boolean;
}

export class Router {
  private routes: Route[] = [];
  private notFoundHandler: RouteHandler | null = null;
  private onNavigate: ((path: string) => void) | null = null;
  private started = false;
  private readonly clickListener = (event: MouseEvent) => this.handleClick(event);
  private readonly popstateListener = () => {
    void this.resolve();
  };

  add(pattern: string, handler: RouteHandler): void {
    this.routes.push({ pattern, handler });
  }

  setNotFound(handler: RouteHandler): void {
    this.notFoundHandler = handler;
  }

  setOnNavigate(handler: (path: string) => void): void {
    this.onNavigate = handler;
  }

  navigate(path: string, options: NavigateOptions = {}): void {
    const url = new URL(path, window.location.origin);
    const target = url.pathname + url.search;
    if (options.replace) {
      window.history.replaceState(null, "", target);
    } else {
      window.history.pushState(null, "", target);
    }
    void this.resolve();
  }

  async resolve(): Promise<void> {
    const path = normalizePathname(window.location.pathname);
    const search = window.location.search;
    const query = parseQuery(search);
    this.onNavigate?.(path);

    for (const route of this.routes) {
      const params = matchPath(route.pattern, path);
      if (params) {
        await route.handler({ path, params, query });
        return;
      }
    }
    if (this.notFoundHandler) {
      await this.notFoundHandler({ path, params: {}, query });
    }
  }

  start(): void {
    if (this.started) return;
    this.started = true;
    document.addEventListener("click", this.clickListener);
    window.addEventListener("popstate", this.popstateListener);
    void this.resolve();
  }

  stop(): void {
    if (!this.started) return;
    this.started = false;
    document.removeEventListener("click", this.clickListener);
    window.removeEventListener("popstate", this.popstateListener);
  }

  private handleClick(event: MouseEvent): void {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const target = event.target as Element | null;
    const anchor = target?.closest?.("a[data-link]") as HTMLAnchorElement | null;
    if (!anchor) return;
    if (anchor.target && anchor.target !== "_self") return;
    if (anchor.hasAttribute("download")) return;
    const href = anchor.getAttribute("href");
    if (!href || href.startsWith("http://") || href.startsWith("https://") || href.startsWith("mailto:")) return;
    event.preventDefault();
    this.navigate(href);
  }
}
