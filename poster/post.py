"""Salvăm Deta – Facebook poster.

Asks the official SICAP public API (e-licitatie.ro) for Orasul Deta's direct
purchases and publishes every new one as its own post on the association's
Facebook Page. Separate from sicap-watcher (Telegram), which stays unchanged.

Env:
  MAKE_WEBHOOK_URL   Make.com custom webhook; when set, posts go through Make
                     (its Facebook app is already approved by Meta, so posts are public)
  FB_PAGE_ID         numeric ID of the Facebook Page   } only used when
  FB_PAGE_TOKEN      Page access token                 } MAKE_WEBHOOK_URL is not set
  WATCH_AUTHORITIES  SICAP authority IDs, one per line (default 11866 = Orasul Deta)
  MAX_POSTS_PER_RUN  cap per run, the rest waits for the next run (default 8)
  GRAPH_VERSION      Graph API version (default v26.0)
  MODE               check (default) | dry_run | test_post | check_token
  SICAP_RELAY_URL, SICAP_RELAY_KEY   ask SICAP through the Vercel relay (api/sicap.js)
                     instead of directly; SEAP often blocks GitHub's servers
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "posted.json"
TZ = ZoneInfo("Europe/Bucharest")
DEFAULT_AUTHORITIES = ["11866"]
API = "https://www.e-licitatie.ro/api-pub/DirectAcquisitionCommon/GetDirectAcquisitionList/"
VIEW = "https://e-licitatie.ro/pub/direct-acquisition/view/{}"
LOOKBACK_DAYS = 60
# SEAP doesn't reliably apply its own date filter and also returns purchases from
# years ago. Only purchases published or finalized within this many days are posted;
# older ones are marked as seen without posting.
MAX_AGE_DAYS = int(os.environ.get("MAX_AGE_DAYS") or 30)
PAUSE_BETWEEN_POSTS = 30  # seconds; keeps Facebook from seeing a burst
MONTHS = ("ianuarie februarie martie aprilie mai iunie iulie august "
          "septembrie octombrie noiembrie decembrie").split()
AUTHORITY_NAMES = {"11866": "Primăria Deta"}


def _env(name, default=""):
    return (os.environ.get(name) or default).strip()


GRAPH = f"https://graph.facebook.com/{_env('GRAPH_VERSION', 'v26.0')}"


# ---------- SICAP (same source as sicap-watcher) ----------

def fetch(authority_id):
    """Recent direct purchases for one authority, keyed by DA code."""
    since = (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).strftime(
        "%Y-%m-%dT00:00:00.000Z")
    base = {
        "pageSize": 100, "pageIndex": 0, "showOngoingDa": False, "cookieContext": None,
        "sysDirectAcquisitionStateId": None, "publicationDateStart": None,
        "publicationDateEnd": None, "finalizationDateStart": None,
        "finalizationDateEnd": None, "cpvCategoryId": None, "cpvCodeId": None,
        "contractingAuthorityId": int(authority_id), "supplierId": None,
        "directAcquisitionName": None, "uniqueIdentificationCode": None,
    }
    queries = [
        {**base, "publicationDateStart": since},
        {**base, "finalizationDateStart": since},
        {**base, "publicationDateStart": since, "showOngoingDa": True},
    ]
    items, errors = {}, 0
    for body in queries:
        relay = _env("SICAP_RELAY_URL")
        extra = {"X-Relay-Key": _env("SICAP_RELAY_KEY")} if relay else {}
        req = urllib.request.Request(relay or API, data=json.dumps(body).encode(), method="POST", headers={
            **extra,
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json, text/plain, */*",
            "Culture": "ro",
            "Origin": "https://www.e-licitatie.ro",
            "Referer": "https://www.e-licitatie.ro/pub/direct-acquisitions/list/1",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        })
        data = None
        for attempt in range(1):  # no retries: SEAP blocks IPs that hammer it
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    data = json.loads(r.read().decode("utf-8"))
                break
            except Exception as e:  # noqa: BLE001
                print(f"SICAP API error ({authority_id}, try {attempt + 1}): {e}")
                time.sleep(20)
        if data is None:
            errors += 1
            continue
        for it in data.get("items") or []:
            code = it.get("uniqueIdentificationCode")
            if code:
                items[code] = it
        time.sleep(1)
    if errors == len(queries):
        return None
    return items


def ron(v):
    return f"{round(v):,}".replace(",", ".") + " lei"


def ro_date(s):
    try:
        d = datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def parse_date(s):
    """SEAP date string -> aware datetime (naive ones are taken as Bucharest time)."""
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=TZ)


def is_recent(it, now=None):
    """True if the purchase was published or finalized within MAX_AGE_DAYS."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=MAX_AGE_DAYS)
    dates = [parse_date(it.get("publicationDate")), parse_date(it.get("finalizationDate"))]
    return any(d and d >= cutoff for d in dates)


def clean(s):
    return re.sub(r"^RO?\d+\s+", "", s or "").strip()


def format_post(it, authority):
    """The text of one Facebook post: facts and the official link, no comments."""
    what = (it.get("directAcquisitionName") or it["uniqueIdentificationCode"]).strip()
    value = it.get("closingValue") or it.get("estimatedValueRon")
    supplier = clean(it.get("supplier"))
    date = ro_date(it.get("publicationDate"))
    lines = [f"🧾 Cheltuială nouă – {authority}", "", f"📌 {what}"]
    if value:
        lines.append(f"💰 Valoare: {ron(value)}")
    if supplier:
        lines.append(f"🏢 Furnizor: {supplier}")
    if date:
        lines.append(f"📅 Publicată: {date}")
    lines += ["", "Sursa oficială (SICAP):", VIEW.format(it["directAcquisitionId"])]
    return "\n".join(lines)


# ---------- Facebook ----------

def graph(method, path, params):
    """Call the Graph API. Returns (json, error_text). The token is never printed."""
    data = urllib.parse.urlencode(params).encode()
    url = f"{GRAPH}/{path}"
    if method == "GET":
        url, data = f"{url}?{data.decode()}", None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=60) as r:
                return json.loads(r.read().decode("utf-8")), None
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode("utf-8")).get("error", {})
                msg = f"HTTP {e.code}: {err.get('message')} (code {err.get('code')})"
            except Exception:  # noqa: BLE001
                msg = f"HTTP {e.code}"
            if e.code < 500:
                return None, msg  # bad token, missing permission, spam block: no retry
            print(f"Facebook {msg}, retrying")
        except Exception as e:  # noqa: BLE001
            print(f"Facebook error: {e}, retrying")
        time.sleep(15 * (attempt + 1))
    return None, "no answer from Facebook after 3 tries"


def publish_make(message, code):
    """Send the post to the Make webhook. Returns the Facebook post ID if the
    scenario ends with a Webhook response that returns it, "accepted" if Make
    only confirms it received the data, or None on failure. The URL is never printed."""
    body = json.dumps({"message": message, "code": code}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(_env("MAKE_WEBHOOK_URL"), data=body, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            text = r.read().decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as e:
        print(f"Make webhook HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
        return None
    except Exception as e:  # noqa: BLE001
        print(f"Make webhook error: {e}")
        return None
    try:
        data = json.loads(text)
        if isinstance(data, dict) and data.get("id"):
            return str(data["id"])
    except ValueError:
        pass
    if text.lower() == "accepted":
        return "accepted"
    print(f"Make answered something unexpected: {text[:200]}")
    return None


def publish(message, code=""):
    if _env("MAKE_WEBHOOK_URL"):
        post_id = publish_make(message, code)
        if post_id is None:
            print("Post failed (Make).")
        return post_id
    res, err = graph("POST", f"{_env('FB_PAGE_ID')}/feed",
                     {"message": message, "access_token": _env("FB_PAGE_TOKEN")})
    if err:
        print(f"Post failed: {err}")
        return None
    return res.get("id")


def post_link(post_id):
    if post_id == "accepted":
        return "sent to Make (no post ID returned; add a Webhook response to get it)"
    return f"https://www.facebook.com/{post_id}"


# ---------- state ----------

def authority_ids():
    ids = []
    for line in _env("WATCH_AUTHORITIES").replace(",", "\n").splitlines():
        m = re.search(r"(\d+)\D*$", line.strip())
        if m:
            ids.append(m.group(1))
    return ids or DEFAULT_AUTHORITIES


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8") or "{}")
    return {}


def save_state(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                     encoding="utf-8")


def authority_name(aid, items):
    if aid in AUTHORITY_NAMES:
        return AUTHORITY_NAMES[aid]
    return next((clean(it.get("contractingAuthority")) for it in items.values()), "") or aid


# ---------- main ----------

def main():
    mode = _env("MODE", "check")

    via_make = bool(_env("MAKE_WEBHOOK_URL"))
    if mode != "dry_run" and not via_make and not (_env("FB_PAGE_ID") and _env("FB_PAGE_TOKEN")):
        sys.exit("Set MAKE_WEBHOOK_URL (or FB_PAGE_ID and FB_PAGE_TOKEN).")
    print("Posting through:", "Make" if via_make else "Facebook Graph API")

    if mode == "check_token":
        if via_make:
            print("Posting goes through Make, so there is no Facebook token to check.")
            return
        res, err = graph("GET", _env("FB_PAGE_ID"),
                         {"fields": "name", "access_token": _env("FB_PAGE_TOKEN")})
        if err:
            sys.exit(f"Token check failed: {err}")
        print(f"Token OK, it can reach the page: {res.get('name')}")
        return

    state = load_state()
    cap = int(_env("MAX_POSTS_PER_RUN", "8"))
    failed = False

    for aid in authority_ids():
        items = fetch(aid)
        if items is None:
            failed = True
            continue
        name = authority_name(aid, items)
        ordered = sorted(items.values(), key=lambda it: it.get("publicationDate") or "")

        if mode == "test_post":
            recent = [it for it in ordered if is_recent(it)]
            if not recent:
                sys.exit(f"No purchases from the last {MAX_AGE_DAYS} days to test with.")
            latest = recent[-1]
            post_id = publish(format_post(latest, name), latest["uniqueIdentificationCode"])
            if not post_id:
                sys.exit(1)
            print(f"Test post: {post_link(post_id)}")
            # Mark it as posted so a later normal run doesn't post it a second time.
            prev = state.get(aid)
            done = set(prev["ids"]) if prev else set(items)
            done.add(latest["uniqueIdentificationCode"])
            state[aid] = {"ids": sorted(done), "last_ok": datetime.now(TZ).strftime("%Y-%m-%d")}
            save_state(state)
            print(f"Marked {latest['uniqueIdentificationCode']} as posted.")
            return

        prev = state.get(aid)
        posted = set(prev["ids"]) if prev else set()
        unposted = [it for it in ordered if it["uniqueIdentificationCode"] not in posted]
        new = [it for it in unposted if is_recent(it)]
        old = [it for it in unposted if not is_recent(it)]
        print(f"{name} ({aid}): {len(items)} returned by SEAP, {len(new)} new to post, "
              f"{len(old)} older than {MAX_AGE_DAYS} days skipped, first_run={prev is None}")
        if old and prev is not None:
            for it in old:
                print(f"  skipped (old): {it['uniqueIdentificationCode']} "
                      f"published {it.get('publicationDate')}")
                posted.add(it["uniqueIdentificationCode"])

        if mode == "dry_run":
            for it in new[:cap] if prev else ordered[-1:]:
                print("-" * 40 + "\n" + format_post(it, name))
            continue

        if prev is None:
            # First run: remember what's already there, post nothing.
            state[aid] = {"ids": sorted(items), "last_ok": datetime.now(TZ).strftime("%Y-%m-%d")}
            print("First run: saved existing purchases, only new ones will be posted.")
            continue

        for i, it in enumerate(new[:cap]):
            if i:
                time.sleep(PAUSE_BETWEEN_POSTS)
            post_id = publish(format_post(it, name), it["uniqueIdentificationCode"])
            if not post_id:
                failed = True
                break  # stop here, the rest is retried next run
            posted.add(it["uniqueIdentificationCode"])
            print(f"Posted {it['uniqueIdentificationCode']}: {post_link(post_id)}")
        if len(new) > cap:
            print(f"{len(new) - cap} more waiting for the next run (cap {cap}).")

        state[aid] = {"ids": sorted(posted), "last_ok": datetime.now(TZ).strftime("%Y-%m-%d")}

    if mode != "dry_run":
        save_state(state)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
