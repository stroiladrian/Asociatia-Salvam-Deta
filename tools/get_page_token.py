"""Run once on your Mac to get a Page token that doesn't expire.

  python3 tools/get_page_token.py

You need: the App ID and App Secret of your Meta app, and a short-lived User
token from the Graph API Explorer with pages_show_list, pages_manage_posts and
pages_read_engagement. Secrets are typed hidden and the Page token is copied to
your clipboard, never printed.
"""
import getpass
import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request

GRAPH = "https://graph.facebook.com/v26.0"


def get(path, **params):
    url = f"{GRAPH}/{path}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err = json.loads(e.read().decode("utf-8")).get("error", {})
        raise SystemExit(f"Facebook said: {err.get('message')}")


app_id = input("App ID: ").strip()
app_secret = getpass.getpass("App Secret (hidden): ").strip()
short = getpass.getpass("User token from Graph API Explorer (hidden): ").strip()

long_user = get("oauth/access_token", grant_type="fb_exchange_token", client_id=app_id,
                client_secret=app_secret, fb_exchange_token=short)["access_token"]
pages = get("me/accounts", fields="id,name,access_token", access_token=long_user).get("data", [])
if not pages:
    raise SystemExit("No pages found. Did you tick the page when you granted access?")

for i, p in enumerate(pages, 1):
    print(f"{i}. {p['name']}  (ID {p['id']})")
pick = pages[int(input("Which page? number: ")) - 1] if len(pages) > 1 else pages[0]

subprocess.run("pbcopy", input=pick["access_token"].encode(), check=True)
print(f"\nPage: {pick['name']}\nFB_PAGE_ID = {pick['id']}")
print("FB_PAGE_TOKEN is now in your clipboard. Paste it as a GitHub secret.")
