#!/usr/bin/env python3
"""Opens every stream, logo and schedule in the catalog and keeps track of what stopped working.

    tools/check_catalog.py                          # check, update health.json, print a report
    tools/check_catalog.py --fix --report report.md # also repair stations.json where possible

A server has bad days, and some broadcasters refuse listeners abroad, where this
runs. So an address counts as broken only when it has opened from here before
and has now failed on DAYS days in a row. health.json remembers both.

--fix looks up the station in radio-browser.info and swaps a broken stream for
one that opens there, or drops it when the station has another that works. The
directory is edited by volunteers: listen to the new address before accepting it.
Needs ffprobe.
"""
import argparse
import concurrent.futures
import datetime
import json
import sys
import urllib.request

import discover_stations
import find_stations
import schedules

DAYS = 3
# More failures than this at once means the network here is at fault, not the stations.
OUTAGE = 0.4


def schedule_url(source):
    """None for a schedule that cannot be checked with a plain request. A described schedule
    keeps its description, so that health.json has one name for it whatever the day."""
    described = schedules.load()
    if source["type"] in described:
        return json.dumps(source, ensure_ascii=False, sort_keys=True)
    return {"polskieradio": "https://apipr.polskieradio.pl/api/schedule?Program={program}",
            "radiofrance": "https://api.radiofrance.fr/livemeta/live/{station}/{player}",
            "bbc": "https://rms.api.bbc.co.uk/v2/broadcasts/poll/{service}",
            "nts": "https://www.nts.live/api/v2/live"}.get(source["type"], "").format(**source) or None


def opens(kind, url):
    source = schedules.expand(json.loads(url), schedules.load()) if url.startswith("{") else None
    if source:
        url = schedules.address(source)
    for _ in range(2):
        try:
            if kind == "stream":
                if find_stations.measure(url):
                    return True
                continue
            request = urllib.request.Request(url, headers={"User-Agent": find_stations.USER_AGENT})
            with urllib.request.urlopen(request, timeout=20) as response:
                if kind == "schedule":
                    answer = json.load(response)
                    # Answering is not enough: the programmes must be where the description says.
                    if schedules.read(source, answer) if source else answer:
                        return True
                elif response.headers.get("Content-Type", "").startswith("image/") and response.read(100):
                    return True
        except Exception:
            continue
    return False


def entries(catalog):
    """(kind, address) -> the stations using it."""
    found = {}
    for station in catalog["stations"]:
        addresses = [("stream", stream["url"]) for stream in station["streams"]]
        if station.get("artworkURL", "").startswith("http"):
            addresses.append(("logo", station["artworkURL"]))
        if station.get("programSource") and schedule_url(station["programSource"]):
            addresses.append(("schedule", schedule_url(station["programSource"])))
        for address in addresses:
            found.setdefault(address, []).append(station["id"])
    return found


def repair(catalog, broken):
    """Changes the stations with a broken stream; returns a line about each."""
    notes, directories = [], {}
    for station in catalog["stations"]:
        dead = [stream for stream in station["streams"] if stream["url"] in broken]
        if not dead:
            continue
        country, key = station["country"], discover_stations.key_of(station["name"])
        if country not in directories:
            try:
                directories[country] = discover_stations.gather(country, 400)
            except SystemExit:                              # the directory is down; the check still counts
                directories[country] = []
        listed = {stream["url"] for stream in station["streams"]}
        urls = [url for other in directories[country] if discover_stations.same_station(key, other["key"])
                for url in other["urls"] if url not in listed]
        fresh = [s for s in discover_stations.probe({"urls": urls}, most=len(dead)) if s["url"] not in listed]
        alive = [stream for stream in station["streams"] if stream["url"] not in broken]
        if not fresh and not alive:
            notes.append(f"{station['id']}: no working address found, left as it is")
            continue
        station["streams"] = alive + fresh
        notes += [f"{station['id']}: removed {stream['url']}" for stream in dead]
        notes += [f"{station['id']}: added {stream['url']}" for stream in fresh]
    return notes


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--fix", action="store_true", help="repair broken streams in stations.json")
    parser.add_argument("--report", help="write what is broken to this file; empty when nothing is")
    args = parser.parse_args()
    with open("stations.json", encoding="utf-8") as file:
        catalog = json.load(file)
    try:
        with open("health.json", encoding="utf-8") as file:
            health = json.load(file)
    except FileNotFoundError:
        health = {"opened": [], "failing": {}}

    used = entries(catalog)
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        results = dict(zip(used, pool.map(lambda address: opens(*address), used)))
    failed = [address for address, ok in results.items() if not ok]
    print(f"{len(results)} addresses, {len(failed)} did not open")

    today = datetime.date.today()
    before = set(health["opened"])
    if sum(url in before for _, url in failed) > OUTAGE * max(1, len(before)):
        sys.exit("Too many failures at once: the network here is probably at fault. Nothing recorded.")
    opened = {url for (_, url), ok in results.items() if ok or url in before}
    failing = {url: {"kind": kind, "stations": used[kind, url],
                     "since": health["failing"].get(url, {}).get("since", today.isoformat())}
               for kind, url in failed}
    with open("health.json", "w", encoding="utf-8") as file:
        json.dump({"checked": today.isoformat(), "failing": dict(sorted(failing.items())), "opened": sorted(opened)},
                  file, ensure_ascii=False, indent=2)
        file.write("\n")

    broken = {url: entry for url, entry in failing.items()
              if url in opened and (today - datetime.date.fromisoformat(entry["since"])).days >= DAYS - 1}
    lines = [f"{entry['kind']} since {entry['since']}: {', '.join(entry['stations'])}  {url}"
             for url, entry in sorted(broken.items(), key=lambda item: item[1]["kind"], reverse=True)]
    for url, entry in failing.items():
        if url not in broken:
            print(f"not counted yet: {entry['kind']} {', '.join(entry['stations'])}  {url}")
    if args.fix and any(entry["kind"] == "stream" for entry in broken.values()):
        notes = repair(catalog, broken)
        with open("stations.json", "w", encoding="utf-8") as file:
            json.dump(catalog, file, ensure_ascii=False, indent=2)
            file.write("\n")
        lines += ["", "Proposed changes:"] + notes
    report = "\n".join(lines)
    print(report or "Nothing is broken.")
    if args.report:
        with open(args.report, "w", encoding="utf-8") as file:
            file.write(report)


if __name__ == "__main__":
    main()
