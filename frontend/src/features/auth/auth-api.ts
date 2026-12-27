import { api } from "../../api/client";
import type {
  LoginResponse,
  RequestCodeResponse,
  UserSnapshot,
} from "../../app/types";

export type OtpPurpose = "login" | "signup" | "password_reset";

export function requestEmailCode(email: string, purpose: OtpPurpose) {
  return api.post<RequestCodeResponse>("/auth/email/request-code", { email, purpose });
}

export function loginWithEmailCode(email: string, code: string, invitationCode?: string) {
  return api.post<LoginResponse>("/auth/email/login", {
    email,
    code,
    ...(invitationCode ? { invitationCode } : {}),
  });
}

export function registerWithPassword(
  email: string,
  code: string,
  password: string,
  invitationCode?: string,
) {
  return api.post<LoginResponse>("/auth/password/register", {
    email,
    code,
    password,
    ...(invitationCode ? { invitationCode } : {}),
  });
}

export function loginWithPassword(email: string, password: string) {
  return api.post<LoginResponse>("/auth/password/login", { email, password });
}

export function requestPasswordReset(email: string) {
  return api.post<RequestCodeResponse>("/auth/password/forgot", { email });
}

export function resetPassword(email: string, code: string, newPassword: string) {
  return api.post<{ success: boolean }>("/auth/password/reset", {
    email,
    code,
    newPassword,
  });
}

export function changePassword(currentPassword: string | null, newPassword: string) {
  return api.post<{ success: boolean }>("/auth/password/change", {
    ...(currentPassword ? { currentPassword } : {}),
    newPassword,
  });
}

export interface ProfilePatch {
  name?: string;
  gender?: string;
  age?: string;
  introduction?: string;
  avatarUrl?: string;
  language?: string;
  invitationCode?: string;
  completeProfileSetup?: boolean;
}

export function updateProfile(patch: ProfilePatch) {
  return api.patch<UserSnapshot>("/me", patch);
}

export function uploadAvatar(file: File) {
  const form = new FormData();
  form.append("file", file, file.name || "avatar.jpg");
  return api.post<{ imageUrl: string }>("/me/avatar", undefined, {
    body: form,
  });
}

export function deleteAccount() {
  return api.post<{ deleted: boolean }>("/me/delete", { confirm: true });
}

export function oauthStartUrl(provider: "google" | "apple"): string {
  return `/api/v1/auth/oauth/${provider}/start`;
}

const DEV_OTP_KEY = "joiara.devOtp";

export function storeDevOtp(info: { email: string; purpose: OtpPurpose; code: string }): void {
  try {
    sessionStorage.setItem(DEV_OTP_KEY, JSON.stringify(info));
  } catch {
    // ignore
  }
}

export function readDevOtp(email: string, purpose: OtpPurpose): string | null {
  try {
    const raw = sessionStorage.getItem(DEV_OTP_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { email?: string; purpose?: string; code?: string };
    if (
      parsed.email?.toLowerCase() === email.toLowerCase() &&
      parsed.purpose === purpose &&
      typeof parsed.code === "string"
    ) {
      return parsed.code;
    }
  } catch {
    // ignore
  }
  return null;
}
