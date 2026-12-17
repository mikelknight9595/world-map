

import os
import sys
import time
import math
import json
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

# ==========================================================
# WORLD MAP | GLOBAL EARTH MONITOR 2.0
# TRUE ORTHOGRAPHIC ROTATING GLOBE
# ==========================================================

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"

BLUE = "\033[38;5;33m"
DEEPBLUE = "\033[38;5;17m"
CYAN = "\033[38;5;51m"
GREEN = "\033[38;5;70m"
LANDLIGHT = "\033[38;5;114m"
ORANGE = "\033[38;5;208m"
BROWN = "\033[38;5;130m"
WHITE = "\033[97m"
GRAY = "\033[38;5;240m"
YELLOW = "\033[38;5;226m"

# Globe dimensions. Terminal characters are taller than wide.
W = 55
H = 27

rotation = 0.0
fires = []
quakes = []
floods = []
last_update = "CONNECTING"
errors = []

# Geographic continent outlines (longitude, latitude).
LAND = [
[
(-168,70),(-150,72),(-135,65),(-130,55),
(-125,48),(-124,40),(-117,32),(-108,23),
(-98,17),(-90,15),(-83,9),(-78,20),
(-80,28),(-75,35),(-65,44),(-55,50),
(-60,58),(-80,65),(-100,72),(-125,75),
(-150,73)
],
[
(-81,12),(-75,8),(-70,-5),(-65,-15),
(-60,-25),(-55,-35),(-68,-55),(-75,-45),
(-80,-25),(-80,-5)
],
[
(-17,36),(-5,37),(10,36),(25,32),
(35,25),(43,12),(50,5),(42,-10),
(35,-25),(25,-35),(15,-35),(5,-28),
(-5,-15),(-15,0),(-17,20)
],
[
(-10,36),(-10,50),(-5,58),(10,65),
(25,70),(40,68),(55,60),(75,58),
(90,60),(110,55),(125,50),(140,55),
(160,60),(180,65),(170,48),(155,42),
(140,35),(130,25),(120,15),(110,5),
(100,0),(90,8),(80,15),(65,25),
(50,30),(35,35),(20,40),(10,45)
],
[
(112,-11),(130,-10),(145,-15),(153,-25),
(150,-38),(135,-43),(118,-35),(112,-22)
],
[
(-52,59),(-45,60),(-30,65),(-20,72),
(-35,82),(-55,80)
],
[
(44,-13),(50,-15),(49,-25),(44,-23)
],
[
(130,32),(140,35),(145,42),(138,46)
]
]

def clear():
    os.system("clear")

def inside(lon, lat, poly):
    result = False
    j = len(poly)-1

    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]

        if (yi > lat) != (yj > lat):
            cross = (xj-xi)*(lat-yi)/(yj-yi+1e-12)+xi
            if lon < cross:
                result = not result

        j = i

    return result

def land_at(lon, lat):
    return any(inside(lon, lat, p) for p in LAND)

def fetch(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "WorldMapEarthMonitor/2.0"}
    )

    with urllib.request.urlopen(request, timeout=12) as response:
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
                c = geo.get("coordinates", [])

                if len(c) >= 2 and isinstance(c[0], (int,float)):
                    result.append((
                        float(c[0]),
                        float(c[1]),
                        event.get("title", "Wildfire")
                    ))
                    break

        return result

    except Exception:
        errors.append("NASA FIRE FEED OFFLINE")
        return []

def get_quakes():
    try:
        url = (
            "https://earthquake.usgs.gov/earthquakes/feed/"
            "v1.0/summary/all_day.geojson"
        )

        data = json.loads(fetch(url))
        result = []

        for item in data.get("features", []):
            c = item["geometry"]["coordinates"]
            p = item["properties"]

            result.append((
                float(c[0]),
                float(c[1]),
                float(p.get("mag") or 0),
                p.get("place") or "Unknown"
            ))

        return result

    except Exception:
        errors.append("USGS EARTHQUAKE FEED OFFLINE")
        return []

def get_floods():
    try:
        root = ET.fromstring(
            fetch("https://www.gdacs.org/xml/rss.xml")
        )

        result = []

        for item in root.findall(".//item"):
            title = item.findtext("title", "")

            if "flood" not in title.lower():
                continue

            for child in item:
                if child.tag.endswith("point") and child.text:
                    parts = child.text.split()

                    if len(parts) >= 2:
                        result.append((
                            float(parts[1]),
                            float(parts[0]),
                            title
                        ))
                    break

        return result

    except Exception:
        errors.append("GDACS FLOOD FEED OFFLINE")
        return []

def update():
    global fires, quakes, floods, last_update, errors

    errors = []
    fires = get_fires()
    quakes = get_quakes()
    floods = get_floods()

    last_update = datetime.now(timezone.utc).strftime(
        "%H:%M:%S UTC"
    )

# ----------------------------------------------------------
# REAL SPHERICAL PROJECTION
# ----------------------------------------------------------

def surface_point(px, py, rx, ry):
    x = (px-W/2)/rx
    y = (H/2-py)/ry

    d = x*x+y*y

    if d > 1:
        return None

    z = math.sqrt(max(0, 1-d))

    lat = math.asin(max(-1,min(1,y)))

    lon = math.atan2(x,z)+math.radians(rotation)

    lon = (lon+math.pi)%(2*math.pi)-math.pi

    return math.degrees(lon), math.degrees(lat), x, y, z

def project(lon, lat, rx, ry):
    lon = math.radians(lon-rotation)
    lat = math.radians(lat)

    x = math.cos(lat)*math.sin(lon)
    y = math.sin(lat)
    z = math.cos(lat)*math.cos(lon)

    if z <= 0:
        return None

    sx = int(round(W/2+x*rx))
    sy = int(round(H/2-y*ry))

    return sx, sy

# ----------------------------------------------------------
# SPHERE RENDERER
# ----------------------------------------------------------

def render():
    rx = W/2-2
    ry = H/2-1

    pixels = [
        [(" ", RESET) for _ in range(W)]
        for _ in range(H)
    ]

    ramp = " .,:-~=+*#%@"

    for py in range(H):
        for px in range(W):

            point = surface_point(px, py, rx, ry)

            if point is None:
                continue

            lon, lat, x, y, z = point

            # Land and ocean
            land = land_at(lon,lat)

            # Simulated sunlight for depth and curvature
            light = max(0, min(1, 0.30+0.70*z))

            # Geographic grid
            lat_line = abs(lat/15-round(lat/15)) < 0.025
            lon_line = abs(
                ((lon+180)%15)-7.5
            ) < 0.35

            # Subtle texture based on sphere coordinates
            texture = (
                math.sin(math.radians(lon*4)) *
                math.cos(math.radians(lat*5))
            )

            if land:
                if light > 0.72:
                    color = LANDLIGHT
                else:
                    color = GREEN

                glyph = "▓" if texture > -0.1 else "▒"

            else:
                if light > 0.70:
                    color = BLUE
                    glyph = "~"
                elif light > 0.35:
                    color = DEEPBLUE
                    glyph = "·"
                else:
                    color = DEEPBLUE
                    glyph = "."

            # Latitude and longitude lines
            if lat_line or lon_line:
                color = CYAN
                glyph = "·"

            # Curved illuminated edge
            if z < 0.12:
                color = CYAN
                glyph = "░"

            pixels[py][px] = (glyph,color)

    # Plot disaster locations ON THE SPHERE
    def marker(lon,lat,glyph,color):
        p = project(lon,lat,rx,ry)

        if p:
            x,y = p

            if 0 <= x < W and 0 <= y < H:
                pixels[y][x] = (glyph,color)

    for lon,lat,title in floods:
        marker(lon,lat,"■",CYAN)

    for lon,lat,mag,place in quakes:
        marker(lon,lat,"◆",BROWN)

    for lon,lat,title in fires:
        marker(lon,lat,"▲",ORANGE)

    # Sphere outline
    for py in range(H):
        for px in range(W):
            if pixels[py][px][0] == " ":
                continue

            if (
                (px-W/2)**2/rx**2 +
                (py-H/2)**2/ry**2
            ) > 0.90:
                pixels[py][px] = ("●",CYAN)

    lines = []

    for row in pixels:
        line = ""
        for glyph,color in row:
            line += color+glyph
        lines.append("   "+line+RESET)

    return "\n".join(lines)

# ----------------------------------------------------------
# MONITORING DASHBOARD
# ----------------------------------------------------------

def dashboard():
    now = datetime.now(timezone.utc)

    print(CYAN+BOLD)
    print("╔═══════════════════════════════════════════════════════╗")
    print("║          WORLD MAP // EARTH INTELLIGENCE              ║")
    print("║               GLOBAL MONITORING SYSTEM                ║")
    print("╚═══════════════════════════════════════════════════════╝")
    print(RESET)

    print(render())

    print()
    print(CYAN+BOLD+"  ┌──────────── GLOBAL EVENT MONITOR ────────────┐"+RESET)

    print(ORANGE+f"  ▲ WILDFIRES:      {len(fires)}"+RESET)
    print(BROWN+f"  ◆ EARTHQUAKES:    {len(quakes)}"+RESET)
    print(CYAN+f"  ■ FLOOD ALERTS:   {len(floods)}"+RESET)

    print(CYAN+"  └─────────────────────────────────────────────┘"+RESET)

    print(WHITE+f"  UTC: {now.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  DATA UPDATED: {last_update}")
    print(f"  ROTATION: {rotation%360:.1f} DEGREES")
    print(RESET)

    for error in errors:
        print(YELLOW+"  ! "+error+RESET)

    print(GREEN+BOLD+"  ● GLOBAL MONITOR ACTIVE"+RESET)
    print(GRAY+"  CTRL+C TO EXIT"+RESET)

# ----------------------------------------------------------
# MAIN ENGINE
# ----------------------------------------------------------

def main():
    global rotation

    clear()
    print(CYAN+BOLD+"INITIALIZING EARTH MONITOR..."+RESET)

    update()

    last_fetch = time.time()

    try:
        while True:

            # Refresh feeds every five minutes
            if time.time()-last_fetch >= 300:
                update()
                last_fetch = time.time()

            # Move globe continuously
            rotation = (rotation+1.2)%360

            # Redraw same terminal screen to reduce flicker
            sys.stdout.write("\033[H")
            dashboard()
            sys.stdout.flush()

            time.sleep(0.12)

    except KeyboardInterrupt:
        clear()
        print(CYAN+BOLD)
        print("EARTH MONITOR SHUTDOWN")
        print("GLOBAL SYSTEM OFFLINE")
        print(RESET)

if __name__ == "__main__":
    main()
