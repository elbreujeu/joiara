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

export interface UserFreeEntitlements {
  inspirationFreeRemaining: number;
  inspirationFreeTotal: number;
  innerThoughtFreeRemaining: number;
  innerThoughtFreeTotal: number;
  memoryReelFreeRemaining: number;
  memoryReelFreeTotal: number;
  regenerateFreeRemaining: number;
  regenerateFreeTotal: number;
}

export interface UserMembershipSnapshot {
  tier: "none" | "plus" | "ultra" | "expired";
  provider: string;
  billingCycle: string;
  lastTier: string;
  lastBillingCycle: string;
  expireTime: number;
  autoRenew: boolean;
  pendingChange: unknown;
}

export interface UserPushPreferences {
  productUpdates: boolean;
  eventsPromotions: boolean;
  announcements: boolean;
}

export interface DailyCheckinReward {
  day: number;
  amount: number;
  claimed: boolean;
}

export interface DailyCheckinState {
  todayClaimed: boolean;
  canClaim: boolean;
  currentDay: number;
  nextClaimDay: number;
  autoShow: boolean;
  nextReward: number;
  rewardMultiplier: number;
  blueExpireDays: number;
  serverUtcDay: string;
  rewards: DailyCheckinReward[];
}

export interface DailyTaskItem {
  taskId: string;
  metric: string;
  progress: number;
  target: number;
  rewardSapphire: number;
  status: string;
  jumpTarget: string;
}

export interface DailyTaskState {
  redDot: boolean;
  tasks: DailyTaskItem[];
}

export interface UserSnapshot {
  uid: number;
  name: string;
  avatar: string;
  gender: string;
  age: string;
  introduction: string;
  language: string;
  loginProvider: string;
  email: string;
  profileSetupRequired: boolean;
  gems: number;
  redGems: number;
  blueGems: number;
  dailyCheckin: DailyCheckinState | null;
  dailyTask: DailyTaskState | null;
  freeAsset: number;
  freeEntitlements: UserFreeEntitlements;
  firstPurchaseOfferCountdownSeconds: number;
  membership: UserMembershipSnapshot;
  pushPreferences: UserPushPreferences;
  deleted: boolean;
  role: string;
  hasPassword: boolean;
  createdAt: string;
}

export interface LoginResponse {
  user: UserSnapshot;
  isNewUser: boolean;
}

export interface RequestCodeResponse {
  success: boolean;
  devCode?: string;
}
