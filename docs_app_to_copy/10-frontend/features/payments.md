# Feature Deep-Dive — Wallet, Paywall (Gem Packs) & Membership Subscriptions

Scope: `features/wallet`, `features/paywall`, `features/membership`, `core/payment/store_purchase_gate.dart`, payment bootstrap widgets.

Sources: `features/wallet/**`, `features/paywall/**`, `features/membership/**`, `core/payment/**`, `bootstrap/app.dart`. `[code]` unless tagged otherwise.

---

## 1. Wallet (`features/wallet`)

- No datasource of its own: wallet state is projected from `AuthUser` (`gems`/`redGems`/`blueGems`) and refreshed via auth user detail and feature responses.
- `WalletState` tracks red-gem status (`WalletRedGemsStatus`: `loading`, `ready`, `refreshing`, `unavailable`) and gem source (`WalletGemsSource`: `userDetail`, `dailyCheckinClaim`, `chatStream`, `chatGrant`, plus additional source variants `[unknown]`).
- `WalletNotifier` methods `[code]`: `seedFromUserDetail(user)`, `refreshFromUserDetail(user)`, `setAvailableGemBalances(...)` / `setAvailableGems(...)`, `beginUserDetailRefresh()`, `markUserDetailRefreshFailed()`, `clear()` (on logout/user-scoped cleanup).
- Updates flow: auth `_acceptUser` seeds/refreshes from `AuthUser`; daily check-in claim returns `gems/redGems/blueGems`; chat stream `gems` and grant actions update wallet; paywall/membership purchases refresh `AuthUser`/wallet after delivery.

---

## 2. Paywall / gem packs (`features/paywall`)

### 2.1 Models

**`PaymentProductCatalog`** `[code]`: `{items: GemsProduct[], discountPercent}`.

**`GemsProduct`** (wire fields read by `_$GemsProductFromJson`):

| Field | Notes |
|---|---|
| `productId` | backend product id |
| `platformProductId` | store product id (Play/App Store); required for store purchase (`storeProductId` getter throws `"Payment product <id> is missing platformProductId."`) |
| `name`, `provider`, `countryCode`, `imageUrl`, `title`, `description` | strings |
| `price`, `priceUsd`, `currency`, `currencySymbol`, `currencyType`, `priceMicro`, `originalPriceMicro`, `priceAmount` | display/price fields (string/numeric as returned; client parses leniently) |
| `bonusGems`, `baseGems` (alias `gemsAmount`), `firstPurchaseBonusGems`, `firstPurchaseBonusRate`, `discountPercent` | numbers/strings |
| `isFirstPurchaseOffer`, `isBestValue` (alias `bestValue`) | booleans |
| `sort` | int ordering |
| `thirdPartyOption` | `ThirdPartyPaymentOption?` for Stripe web payment |

**`ThirdPartyPaymentOption`**: `source` (must be `"app_third"` for Stripe checkout via `isUsableForStripeCheckout`), `productId`, `countryCode`, `currency`, `currencySymbol`, `currencyType`, `price`, `priceMicro`, `bonusGems`, `bonusPercent`.

**IAP API models** (`payment_iap_api.dart`):

| Model | Fields |
|---|---|
| `PaymentOrderCreateRequest` | `productId`, `clientRequestId`, `countryCode` |
| `PaymentOrder` | `productId`, `iapId`, `platformProductId`, `payInfo{obfuscatedAccountId, obfuscatedProfileId}`, `orderId`, `payChannel`, `createTime` |
| `GooglePaymentVerificationRequest` | `orderId`, `productId`, `purchaseToken`, `packageName`, `googleOrderId` |
| `ApplePaymentVerificationRequest` | `orderId`, `receipt`, `payload`, `transactionId` |
| `PaymentVerification` | `orderId`, `productId`, `orderStatus`, `status`, `deliverStatus`; helpers `isDelivered` (`delivered`), `isTerminalRejected` (`failed\|closed\|refunded`) |
| `PaymentOrderStatus` | `orderStatus`, `status`; helpers `isProcessing` (`pending\|paid_pending_delivery\|delivering`), `isDelivered` (`delivered`), `isTerminalRejected` (`failed\|closed\|refunded`) |

**Web payment models** (`third_party_payment.dart`):

| Model | Fields |
|---|---|
| `WebPaymentOrderRequest` | `source: "app_third"`, `appType: "wap"`, `os: "web"`, `productId`, `clientRequestId`, `returnUrl`, `failUrl`, `countryCode` |
| `WebPaymentOrder` | `orderId`, `productId`, `checkOutUrl` (https required), `status`, `orderStatus`, `payChannel`, `currencyType`, `payPriceMicro`, `createTime` |
| `WebPaymentOrderStatus` | `status`, `orderStatus` (states: `pending`, `paid_pending_delivery`, `delivering`, `delivered`, `refunded`, `failed`, `closed`) |
| `StripeWebPaymentLinkConfig` | accepted checkout origins: `https://link.whispy.ai` with path `/jump` (plus Stripe checkout links); `parseStripeReturnUri` extracts `orderId` from return/deep links (routes `success`/`fail`, path `/jump`, payment key). |

### 2.2 State and flow (`PaywallNotifier` / `PaywallState`)

`PaywallState` fields `[code]`: `visible`, `isLoading`, `products`, `discountPercent`, `firstPurchaseOfferCountdownSeconds`, `purchaseInProgress`, `purchaseStage` (`PaymentPurchaseStage`), `pollingOrderId`, `errorCode`, `errorMessage`. Enums:
- `PaywallPaymentRoute`: `iap`, `chooseMethod`.
- `PaymentPurchaseStage`: `idle`, `loading`, `creatingOrder`, `waitingStore`, `verifyingReceipt`, `pollingDelivery`, `delivered`, `processingTimeout`, `failed`, `cancelled`.

Notifier public methods `[code]`: `load()`, `purchase(...)`, `resolvePaymentRoute(...)`, `recordShopIapCreateOrder(...)`, `dispose()`. Internal helpers: `_applyCorePaymentResult`, `_coreFailureCode` (`store_purchase_failed`, `verify_failed`, `purchase_failed`), `_coreProcessingCode` (`delivery_processing`), `_createPaymentKit`, `_createPaymentFlowContext`.

Flow:
1. `load()` fetches catalog `GET /api/payment/products?countryCode=<storefront>` via `PaymentRepositoryImpl` → `PaymentProductCatalog.fromJson`; merges `discountPercent` and server `firstPurchaseOfferCountdownSeconds` (from auth user) into state; failure code `load_failed`.
2. User selects a product. `resolvePaymentRoute` decides:
   - **IAP route** (`iap`): create order `POST /api/payment/order/create` → `PaymentOrder`; launch Play Billing/StoreKit using `platformProductId`, passing `payInfo.obfuscatedAccountId` / `obfuscatedProfileId` as obfuscated IDs; wait store purchase result; verify receipt via `POST /api/payment/google/receipt/verify` or `/apple/receipt/verify` (request fields above, plus `orderId`); poll `GET /api/payment/order/status?orderId=` if processing (`pending|paid_pending_delivery|delivering`) until delivered/failed/timeout; on delivered refresh user/wallet and show success.
   - **Web / third-party route** (`chooseMethod`): if product has usable `thirdPartyOption` (`source == "app_third"`), `POST /api/web/payment/order/create` with `returnUrl`/`failUrl`; open `checkOutUrl` via `CoreStripeCheckoutLauncher` (https only); handle return deep link (Stripe return URI with `orderId`, route success/fail); poll `GET /api/web/payment/order/status?orderId=<id>&os=web` until delivered/failed/timeout; refresh user.
3. `Purchase` stages drive UI blocking overlay (`_PurchaseBlockingOverlay`) and analytics: creatingOrder → waitingStore → verifyingReceipt → pollingDelivery → delivered/failed/cancelled/processingTimeout. Debounce key `paywall-buy-<productId>` prevents double taps. Error codes include `purchase_failed`, `purchase_cancelled`, `store_purchase_unmatched_order`, `same_product_pending`, `delivery_processing`, `stripe_status_unresolved`.
4. **Pending recovery:** `PaymentPendingRecoveryBootstrap` (root wrapper) persists detached purchase keys (`transaction:<id>`, `order:<id>`) and retries verification/status polling on app start; `PaywallIapPaymentDelegate.resolveRecoveryOrder` reconstructs order context from metadata (idempotencyKey, payChannel, apple/google identifiers, obfuscatedProfileId, countryCode) to recover interrupted purchases. `PaywallIapPaymentDelegate` aborts if payment owner changed (`payment_owner_changed`, `"Payment owner changed before verification."`).
5. Google token missing → `"Google purchase token is missing."`; Apple missing receipt/payload → `"Apple receipt or payload is missing."`.

Payment method picker (`payment_method_picker.dart`) shows Google/card options based on product/platform (`PaymentMethodChoice`), with prices and gem amounts; UI strings reference Play/card assets.

---

## 3. Membership subscriptions (`features/membership`)

### 3.1 Models

**`MembershipProductCatalog`** `[code]`: `{items: MembershipProduct[]}`. Query for `/api/payment/subscription/products`: `bundleId`, `countryCode` (`_catalogQuery`).
**`MembershipProduct`** fields: `productType` (e.g. `app_subscription`), `os` (`ios` | `android`), `platformBasePlanId`, `productId`, `platformProductId`, `name`, `bundleId`, `countryCode`, `currency`, `currencySymbol`, `currencyType`, `price`, `priceUsd`, `priceMicro`, `originalPriceMicro`, `membershipPlan` (`plus`|`ultra`), `billingCycle` (`monthly`|`yearly`), `monthlyGemAmount`. Client maps store product + base plan to exactly one backend product (`MembershipProductRegistry.productByStoreReference`, `MembershipProductCatalog.productFor` throws `"Membership product combination is unavailable."`).

**Subscription API models** (`membership_subscription_api.dart`):

| Model | Fields |
|---|---|
| `MembershipOperationRequest` | `productId`, `countryCode`, `bundleId`, `clientRequestId` |
| `MembershipPurchaseOperation` | `statusCheckMode` (`order` \| `none`), `orderId`, `productId`, `platformProductId`, `iapId`, `payInfo`, `payChannel` (`apple` \| `google`), `createTime` |
| `MembershipChangeOperation` | `statusCheckMode`, `orderId`, `changeRequestId`, `changeType` (`tierUpgrade` \| `tierDowngrade` \| `cycleChange`), `effectivePolicy` (`immediate` \| `nextRenewal`), `pendingEffectiveTime`, `currentPlan`, `currentBillingCycle`, `targetPlan`, `targetBillingCycle`, `payChannel`, `payInfo` |
| `MembershipPayInfo` | `platformProductId`, `appAccountToken`, `obfuscatedAccountId`, `obfuscatedProfileId`, `replacementMode` (`chargeFullPrice` \| `deferred` \| `withoutProration`) |
| `GoogleMembershipVerificationRequest` | `purchaseToken` (note: client also tolerates alias key `"purchase token"`), `packageName`, `googleOrderId`, `obfuscatedAccountId`, `obfuscatedProfileId`, `productId` |
| `AppleMembershipVerificationRequest` | `receipt`, `payload`, `transactionId` |
| `MembershipVerificationReference` | `orderId`, `changeRequestId` (may be included alongside verification request for change operations) |
| `MembershipVerification` | `accepted`, `orderId`, `changeRequestId`, `status` |
| Order status response | `orderStatus` string; `MembershipOrderStatus` wire values: `pending`, `paidPendingDelivery`, `delivering`, `delivered`, `refunded`, `failed`, `closed` (`_enumToString` shows Dart names; `_parseWireEnum` accepts likely snake_case wire equivalents `paid_pending_delivery` etc. — confirm wire casing in Batch 5 follow-up if needed) |

### 3.2 State & flow (`MembershipNotifier` / `MembershipState`)

`MembershipState` fields `[code]`: `action`, `clearError`, `clearRestoreResult`, `clearResult`, `errorCode`, `flowStage`, `loadStatus`, `membership` (`UserMembershipSnapshot?`), `restoreResult`, `resultStatus`, `selection` (`MembershipSelection{plan, billingCycle, product}`).
Enums: `MembershipFlowStage` (`idle`, `creatingOperation`, `submitted`, `refreshingMembership`, `restoring`, `processing`, `failed`); `MembershipLoadStatus` (`initial`, `loading`, `ready`, `error`); `MembershipAction` (`subscribe`, `renew`, `upgrade`, `downgrade`, `cycleChange`, `current`, `pending`, `unavailable`).

Notifier public methods: `load()`, `select(...)`, `performPrimaryAction()`, `restore()`. Internal: `_applyPaymentResult`, `_refreshAuthoritativeMembership` (reads refreshed `AuthUser.membership`; failure `membership_refresh_failed`, records `resultStatus`), `_changeRequest`, `_productCycle` (web weekly subscriptions have no App product).

Flow:
1. **Load:** fetch membership products (`/api/payment/subscription/products` with bundleId/countryCode), read current `AuthUser.membership`; compute `MembershipActionPolicy` for selected plan/cycle (default selection or throw `"Membership default selection is unavailable."`).
2. **Subscribe / renew / upgrade / downgrade / cycle change:**
   - Purchase new subscription: `POST /api/membership/order/create` body `MembershipOperationRequest` → `MembershipPurchaseOperation` (provides `payInfo`, `orderId`, `platformProductId`, etc.).
   - Change existing plan/cycle: `POST /api/membership/change` body `MembershipOperationRequest` → `MembershipChangeOperation` (`changeType`, `effectivePolicy`, `pendingEffectiveTime`, `changeRequestId`, ...).
   - Launch Play Billing / StoreKit using returned `payInfo` (`platformProductId`, `appAccountToken`, `obfuscatedAccountId`, `obfuscatedProfileId`, `replacementMode`). Google purchase token must exist else `"Google subscription purchase token is missing."`.
   - Submit verification `POST /api/payment/google/receipt/verify` / `/api/payment/apple/receipt/verify` (membership body shapes) alongside `MembershipVerificationReference {orderId?, changeRequestId?}`; verify `MembershipVerification {accepted, orderId, changeRequestId, status}`; poll order status (`/api/payment/order/status?orderId=` → `orderStatus`) as required by `statusCheckMode` (`order` or `none`).
   - On success refresh authoritative membership from `GET /api/user/detail` (`_refreshAuthoritativeMembership`) and update state/wallet; failure codes: `membership_operation_failed`, `membership_subscription_provider_mismatch` (provider via web/Stripe cannot be managed as App subscription), `membership_restore_failed`, `membership_refresh_failed`.
3. **Restore:** `restore()` queries store purchases (in_app_purchase) and re-verifies receipts; failures recorded in `restoreResult` / `membership_restore_failed`.
4. **Subscription runtime:** `MembershipSubscriptionRuntime` + `MembershipSubscriptionPaymentDelegate` own long-lived purchase-stream listening and owner checks (`payment_owner_changed`, `"Membership payment owner changed."`, `_ensureNotDisposed`, `"Membership subscription runtime has no authenticated owner."`); entitlement states: `active|delivered|failed|refunded|closed|expired`. Bootstrapped globally via `MembershipSubscriptionRuntimeBootstrap`.
5. **Web/Stripe memberships:** weekly web subscriptions have no App product (`Web weekly subscriptions have no App product.`); provider mismatch is flagged when current membership provider is web/Stripe and user tries App action (`membership_subscription_provider_mismatch`).

---

## 4. API contracts

| Method | Path | Request | Response `data` |
|---|---|---|---|
| GET | `/api/payment/products` | query `countryCode` (storefront) | `PaymentProductCatalog`: `{items, discountPercent}`; item `GemsProduct` as §2.1 |
| GET | `/api/payment/subscription/products` | query `bundleId`, `countryCode` | `{items: MembershipProduct[]}` |
| POST | `/api/payment/order/create` | `{productId, clientRequestId, countryCode}` | `PaymentOrder` (`productId, iapId, platformProductId, payInfo, orderId, payChannel, createTime`) |
| GET | `/api/payment/order/status` | query `orderId` | `{orderStatus, status}` (both parsed; deliver/processing state derived) |
| POST | `/api/payment/google/receipt/verify` | paywall: `{orderId, productId, purchaseToken, packageName, googleOrderId}`; membership: `{purchaseToken, packageName, googleOrderId, obfuscatedAccountId, obfuscatedProfileId, productId}` (+ reference fields when applicable) | paywall: `{orderId, productId, orderStatus, status, deliverStatus}`; membership: `{accepted, orderId, changeRequestId, status}` |
| POST | `/api/payment/apple/receipt/verify` | paywall: `{orderId, receipt, payload, transactionId}`; membership: `{receipt, payload, transactionId}` | same as Google verify per domain |
| POST | `/api/membership/order/create` | `MembershipOperationRequest` | `MembershipPurchaseOperation` |
| POST | `/api/membership/change` | `MembershipOperationRequest` | `MembershipChangeOperation` |
| POST | `/api/web/payment/order/create` | `WebPaymentOrderRequest` (`source:"app_third"`, `appType:"wap"`, `os:"web"`, `productId`, `clientRequestId`, `returnUrl`, `failUrl`, `countryCode`) | `WebPaymentOrder` (`orderId, productId, checkOutUrl, status, orderStatus, payChannel, currencyType, payPriceMicro, createTime`) |
| GET | `/api/web/payment/order/status` | query `orderId`, `os:"web"` | `{status, orderStatus}` |

All POSTs are JSON with common params merged. Unauthenticated calls return 4001; feature errors use envelope non-zero codes; mapper throws `network-unexpected-response` / messages like `"Payment products response missing data object."`, `"Payment order response missing data object."`, `"Membership change response is missing data."`.

**Server-side states to track:** `orderStatus` values used by client: `pending`, `paid_pending_delivery`, `delivering`, `delivered`, `failed`, `closed`, `refunded` (Paywall uses snake_case helper checks; Web/URL states same set). `PaymentVerification.deliverStatus` can be `delivered`/processing etc.

---

## 5. Rebuild acceptance notes

1. Product catalogs must include all fields the strict `GemsProduct`/`MembershipProduct` parsers read; platformProductId is mandatory for store purchases.
2. Create order returns enough data for store launch (`platformProductId`, `payInfo` obfuscated IDs/appAccountToken/replacementMode, `orderId`); duplicate `(user, clientRequestId)` returns same order (idempotent).
3. Receipt verification must be idempotent per store transaction; return `delivered` only once gems/subscription are actually granted; if processing, return processing state and let client poll order status.
4. Web checkout: `checkOutUrl` must be https on allowed origin; return/fail URLs handled by deep link (Stripe return URI parser expects orderId query param); webhook updates order status.
5. Membership purchase/change responses must include `payInfo` and status-check mode (`order`/`none`) so client knows whether to poll; verification acceptance returns `accepted:true` only when membership snapshot is updated.
6. Implement store server notifications/webhooks so renewals, cancellations, billing retries and refunds update `memberships` even without client polling.
