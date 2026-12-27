const PREFIX = "joiara.";

function storageAvailable(): boolean {
  try {
    return typeof localStorage !== "undefined";
  } catch {
    return false;
  }
}

export function getItem(key: string): string | null {
  if (!storageAvailable()) return null;
  try {
    return localStorage.getItem(PREFIX + key);
  } catch {
    return null;
  }
}

export function setItem(key: string, value: string): void {
  if (!storageAvailable()) return;
  try {
    localStorage.setItem(PREFIX + key, value);
  } catch {
    // Storage may be full or blocked; non-fatal.
  }
}

export function removeItem(key: string): void {
  if (!storageAvailable()) return;
  try {
    localStorage.removeItem(PREFIX + key);
  } catch {
    // ignore
  }
}

export function getJson<T>(key: string, fallback: T): T {
  const raw = getItem(key);
  if (!raw) return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

export function setJson(key: string, value: unknown): void {
  try {
    setItem(key, JSON.stringify(value));
  } catch {
    // ignore
  }
}

export function randomHex(byteLength: number): string {
  const bytes = new Uint8Array(byteLength);
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < byteLength; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function getClientCuid(): string {
  const existing = getItem("clientCuid");
  if (existing && /^[0-9a-f]{32}$/.test(existing)) return existing;
  const created = randomHex(16);
  setItem("clientCuid", created);
  return created;
}
