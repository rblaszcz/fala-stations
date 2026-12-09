#!/usr/bin/env python3
"""Finds a square logo for catalog stations by reading their own websites.

For each station it loads the homepage and collects the icons the site
declares: web app manifest icons, apple-touch-icons, og:image and plain
icon links. Every candidate is downloaded and measured; the largest
roughly square one of at least MIN_SIDE pixels wins.

    tools/find_logos.py                  # report for stations without artworkURL
    tools/find_logos.py --all            # report for every station
    tools/find_logos.py --write          # also store the winners in the catalog
    tools/find_logos.py --only pl-pr-24  # limit to some stations (look at the result first:
                                         # a network's site may give the network's logo)

Uses only the standard library, plus `sips` (macOS) to measure images.
"""
import argparse
import html.parser
import json
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

CATALOG = "stations.json"
USER_AGENT = "Mozilla/5.0 (Macintosh) station-catalog-tool/0.1"
MIN_SIDE = 180
MANIFEST_GUESSES = ["/manifest.webmanifest", "/site.webmanifest", "/manifest.json"]


def fetch(url, limit=8_000_000):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.read(limit), response.geturl()


class LinkCollector(html.parser.HTMLParser):
    """Collects (source, url) pairs for icon-like tags in the page head."""

    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "link" and a.get("href"):
            rel = a.get("rel", "").lower()
            if "manifest" in rel:
                self.found.append(("manifest", a["href"]))
            elif "apple-touch-icon" in rel:
                self.found.append(("apple-touch-icon", a["href"]))
            elif "icon" in rel:
                self.found.append(("icon", a["href"]))
        elif tag == "meta" and a.get("content"):
            key = (a.get("property") or a.get("name") or "").lower()
            if key in ("og:image", "msapplication-tileimage"):
                self.found.append((key, a["content"]))


def measure(data):
    """Returns (width, height), or None when the bytes are not an image sips can read."""
    with tempfile.NamedTemporaryFile(suffix=".img") as file:
        file.write(data)
        file.flush()
        result = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", file.name],
                                capture_output=True, text=True)
    numbers = re.findall(r"pixel(?:Width|Height): (\d+)", result.stdout)
    return (int(numbers[0]), int(numbers[1])) if len(numbers) == 2 else None


def candidates(homepage):
    page, final_url = fetch(homepage)
    collector = LinkCollector()
    collector.feed(page.decode("utf-8", "replace"))
    found = [(source, urllib.parse.urljoin(final_url, url)) for source, url in collector.found]
    manifests = [url for source, url in found if source == "manifest"]
    manifests += [urllib.parse.urljoin(final_url, guess) for guess in MANIFEST_GUESSES]
    images = [(source, url) for source, url in found if source != "manifest"]
    for manifest_url in dict.fromkeys(manifests):
        try:
            data, manifest_final = fetch(manifest_url)
            for icon in json.loads(data).get("icons", []):
                if icon.get("src"):
                    images.append(("manifest", urllib.parse.urljoin(manifest_final, icon["src"])))
        except Exception:
            continue
    return list(dict.fromkeys(images))


def best_logo(homepage):
    measured = []
    for source, url in candidates(homepage):
        if not url.startswith("https://") or url.lower().split("?")[0].endswith(".svg"):
            continue  # the app loads HTTPS bitmaps only
        try:
            size = measure(fetch(url)[0])
        except Exception:
            continue
        if size:
            measured.append((source, url, size))
    square = [m for m in measured if min(m[2]) >= MIN_SIDE and 0.9 <= m[2][0] / m[2][1] <= 1.1]
    # A site's own app icon beats a share image, which is often a photo.
    rank = {"manifest": 0, "apple-touch-icon": 0, "msapplication-tileimage": 1, "icon": 1, "og:image": 2}
    square.sort(key=lambda m: (rank.get(m[0], 3), -min(m[2])))
    return (square[0] if square else None), measured


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--all", action="store_true", help="check stations that already have a logo too")
    parser.add_argument("--write", action="store_true", help="store found logos in the catalog")
    parser.add_argument("--only", default="", help="comma-separated station ids to limit the run to")
    parser.add_argument("--catalog", default=CATALOG)
    args = parser.parse_args()

    with open(args.catalog, encoding="utf-8") as file:
        catalog = json.load(file)
    changed = 0
    only = {item for item in args.only.split(",") if item}
    for station in catalog["stations"]:
        if only and station["id"] not in only:
            continue
        if not station.get("homepage") or (station.get("artworkURL") and not args.all):
            continue
        try:
            winner, measured = best_logo(station["homepage"])
        except Exception as error:
            print(f"{station['id']}: could not read {station['homepage']} ({error})")
            continue
        if winner:
            source, url, size = winner
            print(f"{station['id']}: {size[0]}x{size[1]} {source} {url}")
            if args.write and station.get("artworkURL") != url:
                station["artworkURL"] = url
                changed += 1
        else:
            seen = ", ".join(f"{s} {w}x{h}" for s, _, (w, h) in measured) or "nothing"
            print(f"{station['id']}: no square logo of {MIN_SIDE}px or more (saw: {seen})")
    if args.write and changed:
        with open(args.catalog, "w", encoding="utf-8") as file:
            json.dump(catalog, file, ensure_ascii=False, indent=2)
            file.write("\n")
        print(f"Updated {changed} stations in {args.catalog}")


if __name__ == "__main__":
    sys.exit(main())
