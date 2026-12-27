# Live Probe Captures (2026-12-27)

Unauthenticated, non-destructive GET requests to the production API with the same common parameters the v1.7.11 client sends. No credentials, no accounts, no bypass.

## Request template

```bash
BASE="https://api.whispy.ai"
COMMON="appId=whispy&os=android&vc=162&av=1.7.11&cuid=0123456789abcdef0123456789abcdef&channel=default&localLanguage=en&localTimezone=UTC"
RID=$(cat /proc/sys/kernel/random/uuid)
curl -sS -D - "$BASE/api/app/startup?$COMMON&requestId=$RID"
```

`cuid` here is a synthetic 32-hex value; the real client uses its own device CUID. `localTimezone=UTC` etc. are valid values.

## Captures

| File | Request | HTTP | Summary |
|---|---|---|---|
| `startup.json` | `GET https://api.whispy.ai/api/app/startup?...` | 200 | Public startup config: feature flags, 20 supported languages, language bundle directory with `cdn.whispy.ai` URLs + SHA-256 hashes. |
| `common-config.json` | `GET https://api.whispy.ai/api/common/v1/config?...` | 200 | Public remote config: tags, chat modes with gem prices and reply lengths, membership benefits (plus/ultra), gem costs, track switches. |
| `user-detail-unauthorized.json` + `.headers.txt` | `GET https://api.whispy.ai/api/user/detail?countryCode=&...` (no `Cookie`/session) | 200 | Business error envelope `{"errNo":4001,"errMsg":"unauthorized","data":{}}`; response headers captured. |

## Observed response headers (all JSON probes)

```
content-type: application/json; charset=utf-8
server: cloudflare
vary: Accept-Encoding
vary: Origin
strict-transport-security: max-age=15724800; includeSubDomains
cf-cache-status: DYNAMIC
request-id: <hex>:<hex>:<hex>:1
```

Error response additionally had `content-length: 48`.

## Notes

- The startup response live on 2026-12-27 has no `safeMode` key even though the client model parses `safeMode`; the client's `_boolFrom` falls back to `false` for missing keys.
- `membershipBenefits` values are display strings (e.g. `"monthlyGemAmount": "1,088"`, `"chatPersonaLimit": "10"`) plus booleans; the client stores them as raw strings/bools.
- These captures are evidence only; regenerate if you need current data, as the server can change these values at any time.
