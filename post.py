"""Post the next item from queue.json to Instagram + the Facebook page (Meta Graph API).
Runs from GitHub Actions at 12:00 and 19:00 Amsterdam time. One post per run; posted ids go to posted.json.
Env: META_PAGE_TOKEN (long-lived Page token). Images are served by GitHub Pages at BASE.
python post.py --check   -> only verifies the token and prints page + instagram account (posts nothing).
"""
import json, os, sys, time, urllib.parse, urllib.request

API = "https://graph.facebook.com/v23.0"
BASE = "https://funnelbricks.github.io/funnelbricks-ig/img/"
TOKEN = os.environ.get("META_PAGE_TOKEN", "")


def call(path, method="GET", **params):
    params["access_token"] = TOKEN
    data = urllib.parse.urlencode(params).encode()
    url = f"{API}/{path}" + ("" if method == "POST" else "?" + data.decode())
    req = urllib.request.Request(url, data=data if method == "POST" else None, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:  # surface Meta's error text, never the token
        sys.exit(f"{method} {path} failed: {e.read().decode()[:500]}")


def wait_ready(cid):
    for _ in range(60):  # reels take a few minutes to process
        s = call(cid, fields="status_code")["status_code"]
        if s == "FINISHED":
            return
        if s == "ERROR":
            sys.exit(f"instagram container {cid} failed")
        time.sleep(5)
    sys.exit(f"instagram container {cid} not ready")


def post_reel(ig, page, video, cover, caption):
    cid = call(f"{ig}/media", "POST", media_type="REELS", video_url=video, cover_url=cover, caption=caption,
               share_to_feed="true")["id"]
    wait_ready(cid)
    ig_id = call(f"{ig}/media_publish", "POST", creation_id=cid)["id"]
    return ig_id, call(f"{page}/videos", "POST", file_url=video, description=caption)["id"]


def post_instagram(ig, urls, caption):
    if len(urls) == 1:
        cid = call(f"{ig}/media", "POST", image_url=urls[0], caption=caption)["id"]
    else:
        kids = [call(f"{ig}/media", "POST", image_url=u, is_carousel_item="true")["id"] for u in urls]
        for k in kids:
            wait_ready(k)
        cid = call(f"{ig}/media", "POST", media_type="CAROUSEL", children=",".join(kids), caption=caption)["id"]
    wait_ready(cid)
    return call(f"{ig}/media_publish", "POST", creation_id=cid)["id"]


def post_facebook(page, urls, caption):
    if len(urls) == 1:
        return call(f"{page}/photos", "POST", url=urls[0], message=caption)["id"]
    ids = [call(f"{page}/photos", "POST", url=u, published="false")["id"] for u in urls]
    media = json.dumps([{"media_fbid": i} for i in ids])
    return call(f"{page}/feed", "POST", message=caption, attached_media=media)["id"]


def main():
    if not TOKEN:
        sys.exit("META_PAGE_TOKEN missing")
    me = call("me", fields="id,name,instagram_business_account{id,username}")
    page, ig = me["id"], me["instagram_business_account"]["id"]
    print("page:", me["name"], "| instagram:", me["instagram_business_account"]["username"])
    if "--check" in sys.argv:
        d = call("debug_token", input_token=TOKEN)["data"]
        print("token expires:", d.get("expires_at") or "never", "| valid:", d.get("is_valid"))
        return
    queue = json.load(open("queue.json", encoding="utf-8"))
    posted = json.load(open("posted.json", encoding="utf-8")) if os.path.exists("posted.json") else []
    todo = [q for q in queue if q["id"] not in posted]
    if not todo:
        print("queue empty: add new posts")
        return
    now = sys.argv[sys.argv.index("--now") + 1] if "--now" in sys.argv else None  # post this id right away
    item = next(q for q in todo if q["id"] == now) if now else todo[0]
    if item.get("video"):
        vbase = BASE.replace("/img/", "/vid/")
        print("posting", item["id"], "->", post_reel(ig, page, vbase + item["video"], vbase + item["cover"], item["caption"]))
    else:
        urls = [BASE + i for i in item["images"]]
        print("posting", item["id"], "->", post_instagram(ig, urls, item["caption"]), post_facebook(page, urls, item["caption"]))
    posted.append(item["id"])
    json.dump(posted, open("posted.json", "w", encoding="utf-8"), indent=1)
    print(len(todo) - 1, "left in queue")


if __name__ == "__main__":
    main()
