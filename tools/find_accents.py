#!/usr/bin/env python3
"""Gives stations the colour of their logo.

The app tints the player with `accentHex`. This takes the most prominent colour of
each station's logo: neither white, black nor grey, unless the logo has nothing else.

    tools/find_accents.py              # report for stations without accentHex
    tools/find_accents.py --write      # store the colours
    tools/find_accents.py --only us-kexp --write

Needs ffmpeg.
"""
import argparse
import colorsys
import concurrent.futures
import json
import subprocess
import urllib.request

SIDE = 48
# A logo in black and white gets a quiet blue-grey, which suits both themes.
NEUTRAL = "#4B5563"


def pixels(url):
    """The logo as SIDE x SIDE pixels of (r, g, b, a)."""
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) station-catalog-tool/0.1"})
    with urllib.request.urlopen(request, timeout=20) as response:
        picture = response.read(8_000_000)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-frames:v", "1", "-vf", f"scale={SIDE}:{SIDE}:flags=area",
                          "-f", "rawvideo", "-pix_fmt", "rgba", "pipe:1"], input=picture, capture_output=True, timeout=30).stdout
    if len(raw) != SIDE * SIDE * 4:
        raise ValueError("not a picture ffmpeg can read")
    return [tuple(raw[i:i + 4]) for i in range(0, len(raw), 4)]


def accent(picture):
    visible = [(r, g, b) for r, g, b, a in picture if a > 127]
    if not visible:
        raise ValueError("the logo is empty")
    bins = {}
    for r, g, b in visible:
        hue, saturation, value = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if saturation < 0.3 or value < 0.2:
            continue
        # Twenty-four hues, overlapping a little so that one colour is not split between two.
        for place in {int(hue * 24) % 24, int(hue * 24 + 0.5) % 24}:
            weight, *total = bins.get(place, (0, 0, 0, 0))
            share = saturation * value
            bins[place] = (weight + share, total[0] + r * share, total[1] + g * share, total[2] + b * share)
    if not bins:
        return NEUTRAL
    weight, *total = max(bins.values())
    if weight < 0.03 * len(visible):
        return NEUTRAL
    hue, saturation, value = colorsys.rgb_to_hsv(*(part / weight / 255 for part in total))
    # White text is drawn on it: a pale colour is deepened.
    red, green, blue = colorsys.hsv_to_rgb(hue, max(saturation, 0.45), min(max(value, 0.4), 0.88))
    return "#%02X%02X%02X" % tuple(round(part * 255) for part in (red, green, blue))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", default="", help="comma-separated station ids; these are measured anew")
    parser.add_argument("--write", action="store_true", help="store the colours in the catalog")
    args = parser.parse_args()
    with open("stations.json", encoding="utf-8") as file:
        catalog = json.load(file)
    only = set(filter(None, args.only.split(",")))
    wanted = [station for station in catalog["stations"] if station.get("artworkURL", "").startswith("http")
              and (station["id"] in only if only else "accentHex" not in station)]

    def measure(station):
        try:
            return accent(pixels(station["artworkURL"])), None
        except Exception as error:
            return None, error

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for station, (colour, error) in zip(wanted, pool.map(measure, wanted)):
            print(f"{station['id']}: {colour or error}")
            if colour:
                station["accentHex"] = colour
    if args.write:
        with open("stations.json", "w", encoding="utf-8") as file:
            json.dump(catalog, file, ensure_ascii=False, indent=2)
            file.write("\n")


if __name__ == "__main__":
    main()
