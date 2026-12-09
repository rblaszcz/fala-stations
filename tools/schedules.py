#!/usr/bin/env python3
"""The schedules described in schedules.json.

A station says {"type": "orf", "station": "oe1"}; schedules.json says how to read any
ORF schedule, with {station} where the station's own value goes. Publishing puts the
two together, so the app gets a complete description ("type": "json") with each station.

    tools/schedules.py            # what every described schedule says now
    tools/schedules.py at-oe1     # one station

The paths are explained in the README. The app has its own reader (JSONSchedule.swift);
this one only finds titles and start times, to notice when an answer changes shape.
"""
import datetime
import json
import re
import sys
import urllib.request
import zoneinfo

import find_stations


def load(path="schedules.json"):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def fields(description):
    """The names a station has to fill in."""
    return set(re.findall(r"\{(\w+)\}", json.dumps(description))) - {"yyyy", "MM", "dd", "image"}


def expand(source, schedules):
    """A station's `programSource` as the app reads it."""
    description = schedules.get(source["type"])
    if not description:
        return source

    def fill(value):
        if isinstance(value, list):
            return [fill(item) for item in value]
        for field in fields(description):
            value = value.replace("{%s}" % field, str(source[field]))
        return value

    return {"type": "json", **{key: fill(value) for key, value in description.items()}}


def address(source):
    today = datetime.datetime.now(zoneinfo.ZoneInfo(source.get("timeZone", "UTC")))
    return (source["url"].replace("{yyyy}", f"{today:%Y}").replace("{MM}", f"{today:%m}").replace("{dd}", f"{today:%d}"))


def values(path, value):
    found = [value]
    for step in re.findall(r"\[[^\]]*\]|[^.]+", path):
        after = []
        for item in found:
            if step == "*":
                after += item if isinstance(item, list) else list(item.values()) if isinstance(item, dict) else []
            elif step.startswith("["):
                key, wanted = step[1:-1].split("=", 1)
                after += [i for i in item if isinstance(i, dict) and str(i.get(key)) == wanted] if isinstance(item, list) else []
            elif isinstance(item, list):
                after += [item[int(step)]] if step.isdigit() and int(step) < len(item) else []
            elif isinstance(item, dict) and step in item:
                after.append(item[step])
        found = after
    return found


def first(paths, value):
    for path in [paths] if isinstance(paths, str) else paths or []:
        for found in values(path, value):
            if found not in (None, ""):
                return found
    return None


def read(source, answer):
    """(start, title) of every programme, as the broadcaster wrote them."""
    paths = [source["entries"]] if isinstance(source["entries"], str) else source["entries"]
    entries = [entry for path in paths for entry in values(path, answer)]
    return [(first(source["start"], entry), first(source["title"], entry)) for entry in entries
            if first(source["start"], entry) and first(source["title"], entry)]


def main():
    schedules = load()
    with open("stations.json", encoding="utf-8") as file:
        stations = json.load(file)["stations"]
    for station in stations:
        source = station.get("programSource") or {}
        if source.get("type") not in schedules or (len(sys.argv) > 1 and station["id"] not in sys.argv[1:]):
            continue
        source = expand(source, schedules)
        try:
            request = urllib.request.Request(address(source), headers={"User-Agent": find_stations.USER_AGENT})
            with urllib.request.urlopen(request, timeout=20) as response:
                programmes = read(source, json.load(response))
            print(f"{station['id']}: {len(programmes)} programmes, the last {programmes[-1] if programmes else '-'}")
        except Exception as error:
            print(f"{station['id']}: {error}")


if __name__ == "__main__":
    main()
