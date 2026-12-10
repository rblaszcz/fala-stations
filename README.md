# Fala stations

The station list of Fala, an internet radio app. The app downloads it once a day from
<https://rblaszcz.github.io/fala-stations/v1/stations.json>.

This repository holds addresses only. Streams, logos and schedules stay with the
broadcasters and belong to them. To suggest a station, or to have one corrected or removed, [open an issue](https://github.com/rblaszcz/fala-stations/issues/new/choose).

## What belongs here

The stations people know and listen to in each country, public and commercial, and gems
beside them: student, community, listener-supported and carefully curated stations. Each in
the best sound it offers. Anonymous web streams that only rank high in a directory do not.

## How it stays current

| When | What |
|---|---|
| a change to `stations.json` or `schedules.json` on `main` | their form is checked and the catalog is published, with a version number that only grows |
| daily | every stream, logo and schedule is opened; `health.json` keeps the result. What has failed for three days goes to the issue "Broken addresses", and a pull request proposes new stream addresses |
| Mondays | the issue "Stations to consider" lists popular and independent stations the catalog lacks |

Nothing from the public directory [radio-browser.info](https://www.radio-browser.info)
enters the catalog without a person accepting it.

## Adding stations

```sh
tools/find_stations.py --name kampus --country PL          # look
tools/find_stations.py --name kampus --country PL --write  # add, with the measured format
tools/find_logos.py --only pl-radio-kampus --write         # its logo (macOS)
tools/find_accents.py --write                              # the colour of its logo
tools/find_schedule_pages.py --write                       # its schedule as a page to read
tools/validate.py
```

A station that should not be proposed again goes to `ignored.txt`. The tools need
Python 3 and `ffprobe` (`brew install ffmpeg`).

## An entry

```json
{
  "id": "gb-bbc-radio-6-music",
  "name": "BBC Radio 6 Music",
  "country": "GB",
  "city": "London",
  "genres": [
    "alternative",
    "indie",
    "rock"
  ],
  "homepage": "https://www.bbc.co.uk/sounds",
  "programSource": {
    "type": "bbc",
    "service": "bbc_6music"
  },
  "streams": [
    {
      "url": "https://as-hls-ww-live.akamaized.net/pool_81827798/live/ww/bbc_6music/bbc_6music.isml/bbc_6music-audio%3d320000.norewind.m3u8",
      "codec": "aac",
      "bitrate": 320,
      "sampleRate": 48000,
      "channels": 2
    }
  ],
  "artworkURL": "https://sounds.files.bbci.co.uk/3.12.0/networks/bbc_6music/blocks-colour_600x600.png"
}
```

`id`, `name`, `country`, `genres` and `streams` are required. Never change an `id`:
listeners' favourites refer to it. `programSource` names a schedule the app can read,
`schedulePage` one for people to read.
`fala-asset:` logos are shipped inside the app.

## Schedules

`schedules.json` describes how to read a broadcaster's public schedule, if it is JSON. A
station refers to it by name and fills in the names in braces: `{"type": "orf", "station": "oe1"}`.
`tools/schedules.py` shows what each says now.

| Field | |
|---|---|
| `url` | `{yyyy}`, `{MM}` and `{dd}` stand for today, in `timeZone` |
| `entries` | the way to the programmes; several paths are joined |
| `title`, `start` | required; for these and those below, the first path that finds something counts |
| `end` or `duration` | without either, a programme lasts until the next one starts |
| `hosts`, `image` | optional |
| `imageURL` | the full address, where `{image}` stands for what `image` found |

A path goes step by step, with dots between: a key, a place in a list (`0`), every item (`*`),
or the items with a certain value (`[channel=Rai Radio 1]`). Times may be ISO 8601, seconds or
milliseconds since 1970, `/Date(…)/`, or a time of day.

The types `polskieradio`, `radiokampus`, `radiofrance`, `bbc` and `nts` are read by code in the app.
