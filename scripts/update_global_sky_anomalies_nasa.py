#!/usr/bin/env python3
"""Refresh the public 100-record NASA/JPL CNEOS fireball snapshot."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path("global-sky-anomalies-x5/nasa-fireballs.json")
API = "https://ssd-api.jpl.nasa.gov/fireball.api"
USER_AGENT = "GLOBAL-SKY-ANOMALIES-X5/1.0 (+https://github.com/Tmik407/tmik407.github.io)"


def number(value):
    if value in (None, ""):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def signed_coordinate(value, direction):
    value = number(value)
    if value is None:
        return None
    direction = (direction or "").upper()
    if direction in ("S", "W"):
        return -abs(value)
    if direction in ("N", "E"):
        return abs(value)
    return value


def stable_id(date_utc, lat, lon):
    raw = f"{date_utc}|{lat}|{lon}".encode("utf-8")
    return "CNEOS-" + hashlib.sha256(raw).hexdigest()[:16]


def main():
    query = urllib.parse.urlencode({"limit": "100", "vel-comp": "true"})
    request = urllib.request.Request(
        API + "?" + query,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    # One request per scheduled run; GitHub Actions retries are deliberately not
    # implemented here to respect the JPL SSD/CNEOS fair-use policy.
    with urllib.request.urlopen(request, timeout=45) as response:
        payload = json.loads(response.read().decode("utf-8"))

    signature = payload.get("signature") or {}
    version = str(signature.get("version", ""))
    if version != "1.2":
        raise SystemExit(f"Unsupported NASA/JPL API version: {version!r}; expected 1.2")

    fields = payload.get("fields")
    rows = payload.get("data")
    if not isinstance(fields, list) or not isinstance(rows, list):
        raise SystemExit("NASA/JPL response is missing fields/data arrays")
    index = {name: i for i, name in enumerate(fields)}

    def field(row, name):
        i = index.get(name)
        return row[i] if i is not None and i < len(row) else None

    events = []
    for row in rows:
        if not isinstance(row, list) or len(row) < len(fields):
            raise SystemExit("Malformed NASA/JPL record: field count mismatch")
        date_raw = field(row, "date")
        if not date_raw:
            continue
        stamp = dt.datetime.strptime(date_raw, "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
        date_utc = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
        lat = signed_coordinate(field(row, "lat"), field(row, "lat-dir"))
        lon = signed_coordinate(field(row, "lon"), field(row, "lon-dir"))
        if lat is not None and not -90 <= lat <= 90:
            lat = None
        if lon is not None and not -180 <= lon <= 180:
            lon = None
        if lat is None or lon is None:
            lat = lon = None

        vx, vy, vz = (number(field(row, key)) for key in ("vx", "vy", "vz"))
        velocity = math.sqrt(vx * vx + vy * vy + vz * vz) if None not in (vx, vy, vz) else None
        energy = number(field(row, "energy"))
        impact = number(field(row, "impact-e"))
        events.append({
            "id": stable_id(date_utc, lat, lon),
            "date_utc": date_utc,
            "latitude": lat,
            "longitude": lon,
            "altitude_km": number(field(row, "alt")),
            "radiated_energy_1e10_j": energy,
            "estimated_impact_energy_kt": impact,
            "velocity_km_s": round(velocity, 3) if velocity is not None else None,
            "source": "NASA/JPL CNEOS Fireball Data API",
            "source_url": "https://cneos.jpl.nasa.gov/fireballs/",
            "status": "Senzorový záznam NASA/JPL – samostatné ověření není součástí tohoto importu",
            "coordinates_precision": "souřadnice převzaté ze zdroje" if lat is not None else None,
        })

    events.sort(key=lambda event: event["date_utc"], reverse=True)
    source_count = int(payload.get("count", len(events)))
    if not events:
        raise SystemExit("NASA/JPL returned no events; keeping the previous snapshot")
    if len(events) < 50:
        raise SystemExit(f"Safety check failed: only {len(events)} records returned; keeping previous snapshot")

    document = {
        "schema_version": 1,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "source": "NASA/JPL CNEOS Fireball Data API",
        "source_api_version": version,
        "source_count": str(source_count),
        "imported_count": len(events),
        "note_cs": "Databáze NASA/JPL obsahuje bolidy zaznamenané vládními senzory. Data nejsou v reálném čase a nepokrývají všechny události. Tento automatický import není nezávislé ověření příčiny ani úplnosti pozorování.",
        "events": events,
    }
    OUT.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    valid = sum(event["latitude"] is not None and event["longitude"] is not None for event in events)
    print(f"NASA/JPL API {version}: {len(events)} records; {valid} with coordinates; source count {source_count}")
    print(f"Snapshot written: {OUT}; generated_at_utc={document['generated_at_utc']}")


if __name__ == "__main__":
    main()
