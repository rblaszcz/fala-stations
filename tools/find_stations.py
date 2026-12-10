#!/usr/bin/env python3
"""Finds stations that are missing from the catalog and measures their streams.

Searches the community directory radio-browser.info by name, country or tag,
drops what the catalog already has, and keeps only streams `ffprobe` can open.
An http:// address is tried as https:// first; plain HTTP, which the app
allows, is kept only when that fails.
The format written to the catalog is the one ffprobe measured, not the one
the directory claims.

    tools/find_stations.py --name kampus --country PL          # report
    tools/find_stations.py --country PL --tag student          # by tag
    tools/find_stations.py --name kampus --country PL --write  # add to the catalog

Review the report before --write: the directory is edited by volunteers and
lists relays and duplicates. Afterwards run tools/find_logos.py for the logo.
Needs ffprobe (brew install ffmpeg).
"""
import argparse
import json
import re
import subprocess
import sys
import unicodedata
import urllib.parse
import urllib.request

CATALOG = "stations.json"
USER_AGENT = "station-catalog-tool/0.1"
SERVERS = ["de1.api.radio-browser.info", "de2.api.radio-browser.info", "fi1.api.radio-browser.info"]


def search(params):
    query = urllib.parse.urlencode({**params, "hidebroken": "true", "order": "clickcount", "reverse": "true"})
    for server in SERVERS:
        try:
            request = urllib.request.Request(f"https://{server}/json/stations/search?{query}",
                                             headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)
        except Exception:
            continue
    sys.exit("radio-browser.info did not answer")


def is_trusted(url):
    """False when the server's certificate is expired or wrong: the app refuses it, ffprobe does not look."""
    if not url.startswith("https://"):
        return True
    result = subprocess.run(["curl", "--silent", "--head", "--location", "--max-time", "12", "--output", "/dev/null",
                             "--user-agent", USER_AGENT, "--", url], capture_output=True)
    return result.returncode not in (51, 60)


def measure(url):
    """Returns the catalog's format fields for a stream, or None if the app could not open it."""
    if not is_trusted(url):
        return None
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-user_agent", USER_AGENT, "-select_streams", "a:0",
             "-show_entries", "stream=codec_name,profile,sample_rate,channels,bit_rate,bits_per_raw_sample",
             "-show_entries", "format=bit_rate", "-of", "json", url],
            capture_output=True, text=True, timeout=25)
        info = json.loads(result.stdout)
        stream = info["streams"][0]
    except Exception:
        return None
    name, profile = stream.get("codec_name", ""), stream.get("profile", "")
    codec = {"mp3": "mp3", "flac": "flac", "opus": "opus", "vorbis": "vorbis"}.get(name)
    if name == "aac":
        codec = "he-aac" if "HE" in profile else "aac"
    if not codec:
        return None
    fields = {"codec": codec}
    rate = stream.get("bit_rate") or info.get("format", {}).get("bit_rate")
    if codec != "flac" and rate:
        fields["bitrate"] = round(int(rate) / 1000)
    fields["sampleRate"] = int(stream.get("sample_rate", 44100))
    if codec == "flac":
        fields["bitDepth"] = int(stream.get("bits_per_raw_sample") or 16)
    fields["channels"] = int(stream.get("channels", 2))
    return fields


def secure(url):
    """The address as HTTPS, or None when there is no point trying (a bare IP has no certificate)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "https":
        return url
    if re.fullmatch(r"[\d.]+", parts.hostname or ""):
        return None
    return urllib.parse.urlunsplit(("https", parts.hostname, parts.path, parts.query, ""))


def slug(text):
    plain = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--name", help="part of the station's name")
    parser.add_argument("--country", help="two-letter country code, e.g. PL")
    parser.add_argument("--tag", help="a directory tag, e.g. student, jazz, classical")
    parser.add_argument("--limit", type=int, default=20, help="how many directory entries to look at")
    parser.add_argument("--write", action="store_true", help="add what was found to the catalog")
    parser.add_argument("--catalog", default=CATALOG)
    args = parser.parse_args()
    if not (args.name or args.tag or args.country):
        parser.error("give at least one of --name, --country, --tag")

    with open(args.catalog, encoding="utf-8") as file:
        catalog = json.load(file)
    known_urls = {stream["url"] for station in catalog["stations"] for stream in station["streams"]}
    known_names = {slug(station["name"]) for station in catalog["stations"]}
    known_ids = {station["id"] for station in catalog["stations"]}

    params = {"limit": args.limit}
    if args.name:
        params["name"] = args.name
    if args.country:
        params["countrycode"] = args.country.upper()
    if args.tag:
        params["tag"] = args.tag

    found = {}
    for entry in search(params):
        name = re.sub(r"\s+", " ", entry["name"]).strip()
        key = slug(name)
        if key in known_names:
            print(f"- {name}: already in the catalog")
            continue
        listed = entry.get("url_resolved") or entry.get("url") or ""
        url, fields = None, None
        for candidate in dict.fromkeys(filter(None, [secure(listed), listed])):
            if candidate in known_urls or any(candidate == s["url"] for st in found.values() for s in st["streams"]):
                break
            fields = measure(candidate)
            if fields:
                url = candidate
                break
        else:
            print(f"- {name}: {listed} did not open")
        if not url:
            continue
        country = (entry.get("countrycode") or args.country or "").upper()
        station = found.setdefault(key, {
            "id": f"{country.lower()}-{key}",
            "name": name,
            "country": country,
            **({"city": entry["state"]} if entry.get("state") else {}),
            "genres": [tag.strip() for tag in (entry.get("tags") or "").split(",") if tag.strip()][:3],
            **({"homepage": entry["homepage"]} if (entry.get("homepage") or "").startswith("https://") else {}),
            "streams": [],
        })
        station["streams"].append({"url": url, **fields})
        quality = f"{fields['codec']} {fields.get('bitrate', '')}".strip()
        print(f"+ {name}: {quality}, {fields['sampleRate']} Hz  {url}")

    additions = [station for station in found.values() if station["id"] not in known_ids]
    if not additions:
        print("Nothing new to add.")
        return
    if args.write:
        catalog["stations"].extend(additions)
        with open(args.catalog, "w", encoding="utf-8") as file:
            json.dump(catalog, file, ensure_ascii=False, indent=2)
            file.write("\n")
        print(f"Added {len(additions)} stations to {args.catalog}: {', '.join(s['id'] for s in additions)}")
    else:
        print(json.dumps(additions, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
