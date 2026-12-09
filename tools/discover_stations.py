#!/usr/bin/env python3
"""Ranks the stations the catalog lacks, country by country.

Takes the most listened-to entries of the community directory radio-browser.info
for each country, folds the many entries of one station into one, drops what the
catalog already has and orders the rest by what the catalog wants most:

  - a schedule the app can read (`app`: the app already has a reader for this
    broadcaster; `api`: the broadcaster has a public schedule API, the reader is
    still to be written; `page`: the homepage links to a schedule, nothing more),
  - popularity in the directory (clicks in the last day, and votes),
  - independence: student, community and public stations get a bonus, so that a
    Radio Kampus is not buried under the tenth channel of a commercial network.

    tools/discover_stations.py                         # report for the default countries
    tools/discover_stations.py --countries PL --top 60
    tools/discover_stations.py --countries PL,CZ --probe      # open each stream with ffprobe
    tools/discover_stations.py --countries PL --top 15 --write # add them to the catalog
    tools/discover_stations.py --out candidates.json          # the full list, for review

Stations named in ignored.txt, one "DE Some Radio" per line, are never proposed.

The first lines of each country say how much of its top the catalog covers.
A stream marked `http` has no HTTPS address in the directory; --probe looks for
one (the same host and port, then the host alone), falls back to plain HTTP,
which the app allows, and measures the format.
--write adds only stations with a stream that opens and never sets
`programSource`: that needs the broadcaster's own station number, by hand.
Review before --write: the directory is edited by volunteers. Afterwards run
tools/find_logos.py. --probe and --write need ffprobe (brew install ffmpeg).
"""
import argparse
import concurrent.futures
import difflib
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request

# The measuring and naming rules are the ones find_stations.py writes the catalog with.
import find_stations

USER_AGENT = "station-catalog-tool/0.1"
DEFAULT_COUNTRIES = "PL,DE,FR,GB,IT,ES,PT,CZ,UA,AT,CH,BE,NL,DK,SE,NO,FI,US,CA,AU"

# Broadcasters whose schedule is public. `reader` names the `programSource` type the
# app already reads, with its own code or from schedules.json; without it the API answers
# but is not described yet. Each is matched against the station's homepage and stream hosts.
SCHEDULES = [
    {"family": "Polskie Radio", "reader": "polskieradio", "hosts": r"polskieradio\.pl$",
     "api": "https://apipr.polskieradio.pl/api/schedule?Program=N"},
    {"family": "Radio France", "reader": "radiofrance", "hosts": r"radiofrance\.fr$|francemusique\.fr$|franceinter\.fr$|fip\.fr$|franceculture\.fr$|mouv\.fr$|francebleu\.fr$|franceinfo\.fr$",
     "api": "https://api.radiofrance.fr/livemeta/live/N/PLAYER"},
    {"family": "Radio Kampus", "reader": "radiokampus", "hosts": r"radiokampus\.fm$", "names": r"^radio kampus",
     "api": "https://api.radiokampus.fm/ramowka/DAY/?api=true"},
    {"family": "BBC", "reader": "bbc", "hosts": r"bbc\.co\.uk$|bbc\.com$|bbcmedia\.co\.uk$", "names": r"^bbc ",
     "api": "https://rms.api.bbc.co.uk/v2/broadcasts/poll/SERVICE"},
    {"family": "Sveriges Radio", "reader": "sverigesradio", "hosts": r"sverigesradio\.se$|sr\.se$",
     "api": "https://api.sr.se/api/v2/scheduledepisodes/rightnow?format=json&channelid=N"},
    {"family": "Český rozhlas", "reader": "rozhlas", "hosts": r"rozhlas\.cz$|croapi\.cz$",
     "api": "https://api.rozhlas.cz/data/v2/schedule/day/YYYY/MM/DD/STATION.json"},
    {"family": "Rai", "reader": "rai", "hosts": r"rai\.it$|raiplaysound\.it$|akamaized\.net/.*rai", "names": r"^rai radio",
     "api": "https://www.raiplaysound.it/palinsesto/onAir.json"},
    {"family": "ORF", "reader": "orf", "hosts": r"orf\.at$", "api": "https://audioapi.orf.at/STATION/api/json/current/broadcasts"},
    {"family": "NRK", "reader": "nrk", "hosts": r"nrk\.no$", "api": "https://psapi.nrk.no/channels/CHANNEL/liveelements"},
    {"family": "NPO", "reader": "npo", "hosts": r"npo\.nl$|nporadio\d\.nl$|npo3fm\.nl$|omroep\.nl$",
     "api": "https://www.nporadio1.nl/api/miniplayer/info?channel=CHANNEL"},
    {"family": "KEXP", "reader": "kexp", "hosts": r"kexp\.org$", "api": "https://api.kexp.org/v2/shows/?limit=1"},
    {"family": "NTS", "reader": "nts", "hosts": r"nts\.live$", "api": "https://www.nts.live/api/v2/live"},
]

# What a link to a schedule is called on a homepage, in the languages of the default countries.
SCHEDULE_WORDS = (r"ram[oó]wka|program-dnia|schedule|sendeplan|sendeschema|programmvorschau|grille-|/grille|"
                  r"palinsesto|parrilla|programacion|programmagids|programmering|tabla|rozklad|rozpis|"
                  r"розклад|programtabl")
INDEPENDENT_TAGS = {"student", "students", "college", "college radio", "university", "university radio", "campus",
                    "campus radio", "community", "community radio", "independent", "non-commercial", "noncommercial",
                    "freeform", "akademickie", "studenckie", "listener supported", "non-profit", "nonprofit"}
INDEPENDENT_NAMES = r"akademick|studenck|student|campus|kampus|college|universit|uniwersyt|community|freies radio|radio libre"
# Words that tell entries of one station apart, not stations.
NOISE = (r"\(.*?\)|\[.*?\]|\b\d{2,3} ?k(bps|bit|b)?\b|\b(mp3|aac\+?|he-?aac|ogg|opus|flac|hls|hd|hq|hi-?fi|https?|"
         r"stream|live|online|low|high|mobile|128|192|320|64|96)\b|\b\d{2,3}[.,]\d ?(fm|mhz)?\b")


def fetch(url, timeout=25):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def directory(country, order, limit):
    query = urllib.parse.urlencode({"countrycode": country, "hidebroken": "true", "order": order,
                                    "reverse": "true", "limit": limit})
    for pause in (0, 20, 60):                               # it is run by volunteers and has its moments
        time.sleep(pause)
        for server in find_stations.SERVERS:
            try:
                return json.loads(fetch(f"https://{server}/json/stations/search?{query}", timeout=40))
            except Exception:
                continue
    sys.exit("radio-browser.info did not answer")


# Words every other station has, and the names listeners give the national channels.
FILLER = {"radio", "radia", "radyo", "fm", "polskie", "polskiego", "polska", "poland", "mojepolskieradio", "pr",
          "program", "programm", "the", "station", "stacja", "net", "pl", "www", "com"}
ALIASES = {"1": "jedynka", "pierwszy": "jedynka", "2": "dwojka", "drugi": "dwojka", "3": "trojka", "trzeci": "trojka",
           "trojka3": "trojka", "4": "czworka", "czwarty": "czworka"}


def key_of(name):
    """One key for every entry of a station: "RMF FM 128 kbps (AAC)", "Radio RMF FM" and "rmf.fm" meet,
    and so do "Polskie Radio Program 2" and "Dwójka"."""
    if re.search(r"[^\W\d_a-z\u00C0-\u024F]", name.lower()):
        # In another script ASCII would keep only the "FM" of it.
        return re.sub(r"\W+", "", re.sub(NOISE, " ", name.lower()))
    words = find_stations.slug(re.sub(NOISE, " ", name.lower())).split("-")
    kept = [word for word in words if word not in FILLER] or words
    # "Antyradio" is "Anty Radio" in the next entry.
    kept = [word[:-5] if word.endswith("radio") and len(word) > 7 else word for word in kept]
    if all(word in ALIASES or word in ALIASES.values() for word in kept):
        kept = list(dict.fromkeys(ALIASES.get(word, word) for word in kept))
    return "".join(kept)


def same_station(key, other):
    """Equal, or a spelling apart: "antyradio"/"anty", "rmfmaxx"/"rmfmaxxx"."""
    if key == other:
        return True
    if min(len(key), len(other)) < 6:
        return False
    return difflib.SequenceMatcher(None, key, other).ratio() >= 0.9


def host_of(url):
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def schedule_family(station):
    hosts = [host_of(station.get("homepage", ""))] + [host_of(url) for url in station["urls"]]
    for source in SCHEDULES:
        if any(host and re.search(source["hosts"], host) for host in hosts):
            return source
        if source.get("names") and re.search(source["names"], station["name"].lower()):
            return source
    return None


def homepage_has_schedule(homepage):
    """True when the page links to something called a schedule. Gives up after ten seconds:
    a "homepage" in the directory is sometimes the stream itself, which never ends."""
    try:
        request = urllib.request.Request(homepage, headers={"User-Agent": USER_AGENT})
        deadline = time.monotonic() + 10
        with urllib.request.urlopen(request, timeout=6) as response:
            if "html" not in response.headers.get("Content-Type", ""):
                return False
            chunks = []
            while len(chunks) < 40 and time.monotonic() < deadline:
                chunk = response.read(16_384)
                if not chunk:
                    break
                chunks.append(chunk)
        page = b"".join(chunks).decode("utf-8", "ignore").lower()
    except Exception:
        return False
    return any(re.search(SCHEDULE_WORDS, link) for link in re.findall(r'href="([^"]{1,200})"', page))


def gather(country, limit):
    """The directory's top entries for a country, folded into stations."""
    entries = {entry["stationuuid"]: entry
               for order in ("clickcount", "votes") for entry in directory(country, order, limit)}
    stations = {}
    for entry in entries.values():
        name = re.sub(r"\s+", " ", entry.get("name") or "").strip()
        url = entry.get("url_resolved") or entry.get("url") or ""
        if not name or not url:
            continue
        station = stations.setdefault(key_of(name), {
            "key": key_of(name), "country": country, "name": name, "clicks": 0, "votes": 0,
            "tags": set(), "urls": [], "best": -1})
        station["clicks"] += entry.get("clickcount") or 0
        station["votes"] = max(station["votes"], entry.get("votes") or 0)
        station["tags"].update(tag.strip().lower() for tag in (entry.get("tags") or "").split(",") if tag.strip())
        if url not in station["urls"]:
            station["urls"].append(url)
        # The station is called what its most-clicked entry is called.
        if (entry.get("clickcount") or 0) > station["best"]:
            station["best"] = entry.get("clickcount") or 0
            station["name"] = re.sub(r"\s+", " ", re.sub(r"\(.*?\)|\[.*?\]", " ", name)).strip() or name
            station["name"] = station["name"][:80]
            if entry.get("state"):
                station["city"] = entry["state"]
        if not station.get("homepage") and (entry.get("homepage") or "").startswith("http"):
            station["homepage"] = entry["homepage"]
    return list(stations.values())


def rank(stations):
    """Popularity is the place in the country's own order, so small countries compare with large ones."""
    by_popularity = sorted(stations, key=lambda s: (s["clicks"], s["votes"]), reverse=True)
    for place, station in enumerate(by_popularity):
        station["place"] = place + 1
        source = schedule_family(station)
        station["schedule"] = ("app" if source.get("reader") else "api") if source else ""
        station["family"] = source["family"] if source else ""
        station["independent"] = bool(station["tags"] & INDEPENDENT_TAGS
                                      or re.search(INDEPENDENT_NAMES, station["name"].lower()))
        station["https"] = any(url.startswith("https://") for url in station["urls"])
    return by_popularity


def mark_variants(ranked, known_keys):
    """"ESKA - Gorąca 20" and "Radio Eska Kraków" are side channels of Eska: a station whose key
    starts with the key of one in the catalog, or of a more popular one, counts for less."""
    seen = [key for key in known_keys if len(key) >= 3]
    for station in ranked:
        station["variant"] = any(station["key"] != key and station["key"].startswith(key) for key in seen)
        if len(station["key"]) >= 3:
            seen.append(station["key"])


def score(station):
    popularity = 10 / math.sqrt(station["place"])          # 10 for the first, 1 for the hundredth
    schedule = {"app": 6, "api": 4, "page": 1.5}.get(station["schedule"], 0)
    # Independent and listened to: the bonus fades for stations hardly anyone in the directory plays.
    heard = min(1, (station["clicks"] + station["votes"] / 50) / 8)
    side_channel = -2 if station.get("variant") else 0
    return popularity + schedule + (3 * heard if station["independent"] else 0) + side_channel


def addresses(url):
    """The ways to reach a stream, safest first: for a plain HTTP address, HTTPS on the
    same port, then HTTPS on the host alone, then the address as the directory has it."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "https":
        return [url]
    if re.fullmatch(r"[\d.]+", parts.hostname or ""):
        return [url]                                        # a bare IP has no certificate
    same_port = urllib.parse.urlunsplit(("https", parts.netloc, parts.path, parts.query, ""))
    bare = urllib.parse.urlunsplit(("https", parts.hostname, parts.path, parts.query, ""))
    return list(dict.fromkeys([same_port, bare, url]))


def probe(station, most=2):
    """Measured streams of a station, best first; at most `most`. HTTP only where HTTPS does not answer."""
    streams = []
    for url in sorted(station["urls"], key=lambda u: not u.startswith("https://")):
        for candidate in addresses(url):
            if any(candidate == stream["url"] for stream in streams):
                break
            fields = find_stations.measure(candidate)
            if fields:
                streams.append({"url": candidate, **fields})
                break
        if len(streams) >= most + 2:
            break
    lossless = lambda s: s["codec"] == "flac"
    if any(stream["url"].startswith("https://") for stream in streams):
        streams = [stream for stream in streams if stream["url"].startswith("https://")]
    streams.sort(key=lambda s: (lossless(s), s.get("bitrate", 0), s["sampleRate"]), reverse=True)
    return streams[:most]


def read_ignored(path):
    """The (country, key) pairs someone has already said no to."""
    try:
        with open(path, encoding="utf-8") as file:
            lines = [line.strip() for line in file if line.strip() and not line.startswith("#")]
    except FileNotFoundError:
        return set()
    return {(line.split(None, 1)[0].upper(), key_of(line.split(None, 1)[1])) for line in lines if " " in line}


def catalog_entry(station, streams):
    genres = sorted(station["tags"] - {"public radio", "public", "polskieradio"}, key=len)[:3]
    homepage = station.get("homepage", "")
    return {
        "id": f"{station['country'].lower()}-{find_stations.slug(station['name'])}",
        "name": station["name"],
        "country": station["country"],
        **({"city": station["city"]} if station.get("city") else {}),
        "genres": genres,
        **({"homepage": homepage} if homepage.startswith("https://") else {}),
        "streams": streams,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--countries", default=DEFAULT_COUNTRIES, help=f"two-letter codes (default {DEFAULT_COUNTRIES})")
    parser.add_argument("--top", type=int, default=25, help="how many candidates to show per country")
    parser.add_argument("--depth", type=int, default=400, help="how many directory entries to read per country and order")
    parser.add_argument("--only", choices=["schedule", "independent", "quality"],
                        help="only candidates with a schedule, only independent ones, or (quality) public broadcasters "
                             "with a known schedule and independent stations, which leaves out the commercial networks")
    parser.add_argument("--no-homepage", action="store_true", help="do not open homepages to look for a schedule page")
    parser.add_argument("--probe", action="store_true", help="open the streams with ffprobe, preferring HTTPS addresses")
    parser.add_argument("--write", action="store_true", help="add the shown candidates whose stream opens (implies --probe)")
    parser.add_argument("--out", help="write every candidate, not just the shown ones, to this JSON file")
    parser.add_argument("--ignored", default="ignored.txt", help="stations never to propose")
    parser.add_argument("--catalog", default=find_stations.CATALOG)
    args = parser.parse_args()

    with open(args.catalog, encoding="utf-8") as file:
        catalog = json.load(file)
    known_keys = {key_of(station["name"]) for station in catalog["stations"]}
    known_ids = {station["id"] for station in catalog["stations"]}
    known_hosts_paths = {urllib.parse.urlsplit(stream["url"])._replace(scheme="", query="").geturl()
                         for station in catalog["stations"] for stream in station["streams"]}

    def known(station):
        if any(same_station(station["key"], key) for key in known_keys):
            return True
        return any(urllib.parse.urlsplit(url)._replace(scheme="", query="").geturl() in known_hosts_paths
                   for url in station["urls"])

    ignored = read_ignored(args.ignored)

    everything, additions = [], []
    for country in [code.strip().upper() for code in args.countries.split(",") if code.strip()]:
        ranked = rank(gather(country, args.depth))
        mark_variants(ranked, known_keys)
        covered = {size: sum(known(s) for s in ranked[:size]) for size in (20, 50, 100)}
        missing = [station for station in ranked
                   if not known(station) and (country, station["key"]) not in ignored]
        if not args.no_homepage:
            # Only where it can change the order: the upper part of the list, without a known API.
            unknown = [s for s in missing[:max(args.top * 3, 60)] if not s["schedule"] and s.get("homepage")]
            with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
                for station, found in zip(unknown, pool.map(lambda s: homepage_has_schedule(s["homepage"]), unknown)):
                    if found:
                        station["schedule"] = "page"
        missing.sort(key=score, reverse=True)
        if args.only == "schedule":
            missing = [s for s in missing if s["schedule"]]
        elif args.only == "independent":
            missing = [s for s in missing if s["independent"]]
        elif args.only == "quality":
            missing = [s for s in missing if s["independent"] or s["schedule"] in ("app", "api")]
        shown = missing[:args.top]
        everything += missing

        in_catalog = sum(1 for station in catalog["stations"] if station["country"] == country)
        print(f"\n== {country}: {in_catalog} in the catalog; of the directory's top 20 / 50 / 100 "
              f"the catalog has {covered[20]} / {covered[50]} / {covered[100]}")
        print(f"   {'score':>5} {'place':>5} {'clicks':>6} {'votes':>6}  {'sched':5} {'ind':3} {'tls':5} name   (~ a side channel of a network)")
        for station in shown:
            streams = probe(station) if (args.probe or args.write) else None
            transport = ("https" if station["https"] else "http") if streams is None else ("ok" if streams else "none")
            print(f"   {score(station):5.1f} {station['place']:5} {station['clicks']:6} {station['votes']:6}  "
                  f"{station['schedule']:5} {'yes' if station['independent'] else '':3} {transport:5} "
                  f"{'~ ' if station['variant'] else ''}{station['name']}" + (f"  [{station['family']}]" if station["family"] else ""))
            if streams:
                station["streams"] = streams
                for stream in streams:
                    quality = f"{stream['codec']} {stream.get('bitrate', '')}".strip()
                    print(f"{'':45}{quality}, {stream['sampleRate']} Hz  {stream['url']}")
                entry = catalog_entry(station, streams)
                if entry["id"] not in known_ids and all(entry["id"] != other["id"] for other in additions):
                    additions.append(entry)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as file:
            json.dump([{**station, "tags": sorted(station["tags"]), "score": round(score(station), 2)}
                       for station in everything], file, ensure_ascii=False, indent=2)
            file.write("\n")
        print(f"\nWrote {len(everything)} candidates to {args.out}")
    if args.write:
        if not additions:
            print("\nNothing with a working stream to add.")
            return
        catalog["stations"].extend(additions)
        with open(args.catalog, "w", encoding="utf-8") as file:
            json.dump(catalog, file, ensure_ascii=False, indent=2)
            file.write("\n")
        print(f"\nAdded {len(additions)} stations to {args.catalog}: {', '.join(s['id'] for s in additions)}")


if __name__ == "__main__":
    main()
