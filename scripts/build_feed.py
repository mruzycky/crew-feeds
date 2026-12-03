"""Build the crew's morning feed: weather + headlines -> feed/today.md.

Runs in GitHub Actions before TARS's 4:47am brief. Standard library only.
Every source is optional: if one fails, the feed says so and keeps going.
"""
import datetime as dt
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ET_TZ = ZoneInfo("America/New_York")
UA = "crew-feeds (github.com/mruzycky; personal morning brief)"
HOURS_BACK = 36
PER_SECTION = 5

PLACES = {
    "Elkridge, MD": (39.2126, -76.7136),
    "Glenelg HS (Glenwood, MD)": (39.2717, -76.9900),
}

FEEDS = [
    ("Top", "NPR", "https://feeds.npr.org/1001/rss.xml"),
    ("Top", "BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("Politics", "NPR", "https://feeds.npr.org/1014/rss.xml"),
    ("Health", "STAT", "https://www.statnews.com/feed/"),
    ("Health", "NPR", "https://feeds.npr.org/1128/rss.xml"),
    ("Sports", "NPR", "https://feeds.npr.org/1055/rss.xml"),
    ("Sports", "CBS Sports", "https://www.cbssports.com/rss/headlines/"),
    ("Sports", "Yahoo Sports", "https://sports.yahoo.com/rss/"),
]

errors = []


def get(url, accept="*/*"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def get_json(url):
    return json.loads(get(url, "application/geo+json"))


# ---------- weather ----------

def wind_mph(s):
    nums = [int(n) for n in re.findall(r"\d+", s or "")]
    return max(nums) if nums else 0


def wind_chill(t, v):
    if t > 50 or v <= 3:
        return None
    return round(35.74 + 0.6215 * t - 35.75 * v**0.16 + 0.4275 * t * v**0.16)


def heat_index(t, rh):
    if t < 80 or rh is None:
        return None
    hi = (-42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh
          - 0.00683783 * t * t - 0.05481717 * rh * rh + 0.00122874 * t * t * rh
          + 0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh)
    return round(hi)


def points(lat, lon):
    return get_json(f"https://api.weather.gov/points/{lat},{lon}")["properties"]


def daily_lines(name, lat, lon):
    periods = get_json(points(lat, lon)["forecast"])["properties"]["periods"][:3]
    out = [f"### {name}"]
    for p in periods:
        pop = (p.get("probabilityOfPrecipitation") or {}).get("value")
        pop = f" · precip {pop}%" if pop else ""
        out.append(
            f"- **{p['name']}**: {p['temperature']}°{p['temperatureUnit']} · "
            f"{p['shortForecast']} · wind {p['windSpeed']} {p['windDirection']}{pop}"
        )
        out.append(f"  - {p['detailedForecast']}")
    return out


def glenelg_window(lat, lon, today):
    """Hourly 2-7pm at Glenelg with athletic-trainer flags."""
    hourly = get_json(points(lat, lon)["forecastHourly"])["properties"]["periods"]
    rows, flags = [], set()
    for p in hourly:
        start = dt.datetime.fromisoformat(p["startTime"]).astimezone(ET_TZ)
        if start.date() != today or not 14 <= start.hour <= 19:
            continue
        t = p["temperature"]
        v = wind_mph(p.get("windSpeed"))
        rh = (p.get("relativeHumidity") or {}).get("value")
        pop = (p.get("probabilityOfPrecipitation") or {}).get("value") or 0
        wc, hi = wind_chill(t, v), heat_index(t, rh)
        feel = ""
        if wc is not None:
            feel = f" · wind chill {wc}°"
            if wc < 25:
                flags.add("🥶 wind chill under 25°F")
        if hi is not None:
            feel = f" · heat index {hi}°"
            if hi > 90:
                flags.add("🔥 heat index over 90°F")
        if "thunder" in p["shortForecast"].lower():
            flags.add("⚡ thunderstorms in the forecast")
        rows.append(
            f"| {start.strftime('%-I%p').lower()} | {t}°{feel} | {p['shortForecast']} | "
            f"{p.get('windSpeed', '')} | {pop}% |"
        )
    if not rows:
        return ["### Glenelg 2–7pm", "- Hourly window not available yet."]
    return (["### Glenelg 2–7pm (hourly)",
             f"- Flags: {'; '.join(sorted(flags)) if flags else 'none'}",
             "", "| Time | Temp | Sky | Wind | Precip |", "|---|---|---|---|---|"] + rows)


# ---------- headlines ----------

def parse_items(xml_bytes):
    root = ET.fromstring(xml_bytes)
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = item.findtext("pubDate")
        try:
            when = parsedate_to_datetime(pub) if pub else None
        except (TypeError, ValueError):
            when = None
        if title and link:
            yield title, link, when


def headlines(now):
    cutoff = now - dt.timedelta(hours=HOURS_BACK)
    sections = {}
    for section, outlet, url in FEEDS:
        try:
            items = list(parse_items(get(url)))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{outlet} {section} feed: {type(e).__name__}")
            continue
        dated = [w for *_, w in items if w]
        print(f"[feed] {outlet} {section}: {len(items)} items, newest {max(dated) if dated else 'n/a'}")
        if not items:
            errors.append(f"{outlet} {section} feed: no items")
            continue
        bucket = sections.setdefault(section, [])
        seen = {t.lower() for t, *_ in bucket}
        for title, link, when in items:
            if when and when < cutoff:
                continue
            if title.lower() in seen:
                continue
            seen.add(title.lower())
            bucket.append((title, outlet, link, when))
    out = []
    for section in ["Top", "Politics", "Health", "Sports"]:
        items = sorted(sections.get(section, []),
                       key=lambda x: x[3] or now, reverse=True)[:PER_SECTION]
        out.append(f"### {section}")
        if not items:
            out.append("- (nothing in the last 36 hours)")
        for title, outlet, link, when in items:
            stamp = when.astimezone(ET_TZ).strftime("%a %-I:%M%p").lower() if when else "?"
            out.append(f"- {title} · [{outlet}]({link}) · {stamp}")
    return out


# ---------- main ----------

def main():
    now = dt.datetime.now(dt.timezone.utc)
    today = now.astimezone(ET_TZ).date()
    lines = [
        "---",
        f"date: {today.isoformat()}",
        f"generated_utc: {now.strftime('%Y-%m-%dT%H:%MZ')}",
        "sources: National Weather Service (api.weather.gov), NPR, BBC, STAT, CBS Sports, Yahoo Sports RSS",
        "---",
        f"# Crew feed · {today.strftime('%A, %b %-d, %Y')}",
        "",
        "## Weather",
    ]
    for name, (lat, lon) in PLACES.items():
        try:
            if name.startswith("Glenelg"):
                lines += glenelg_window(lat, lon, today)
            else:
                lines += daily_lines(name, lat, lon)
        except Exception as e:  # noqa: BLE001
            errors.append(f"weather {name}: {type(e).__name__}")
        lines.append("")
    lines += ["## Headlines (last 36 hours, newest first)"] + headlines(now) + [""]
    lines.append("## Source status")
    if not errors:
        lines.append("- All sources OK")
    lines += [f"- Couldn't reach: {e}" for e in errors]

    out = Path(__file__).resolve().parent.parent / "feed" / "today.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(l for l in lines if l is not None).rstrip() + "\n", encoding="utf-8")
    print(out.read_text(encoding="utf-8"))
    # Fail the run (and email Mike) only if everything failed.
    if len(errors) >= len(FEEDS) + len(PLACES):
        raise SystemExit("All sources failed")


if __name__ == "__main__":
    main()
