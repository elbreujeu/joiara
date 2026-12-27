import { api, ApiError } from "../api/client";
import { createStore } from "../core/store";
import type { CommonConfig, StartupStatus, UserSnapshot } from "./types";

export type BootStatus = "loading" | "ready" | "error";

export interface AppState {
  boot: BootStatus;
  bootError: string | null;
  startup: StartupStatus | null;
  config: CommonConfig | null;
  user: UserSnapshot | null;
}

export const appStore = createStore<AppState>({
  boot: "loading",
  bootError: null,
  startup: null,
  config: null,
  user: null,
});

export function isStartupGateActive(state: AppState): boolean {
  if (!state.startup) return false;
  return state.startup.blocked || state.startup.forceUpgrade;
}

/**
 * Non-HttpOnly hint cookie set alongside the HttpOnly session cookie on login
 * (Phase 1). Lets the app skip the /me probe (and a noisy 401) while signed out.
 */
export function hasSessionHint(): boolean {
  if (typeof document === "undefined") return false;
  return document.cookie
    .split(";")
    .map((part) => part.trim())
    .some((part) => part.startsWith("joiara_session_hint="));
}

export async function bootApp(): Promise<void> {
  appStore.setState({ boot: "loading", bootError: null });

  try {
    const [startup, config] = await Promise.all([
      api.get<StartupStatus>("/startup"),
      api.get<CommonConfig>("/config"),
    ]);

    let user: UserSnapshot | null = null;
    if (hasSessionHint()) {
      try {
        user = await api.get<UserSnapshot>("/me");
      } catch (error) {
        if (error instanceof ApiError && error.isUnauthorized) {
          user = null;
        } else {
          throw error;
        }
      }
    }

    appStore.setState({
      boot: "ready",
      bootError: null,
      startup,
      config,
      user,
    });
  } catch (error) {
    const message =
      error instanceof ApiError
        ? error.message
        : error instanceof Error
          ? error.message
          : "Unknown error";
    appStore.setState({ boot: "error", bootError: message });
  }
}
