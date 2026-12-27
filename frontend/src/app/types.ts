export interface StartupStatus {
  blocked: boolean;
  blockReason: string;
  forceUpgrade: boolean;
  forceUpgradeReason: string;
  supportedLanguages: string[];
}

export interface ChatModePrice {
  gems: number;
  unit: string;
  display: string;
}

export interface ChatMode {
  key: string;
  title: string;
  subtitle: string;
  iconUrl: string;
  price: ChatModePrice;
  memoryFeeRate: number;
  replyLength: { min: number; max: number; unit: string; display: string };
  sort: number;
}

export interface CommonConfig {
  tags: string[];
  chatModes: ChatMode[];
  membershipBenefits: Record<string, Record<string, unknown>>;
  innerThoughtCostGems?: number;
  inspirationGenerateCostGems?: number;
  memoryReelGenerateCostGems?: number;
  trackSwitchInfo?: { mainSwitch: boolean; purchase: boolean };
  auth?: { password: boolean; oauthProviders: string[] };
}

/** Placeholder shape; full AuthUser snapshot lands in Phase 1. */
export interface UserSnapshot {
  uid: number;
  name: string;
  email: string;
  avatar: string;
  language: string;
  profileSetupRequired: boolean;
  redGems: number;
  blueGems: number;
}

export interface ApiAuthState {
  user: UserSnapshot | null;
}
