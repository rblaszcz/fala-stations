#!/usr/bin/env python3
"""Reports what each catalog stream says about the song or programme on air.

Connects to every stream the way the app does (asking for ICY metadata) and
prints the first title it sends:

    icy     the stream carries titles (shown, or "(empty)" when the field is blank)
    no-icy  the server does not interleave metadata
    HLS     a segmented stream, which has no ICY metadata at all
    error   the server refused or timed out

    tools/probe_metadata.py [catalog.json]
"""
import json, sys, urllib.request, concurrent.futures as cf, re
cat = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "stations.json"))
def probe(st):
    out = []
    for s in st["streams"]:
        u = s["url"]
        if ".m3u8" in u:
            out.append((st["id"], s["codec"], "HLS", "")); continue
        try:
            req = urllib.request.Request(u, headers={"Icy-MetaData": "1", "User-Agent": "station-catalog-tool/0.1"})
            r = urllib.request.urlopen(req, timeout=12)
            mi = r.headers.get("icy-metaint")
            if not mi:
                out.append((st["id"], s["codec"], "no-icy", "")); r.close(); continue
            mi = int(mi); title = None
            for _ in range(2):
                r.read(mi); n = r.read(1)[0] * 16
                if n:
                    m = re.search(rb"StreamTitle='(.*?)';", r.read(n), re.S)
                    if m: title = m.group(1).decode("utf-8", "replace"); break
            r.close()
            out.append((st["id"], s["codec"], "icy", title if title else "(empty)"))
        except Exception as e:
            out.append((st["id"], s["codec"], "error", str(e)[:60]))
    return out
with cf.ThreadPoolExecutor(12) as ex:
    for rows in ex.map(probe, cat["stations"]):
        for r in rows: print(" | ".join(r), flush=True)
