
import os
import sys
import math
import time
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

# ==========================================
# GLOBAL EARTH MONITOR - iSH EDITION
# ==========================================

BLUE = "\033[94m"
CYAN = "\033[96m"
ORANGE = "\033[38;5;208m"
BROWN = "\033[38;5;130m"
GREEN = "\033[92m"
WHITE = "\033[97m"
GRAY = "\033[90m"
YELLOW = "\033[93m"
RED = "\033[91m"
RESET = "\033[0m"
BOLD = "\033[1m"

WIDTH = 65
HEIGHT = 29
ROTATION_SPEED = 0.035
REFRESH_SECONDS = 300

rotation = 0.0
fires = []
earthquakes = []
floods = []
last_update = "Waiting for data..."
errors = []

# Simplified geographic silhouettes, longitude/latitude.
LAND = [
[(-168,70),(-140,72),(-125,60),(-130,48),(-118,32),
 (-105,22),(-97,17),(-82,25),(-80,35),(-65,48),
 (-55,55),(-80,70),(-110,75),(-140,73)],

[(-81,12),(-70,8),(-50,-5),(-42,-23),(-52,-40),
 (-68,-55),(-77,-35),(-80,-10)],

[(-18,36),(5,37),(30,31),(42,12),(50,-10),
 (38,-35),(18,-35),(5,-20),(-10,0),(-17,20)],

[(-10,36),(-5,55),(10,70),(35,72),(60,60),
 (80,55),(100,60),(130,50),(150,45),(160,60),
 (180,65),(170,45),(145,35),(125,20),(110,5),
 (100,0),(80,10),(65,25),(50,30),(35,35),
 (20,40),(10,45)],

[(112,-11),(130,-10),(153,-25),(145,-40),
 (125,-35),(114,-25)],

[(-50,60),(-40,65),(-25,70),(-35,82),(-55,80)],

[(45,-13),(50,-15),(49,-25),(44,-23)],

[(130,32),(140,35),(145,43),(138,46)],
]

def inside_polygon(lon, lat, polygon):
    inside = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if ((yi > lat) != (yj > lat)):
            cross = (xj-xi)*(lat-yi)/(yj-yi+0.000001)+xi
            if lon < cross:
                inside = not inside
        j = i
    return inside

def is_land(lon, lat):
    return any(inside_polygon(lon, lat, p) for p in LAND)

def fetch(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "ISH-Global-Earth-Monitor/1.0"}
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        return response.read()

def get_fires():
    try:
        url = (
            "https://eonet.gsfc.nasa.gov/api/v3/events"
            "?category=wildfires&status=open&limit=100"
        )
        data = json.loads(fetch(url))
        result = []

        for event in data.get("events", []):
            for geo in event.get("geometry", []):
                coords = geo.get("coordinates", [])
                if len(coords) >= 2 and isinstance(coords[0], (int, float)):
                    result.append((
                        float(coords[0]),
                        float(coords[1]),
                        event.get("title", "Wildfire")
                    ))
                    break
        return result
    except Exception:
        errors.append("Wildfire feed unavailable")
        return []

def get_earthquakes():
    try:
        url = (
            "https://earthquake.usgs.gov/earthquakes/feed/v1.0/"
            "summary/all_day.geojson"
        )
        data = json.loads(fetch(url))
        result = []

        for feature in data.get("features", []):
            coords = feature["geometry"]["coordinates"]
            props = feature["properties"]
            result.append((
                float(coords[0]),
                float(coords[1]),
                props.get("mag") or 0,
                props.get("place") or "Unknown location"
            ))
        return result
    except Exception:
        errors.append("Earthquake feed unavailable")
        return []

def get_floods():
    try:
        url = "https://www.gdacs.org/xml/rss.xml"
        raw = fetch(url)
        root = ET.fromstring(raw)
        result = []

        for item in root.findall(".//item"):
            title = item.findtext("title", "")
            if "flood" not in title.lower():
                continue

            point = None
            for child in item:
                if child.tag.endswith("point"):
                    point = child.text
                    break

            if point:
                parts = point.split()
                if len(parts) >= 2:
                    lat, lon = float(parts[0]), float(parts[1])
                    result.append((lon, lat, title))

        return result
    except Exception:
        errors.append("Flood feed unavailable")
        return []

def update_data():
    global fires, earthquakes, floods, last_update, errors
    errors = []

    fires = get_fires()
    earthquakes = get_earthquakes()
    floods = get_floods()

    last_update = datetime.now().strftime("%H:%M:%S UTC")

def project(lon, lat):
    lon = math.radians(lon - rotation)
    lat = math.radians(lat)

    x = math.cos(lat) * math.sin(lon)
    y = -math.sin(lat)
    z = math.cos(lat) * math.cos(lon)

    if z <= 0:
        return None

    sx = int(WIDTH/2 + x * (WIDTH/2-2))
    sy = int(HEIGHT/2 + y * (HEIGHT/2-1))

    return sx, sy

def render_globe():
    grid = [[(" ", RESET) for _ in range(WIDTH)]
            for _ in range(HEIGHT)]

    # Draw spherical surface and geographic land
    for y in range(HEIGHT):
        for x in range(WIDTH):
            nx = (x-WIDTH/2)/(WIDTH/2-2)
            ny = (y-HEIGHT/2)/(HEIGHT/2-1)

            d = nx*nx + ny*ny

            if d > 1:
                continue

            z = math.sqrt(1-d)
            lat = math.degrees(math.asin(-ny))
            lon = math.degrees(math.atan2(nx, z)) + rotation
            lon = (lon+180) % 360 - 180

            if is_land(lon, lat):
                grid[y][x] = ("▓", GREEN)
            else:
                grid[y][x] = ("·", BLUE)

    # Add live event markers
    def mark(lon, lat, symbol, color):
        pos = project(lon, lat)
        if pos:
            x, y = pos
            if 0 <= x < WIDTH and 0 <= y < HEIGHT:
                grid[y][x] = (symbol, color)

    for lon, lat, title in floods:
        mark(lon, lat, "■", CYAN)

    for lon, lat, mag, place in earthquakes:
        mark(lon, lat, "◆", BROWN)

    for lon, lat, title in fires:
        mark(lon, lat, "▲", ORANGE)

    # Globe border and output
    output = []
    for row in grid:
        line = ""
        for char, color in row:
            line += color + char
        output.append("       " + line + RESET)

    return "\n".join(output)

def dashboard():
    now = datetime.now(timezone.utc)

    print(CYAN + BOLD)
    print("╔══════════════════════════════════════════════════════════════╗")
    print("║                 GLOBAL EARTH MONITOR                         ║")
    print("║                 LIVE PLANET TRACKING                         ║")
    print("╚══════════════════════════════════════════════════════════════╝")
    print(RESET)

    print(render_globe())

    print()
    print(CYAN + "  ┌──────────────────── LIVE EVENT TRACKER ──────────────────┐")
    print(RESET)

    print(ORANGE + f"  ▲ ACTIVE WILDFIRES:  {len(fires)}" + RESET)
    print(BROWN + f"  ◆ EARTHQUAKES TODAY: {len(earthquakes)}" + RESET)
    print(CYAN + f"  ■ FLOOD ALERTS:      {len(floods)}" + RESET)
    print(BLUE + "  · OCEANS / WATER" + RESET)
    print(GREEN + "  ▓ LAND / CONTINENTS" + RESET)

    print(CYAN + "  └──────────────────────────────────────────────────────────┘")
    print(WHITE + f"  DATA REFRESHED: {last_update}")
    print(f"  UTC CLOCK:      {now.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  GLOBE ROTATION: {rotation % 360:.1f}°")
    print(f"  NEXT DATA UPDATE: {REFRESH_SECONDS} SECONDS")
    print(RESET)

    if errors:
        for error in errors:
            print(YELLOW + "  ! " + error + RESET)

    print(GREEN + "  GLOBAL MONITOR ONLINE" + RESET)
    print(WHITE + "  CTRL+C TO EXIT" + RESET)

def main():
    global rotation

    last_fetch = 0

    try:
        while True:
            if time.time() - last_fetch >= REFRESH_SECONDS:
                update_data()
                last_fetch = time.time()

            os.system("clear")
            dashboard()

            rotation = (rotation + ROTATION_SPEED) % 360
            time.sleep(0.12)

    except KeyboardInterrupt:
        os.system("clear")
        print(CYAN + BOLD + "GLOBAL EARTH MONITOR OFFLINE" + RESET)

if __name__ == "__main__":
    main()
