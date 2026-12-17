# Salvăm Deta – Facebook poster

Posts every new direct purchase by Primăria Deta (from the official SICAP API,
e-licitatie.ro) as its own post on the Asociația Salvăm Deta Facebook Page.
Runs on GitHub Actions every 2 hours, 08:00–22:00 Bucharest time. Free, no
MacBook needed. Separate from **sicap-watcher**, which keeps sending to Telegram.

## How it behaves

- **First run** saves what's already on SICAP and posts nothing. After that, only new purchases get posted.
- **At most 8 posts per run**, 30 seconds apart, so Facebook doesn't see a burst. Anything over that waits for the next run. Change it with a repo *variable* `MAX_POSTS_PER_RUN`.
- **If a post fails**, the run turns red, GitHub emails you, and that purchase is retried on the next run.
- Posts are in Romanian, facts only: what was bought, value, supplier, date and the official SICAP link.

## Setup

1. **Meta app**: on developers.facebook.com create an app (type *Business*, or "Other" → "Manage everything on your Page"), add the **Facebook Login for Business / Pages API** use case.
2. **Page token**: in Graph API Explorer pick your app, get a *User* token with `pages_show_list`, `pages_manage_posts`, `pages_read_engagement`, tick the Salvăm Deta page. Then on your Mac run `python3 tools/get_page_token.py`; it copies a non-expiring Page token to your clipboard and shows the Page ID.
3. **GitHub secrets** (Settings → Secrets and variables → Actions): `FB_PAGE_ID` and `FB_PAGE_TOKEN`.
4. **Privacy page**: Settings → Pages → deploy from branch `main`, folder `/docs`. Its URL, https://stroiladrian.github.io/Asociatia-Salvam-Deta/, goes in the Meta app's *Privacy Policy URL* and *User data deletion* fields.
5. **Go Live**: switch the Meta app from *Development* to *Live*, so the public sees the posts, not just admins.

## Run by hand (Actions → Facebook poster → Run workflow)

- `check_token`: confirms the token can reach the page. Posts nothing.
- `dry_run`: prints in the log what would be posted. Posts nothing.
- `test_post`: posts the latest existing purchase once, so you can see how it looks.
- `check`: the normal run.

## SICAP relay (Vercel)

SEAP often blocks GitHub's servers, so the bot asks SICAP through `api/sicap.js`, a small
function on Vercel (Frankfurt). Vercel project env: `RELAY_KEY`. GitHub secrets:
`SICAP_RELAY_URL` (e.g. `https://<project>.vercel.app/api/sicap`) and `SICAP_RELAY_KEY`
(same value as `RELAY_KEY`). Without them the bot asks SICAP directly.

## Posting through Make.com

Posts made by our own Meta app stay hidden from the public until the app is published, and
publishing needs business verification. So the bot sends each post to a Make.com scenario
instead: **Webhooks → Custom webhook** (fields `message`, `code`) → **Facebook Pages → Create a
Post** (Post caption = `message`) → optional **Webhook response** with body `{"id": "<post ID>"}`.
GitHub secret: `MAKE_WEBHOOK_URL`. Without it, the bot falls back to `FB_PAGE_ID`/`FB_PAGE_TOKEN`.
