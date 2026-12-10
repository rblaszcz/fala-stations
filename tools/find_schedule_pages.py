#!/usr/bin/env python3
"""Finds the schedule page of stations whose schedule the app cannot read itself.

The app offers it in the station's menu ("Open schedule"). Looks at the links on the
homepage for one called a schedule in one of the catalog's languages, and opens it.

    tools/find_schedule_pages.py                     # report
    tools/find_schedule_pages.py --write             # store as schedulePage
    tools/find_schedule_pages.py --only pl-tok-fm --write
"""
import argparse
import concurrent.futures
import html
import json
import re
import urllib.parse
import urllib.request

USER_AGENT = "Mozilla/5.0 (Macintosh) station-catalog-tool/0.1"
# What a link to a schedule is called, as a whole word of its address or text.
WORDS = (r"ram[oó]wka|program-dnia|plan-audycji|schedule|program(?:me)?-guide|on-air-schedule|radio-guide|sendeplan|sendungen-a-z|programmschema|"
         r"programmvorschau|programm(?:kalender|uebersicht|übersicht)|grille(?:-des-programmes|-des-emissions|-programmes)?|palinsesto|parrilla|"
         r"programaci[oó]n|programa[cç][aã]o|programmering|gids|uitzendschema|sendeplan|sendeskema|tabl[åa]|programoversigt|ohjelma(?:tiedot|opas|kartta)|"
         r"program-vysilani|vysilani-programu|program-vysielania|m[uű]sor(?:rend|[uú]js[aá]g)|розклад|programa(?:-de-radio)?|guida-programmi|show-schedule|"
         r"programmes?|program|shows")
STRONG = (r"ram[oó]wka|schedule|sendeplan|programmschema|grille|palinsesto|parrilla|uitzendschema|sendeskema|tabl[åa]\b|m[uű]sorrend|розклад|"
          r"programa[cç][aã]o|programaci[oó]n|program-guide|programme-guide|program-vysil|plan-audycji|programmering")


def fetch(url, limit=900_000):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=15) as response:
        if "html" not in response.headers.get("Content-Type", ""):
            raise ValueError("not a page")
        return response.read(limit).decode("utf-8", "ignore"), response.geturl()


def domain(url):
    return ".".join((urllib.parse.urlsplit(url).hostname or "").split(".")[-2:])


def score(address, text):
    path = urllib.parse.unquote(urllib.parse.urlsplit(address).path).lower().rstrip("/")
    last = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    text = re.sub(r"\s+", " ", text.lower()).strip()
    points = 0
    if re.fullmatch(WORDS, last):
        points += 4
    elif re.search(rf"(?<![a-z])(?:{STRONG})(?![a-z])", last):
        points += 3
    if re.search(rf"(?<![a-z])(?:{STRONG})(?![a-z])", last):
        points += 4
    if len(text) < 40 and re.search(rf"(?<!\w)(?:{STRONG.replace('-', '[ -]')})(?!\w)", text):
        points += 4
    # An article about a schedule is deeper down and has a longer name.
    return points - path.count("/") * 0.5 - len(last) / 40


def schedule_page(station):
    page, base = fetch(station["homepage"])
    best = None
    for link, inside in re.findall(r"<a\s[^>]*?href=[\"']([^\"'#]{1,300})[\"'#][^>]*>(.*?)</a>", page, re.S | re.I):
        address = urllib.parse.urljoin(base, html.unescape(link.strip()))
        if not address.startswith("http") or domain(address) != domain(base) or re.search(r"\.(pdf|jpe?g|png|mp3|m3u8?|pls)$", address, re.I):
            continue
        points = score(address, html.unescape(re.sub(r"<[^>]+>", " ", inside)))
        if points >= 3 and (best is None or points > best[0]):
            best = (points, address)
    if not best:
        raise ValueError("no link to a schedule")
    _, final = fetch(best[1], 20_000)
    return final if domain(final) == domain(best[1]) else best[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", default="", help="comma-separated station ids")
    parser.add_argument("--write", action="store_true", help="store the pages in the catalog")
    args = parser.parse_args()
    with open("stations.json", encoding="utf-8") as file:
        catalog = json.load(file)
    only = set(filter(None, args.only.split(",")))
    wanted = [station for station in catalog["stations"] if station.get("homepage") and not station.get("programSource")
              and not station.get("schedulePage") and (not only or station["id"] in only)]

    def look(station):
        try:
            return schedule_page(station), None
        except Exception as error:
            return None, str(error)[:60]

    found = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        for station, (page, error) in zip(wanted, pool.map(look, wanted)):
            print(f"{station['id']}: {page or '- ' + error}")
            if page:
                found += 1
                station["schedulePage"] = page
    print(f"{found} of {len(wanted)}")
    if args.write:
        with open("stations.json", "w", encoding="utf-8") as file:
            json.dump(catalog, file, ensure_ascii=False, indent=2)
            file.write("\n")


if __name__ == "__main__":
    main()
