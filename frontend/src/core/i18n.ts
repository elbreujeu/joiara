const en: Record<string, string> = {
  "app.name": "joiara",
  "app.tagline": "Stories that feel alive.",
  "nav.home": "Home",
  "nav.chats": "Chats",
  "nav.me": "Me",
  "boot.loading": "Waking joiara…",
  "boot.error": "Could not reach the server.",
  "boot.retry": "Try again",
  "startup.blocked.title": "joiara is taking a short break",
  "startup.blocked.fallback": "Please check back a little later.",
  "startup.upgrade.title": "An update is required",
  "startup.upgrade.fallback": "Please update the app to continue.",
  "login.title": "Welcome to joiara",
  "login.subtitle": "Sign in to start chatting.",
  "login.phase0":
    "Authentication arrives in Phase 1: email one-time codes, email + password, and Google / Apple web sign-in.",
  "login.preview": "Preview app shell",
  "home.title": "Home",
  "home.greeting": "Welcome",
  "home.phase0": "Phase 0 foundations are running. The character feed, search and creation arrive in Phase 2.",
  "home.configLoaded": "Remote config loaded",
  "home.chatModes": "Chat modes",
  "home.tags": "Tags",
  "chat.title": "Chats",
  "chat.phase0": "Your conversations will live here. Chat arrives in Phase 3.",
  "me.title": "Me",
  "me.signedOut": "Not signed in",
  "me.signedOutHint": "Signed-in profile, wallet and settings arrive in Phase 1.",
  "me.settings": "Settings",
  "me.language": "Language",
  "me.theme": "Theme",
  "me.themeValue": "Midnight ember",
  "me.version": "Version",
  "settings.title": "Settings",
  "settings.phase0": "Account, notifications and feedback settings arrive in later phases.",
  "settings.back": "Back",
  "notFound.title": "Page not found",
  "notFound.home": "Go home",
  "common.phase": "Phase 0",
};

export function t(key: string, params?: Record<string, string | number>): string {
  let text = en[key] ?? key;
  if (params) {
    for (const [name, value] of Object.entries(params)) {
      text = text.replaceAll(`{${name}}`, String(value));
    }
  }
  return text;
}
