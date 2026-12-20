# Price alerts: design only (brief B4, 2026-12-20). Nothing is built and no account or secret exists.

The brief asks for a design and a report before any build: compare free browser Web Push (through
the existing Cloudflare Worker and KV) with the parked Telegram code, on privacy, cost (must be $0),
reliability, and the exact steps GG must take. CC creates no account, key or secret. GG decides.

## What an alert says (both options)

One neutral line when a new IBJA fix is published, only if it moved by at least the visitor's chosen
amount. For example: "Official 22K rate (IBJA, 11:30 UTC fix): Rs 11,448/g, Rs 61 above the previous
fix." There is no "buy" or "sell", no "good time", and no forecast. The same rules as the page apply:
plain words and no investment advice. The threshold is chosen by the visitor (Rs/g or %), with no
default that implies a recommendation.

Trigger: the Worker's existing 30-minute tick. It already wakes in the two IBJA windows (06:40 and
11:40 UTC), so there is no new Cron Trigger. At most two alerts a day per subscriber.

## The two options

| | A. Web Push (browser, through the Worker) | B. Telegram bot (extend the parked code) |
|---|---|---|
| What the visitor does | Taps "Alert me" on the site, and the browser asks permission | Opens the bot in Telegram, sends /start and a threshold |
| What is stored (KV) | The push subscription: a push-service URL with a random token, two public keys, and the threshold. No name, phone or email. | The Telegram chat id and the threshold. The chat id belongs to a Telegram account, which Telegram ties to a phone number; the bot also sees the user's display name. |
| Third party that sees the alert | The browser's push service (Google for Chrome, Mozilla, Apple). The payload is end-to-end encrypted (RFC 8291), so the service sees only that a message went to that device. | Telegram sees every message in clear (bot chats are not end-to-end encrypted). |
| Who can use it | Android Chrome, desktop browsers. iPhone only if the site is added to the Home Screen (iOS 16.4 or later). | Anyone with a Telegram account, on any phone. |
| Cost | $0. Free Worker and KV quotas (below). | $0. Telegram Bot API is free. |
| Reliability | Push services expire subscriptions; a send then returns 404/410 and the Worker deletes that entry. Delivery is best-effort; the phone may delay it. | High. Telegram queues messages and delivers when the phone is online. A user who blocks the bot gets 403, and the entry is deleted. |
| Build size (estimate, not measured) | Larger: a subscribe button and a service-worker `push` handler on the page, plus a Worker route to store and delete subscriptions. The Worker must also do RFC 8291 encryption and VAPID (ES256) signing in WebCrypto. | Smaller: a webhook route on the Worker (checked with Telegram's `secret_token` header), plus a send loop. Nothing on the page except a link to the bot. |
| Unsubscribe | Browser setting, or a "Stop alerts" button that deletes the entry | /stop in the chat, or blocking the bot |

### Free-plan limits that bind (Cloudflare docs, fetched 2026-12-20)

Workers Free (developers.cloudflare.com/workers/platform/limits/):
- 50 subrequests per invocation;
- 10 ms CPU per invocation (also per Cron Trigger);
- 100,000 requests a day;
- 5 Cron Triggers per account.

KV Free (developers.cloudflare.com/kv/platform/limits/):
- 100,000 reads and 1,000 writes a day;
- 1 GB storage;
- 1,000 operations per invocation.

WebCrypto in Workers supports ECDH, HKDF and AES-GCM. The docs table names no ECDH curve; P-256 must be confirmed in a test before the build.

What this means:
- **Each alert is one subrequest, under both options.** The current tick already spends some on its GitHub calls. A tick can therefore send to at most about 40 subscribers, and larger lists are spread over several ticks.
- **Web Push needs real CPU for each subscriber.** That is one ECDH, one HKDF, one AES-GCM and one ES256 signature each. Against the 10 ms budget this has to be measured before building: it could limit a tick to a handful of sends. Telegram sends are plain HTTPS calls.
- **Scale today.** The site has about 25-45 visitors a week (B0, 2026-10-12 to 2026-12-13). So a subscriber list is likely to be tens, not thousands, and both options fit.

## Recommendation: A (Web Push), if the CPU measurement passes; otherwise B

- A stores nothing that identifies a person, needs no third-party account, and keeps the message content from the push service. That fits the site's privacy line: no personal data, and Do Not Track honoured.
- B is simpler and works on every iPhone without installing anything, but it puts every subscriber's Telegram identity and every alert's text with Telegram.
- If GG prefers reach on iPhones over privacy, B is the better choice.

**Gate before the build:** a test Worker run that encrypts and signs 10 pushes. Read its CPU time from the Worker's own logs. If 10 do not fit well inside 10 ms, A needs batching over many ticks; then choose B, or accept fewer sends per tick.

GG decided on 2026-12-20: A if this test passes, otherwise B.

### Local estimate, 2026-12-20 (not the gate)

CC timed the per-subscriber work on the laptop, using Node 24.15 WebCrypto, which is the same Web Crypto API that Workers expose. Script: `b4_push_cpu.mjs`, kept in the session scratchpad and not committed.

The work timed:
- RFC 8291 aes128gcm: an ephemeral P-256 ECDH key pair and `deriveBits`, two HKDF derivations, and AES-128-GCM over a 200-byte payload;
- RFC 8292 VAPID: one ES256 signature.

Results, as CPU time per operation over a batch of 2,000 after 20 warm-ups (VERIFIED, local):

| Operation | CPU ms per op | Wall ms per op |
|---|---|---|
| Encrypt one push (RFC 8291) | 1.203 | 1.074 |
| VAPID signature (ES256) | 0.125 | 0.131 |

Per-call timings were not usable: Windows reports process CPU in about 15 ms ticks.

**What this suggests (INFERRED):**
- About 8 encrypted pushes fit in 10 ms. The VAPID JWT can be signed once per push service and reused until it expires. RFC 8292 caps a JWT at 24 h.
- Each push is also one subrequest, against a limit of 50 per invocation. So a tick sends at most about 8.
- At today's traffic (about 34 visitors a week), the subscriber count would be small, and spreading the sends over two or three `*/30` ticks would cover it.

**This is not the gate.** Workers measure CPU in their own way and on other hardware. The gate stays a real Worker measurement: `wrangler dev` locally, or a test deploy, which is GG's call. P-256 ECDH support in Workers also still has to be confirmed in that run.

## Steps for GG, option A (nothing is done until GG does them)

1. Generate a VAPID key pair on your own machine. The private key never leaves it except into the Worker secret:
   `npx web-push generate-vapid-keys`
2. In `C:\Users\gaura\ml-projects\gold-rate-tracker\worker-deadman`:
   - `npx wrangler secret put VAPID_PRIVATE_KEY` (paste the private key);
   - `npx wrangler kv namespace create ALERT_SUBS`, and send CC the id it prints (an id, not a secret).
3. Send CC the PUBLIC key. It is public by design and goes in the page's code.
4. After CC's build PR merges: `npx wrangler deploy --config worker-deadman/wrangler.toml`.

The VAPID "subject" is the site's URL, so no email address is needed.

## Steps for GG, option B

1. In Telegram, message @BotFather, send `/newbot`, and keep the token private.
2. `npx wrangler secret put ALERT_BOT_TOKEN`. Use a new bot, not the ops bot behind `TELEGRAM_BOT_TOKEN`, so visitor traffic never mixes with your alerts.
3. `npx wrangler secret put ALERT_WEBHOOK_SECRET`, with any long random string.
4. `npx wrangler kv namespace create ALERT_SUBS`, and send CC the id.
5. After CC's build PR merges, deploy. Then register the webhook once from your own machine:
   `https://api.telegram.org/bot<TOKEN>/setWebhook?url=<worker URL>/tg&secret_token=<secret>`.

## Not decided here

- Wording in Hindi: it goes through the blind multi-family LLM check, as for every Hindi string.
- Whether an alert may say how the move compares with recent days. It may only state measured numbers.
- Rate limits on the subscribe route, to stop KV write abuse. KV allows 1,000 writes a day; the build needs a per-IP cap.
