#!/usr/bin/env python3
"""Checks the form of the catalog without touching the network.

    tools/validate.py                      # check stations.json
    tools/validate.py --publish 7 out.json # check, then write it with "version": 7
"""
import json
import re
import sys

import schedules

CODECS = {"mp3", "aac", "he-aac", "opus", "vorbis", "flac"}
# The schedules the app reads with code of its own, and the fields each needs.
# All others are described in schedules.json.
SOURCES = {"polskieradio": {"program": int}, "radiokampus": {}, "radiofrance": {"station": int, "player": str},
           "bbc": {"service": str}, "nts": {"channel": int}}


def problems(catalog, described):
    for name, description in described.items():
        if name in SOURCES or name == "json":
            yield f"schedules.json: {name} is the name of a schedule the app already knows"
        for field in ("url", "entries", "title", "start"):
            if not description.get(field):
                yield f"schedules.json: {name} needs {field}"
        unknown = set(description) - {"url", "timeZone", "entries", "title", "start", "end", "duration", "hosts", "image", "imageURL"}
        if unknown:
            yield f"schedules.json: {name} has unknown fields {', '.join(sorted(unknown))}"
    stations, seen = catalog.get("stations") or [], set()
    if not stations:
        yield "no stations"
    for station in stations:
        name = station.get("id") or station.get("name") or "a station without an id"
        if not re.fullmatch(r"[a-z]{2}-[a-z0-9-]+", station.get("id") or ""):
            yield f"{name}: id must look like pl-radio-kampus"
        if name in seen:
            yield f"{name}: id used twice"
        seen.add(name)
        if not station.get("name"):
            yield f"{name}: no name"
        if not re.fullmatch(r"[A-Z]{2}", station.get("country") or ""):
            yield f"{name}: country must be a two-letter code"
        if not isinstance(station.get("genres"), list):
            yield f"{name}: genres must be a list"
        if "homepage" in station and not re.match(r"https?://", station["homepage"]):
            yield f"{name}: homepage is not a web address"
        if "schedulePage" in station and not re.match(r"https?://", station["schedulePage"]):
            yield f"{name}: schedulePage is not a web address"
        if "artworkURL" in station and not re.match(r"https?://|fala-asset:", station["artworkURL"]):
            yield f"{name}: artworkURL is not a web address"
        if "accentHex" in station and not re.fullmatch(r"#[0-9A-Fa-f]{6}", station["accentHex"]):
            yield f"{name}: accentHex must look like #E4002B"
        if not station.get("streams"):
            yield f"{name}: no streams"
        for stream in station.get("streams") or []:
            if not re.match(r"https?://\S+$", stream.get("url") or ""):
                yield f"{name}: a stream without a web address"
            if stream.get("codec") not in CODECS:
                yield f"{name}: unknown codec {stream.get('codec')}"
            for field in ("sampleRate", "channels"):
                if not isinstance(stream.get(field), int):
                    yield f"{name}: {field} must be a whole number"
            if "bitrate" in stream and not isinstance(stream["bitrate"], int):
                yield f"{name}: bitrate must be a whole number"
        source = station.get("programSource")
        if source:
            fields = SOURCES.get(source.get("type"))
            if source.get("type") in described:
                fields = {field: (str, int) for field in schedules.fields(described[source["type"]])}
            if fields is None:
                yield f"{name}: unknown programSource {source.get('type')}"
            for field, kind in (fields or {}).items():
                if not isinstance(source.get(field), kind):
                    yield f"{name}: programSource needs {field}"


def main():
    with open("stations.json", encoding="utf-8") as file:
        catalog = json.load(file)
    described = schedules.load()
    found = list(problems(catalog, described))
    if found:
        sys.exit("\n".join(found))
    print(f"{len(catalog['stations'])} stations, all well formed")
    if len(sys.argv) == 4 and sys.argv[1] == "--publish":
        for station in catalog["stations"]:
            if station.get("programSource"):
                station["programSource"] = schedules.expand(station["programSource"], described)
        with open(sys.argv[3], "w", encoding="utf-8") as file:
            json.dump({"version": int(sys.argv[2]), **catalog}, file, ensure_ascii=False, indent=2)
            file.write("\n")


if __name__ == "__main__":
    main()
