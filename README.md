# Fala stations

The station list of Fala, an internet radio app. The app downloads it once a day from
<https://rblaszcz.github.io/fala-stations/v1/stations.json>.

This repository holds addresses only. Streams, logos and schedules stay with the
broadcasters and belong to them. To have a station corrected or removed, open an issue.

## How it stays current

| When | What |
|---|---|
| a change to `stations.json` on `main` | its form is checked and it is published, with a version number that only grows |
| daily | every stream, logo and schedule is opened; `health.json` keeps the result. What has failed for three days goes to the issue "Broken addresses", and a pull request proposes new stream addresses |
| Mondays | the issue "Stations to consider" lists popular and independent stations the catalog lacks |

Nothing from the public directory [radio-browser.info](https://www.radio-browser.info)
enters the catalog without a person accepting it.

## Adding stations

```sh
tools/find_stations.py --name kampus --country PL          # look
tools/find_stations.py --name kampus --country PL --write  # add, with the measured format
tools/find_logos.py --only pl-radio-kampus --write         # its logo (macOS)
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
listeners' favourites refer to it. `programSource` names a schedule the app can read.
`fala-asset:` logos are shipped inside the app.
