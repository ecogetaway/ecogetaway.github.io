"""Tell IndexNow (Bing, Yandex, Seznam, Naver) which pages a deploy changed.

Usage: python3 indexnow.py <host> <previous_sitemap> <new_sitemap> [--dry-run]

<previous_sitemap> is the live sitemap saved just *before* the deploy, and
<new_sitemap> is the one that was deployed. A URL is submitted when it is new
or its <lastmod> changed; lastmod comes from each page's last commit (see
sitemap_lastmod.py), so unchanged pages are never resubmitted.

Before submitting, the live sitemap is fetched again until it matches
<new_sitemap> (up to about five minutes, for CDN caches). If it never does, the
deploy is not being served yet and nothing is sent. If the previous sitemap is
missing or empty, every URL counts as new.

The ownership key is the 32-hex-character .txt file at the repository root.
This script never fails a deploy: every problem is reported and it exits 0.
"""
import glob, json, os, re, sys, time, urllib.error, urllib.request

ENDPOINT = "https://api.indexnow.org/indexnow"

def entries(xml):
    """{url: lastmod} from sitemap XML."""
    out = {}
    for block in re.findall(r"<url>.*?</url>", xml, re.S):
        loc = re.search(r"<loc>\s*(.*?)\s*</loc>", block)
        mod = re.search(r"<lastmod>\s*(.*?)\s*</lastmod>", block)
        if loc:
            out[loc.group(1)] = mod.group(1) if mod else ""
    return out

def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "indexnow-deploy-hook", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")

def find_key(root):
    for path in glob.glob(os.path.join(root, "*.txt")):
        name = os.path.basename(path)[:-4]
        if re.fullmatch(r"[0-9a-f]{32}", name) and read(path).strip() == name:
            return name
    return None

def main():
    args = [a for a in sys.argv[1:] if a != "--dry-run"]
    dry = "--dry-run" in sys.argv
    if len(args) != 3:
        print(__doc__)
        return
    host, prev_path, new_path = args
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    key = find_key(root)
    if not key:
        print("IndexNow: no key file found at the repository root; nothing sent.")
        return

    prev, new = entries(read(prev_path)), entries(read(new_path))
    if not new:
        print(f"IndexNow: could not read {new_path}; nothing sent.")
        return
    changed = [u for u, mod in new.items() if prev.get(u) != mod]
    if not changed:
        print("IndexNow: no page changed in this deploy; nothing sent.")
        return

    # Confirm the deploy is actually live before announcing it.
    live = {}
    for attempt in range(16):
        try:
            live = entries(fetch(f"https://{host}/sitemap.xml?indexnow={int(time.time())}"))
        except (urllib.error.URLError, OSError, ValueError) as e:
            print(f"IndexNow: fetching the live sitemap failed ({e}).")
        if live == new:
            break
        time.sleep(20)
    if live != new:
        print("IndexNow: the live sitemap does not match the deployed one yet; nothing sent.")
        return

    print(f"IndexNow: {len(changed)} changed page(s) on {host}:")
    for u in changed:
        print("  " + u)
    if dry:
        print("IndexNow: dry run; nothing sent.")
        return
    body = json.dumps({"host": host, "key": key, "keyLocation": f"https://{host}/{key}.txt",
                       "urlList": changed}).encode("utf-8")
    req = urllib.request.Request(ENDPOINT, data=body, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"IndexNow: submitted, HTTP {r.status} (200 or 202 means accepted).")
    except urllib.error.HTTPError as e:
        print(f"IndexNow: rejected with HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
    except (urllib.error.URLError, OSError) as e:
        print(f"IndexNow: request failed ({e}).")

if __name__ == "__main__":
    main()
