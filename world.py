

import os, sys, time, math, json, shutil, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

# ======================================================
# WORLD MAP 3.0 | GLOBAL EARTH INTELLIGENCE
# Stable terminal renderer - iSH optimized
# ======================================================

R = "\033[0m"
B = "\033[1m"
CY = "\033[96m"
BL = "\033[38;5;33m"
DB = "\033[38;5;18m"
GN = "\033[38;5;70m"
LG = "\033[38;5;120m"
OR = "\033[38;5;208m"
BR = "\033[38;5;130m"
WH = "\033[97m"
GR = "\033[90m"

fires = []
quakes = []
floods = []
errors = []
last_update = "WAITING"

rotation = 0.0
frame = 0

# Geographic outlines: longitude, latitude
LAND = [
[(-168,70),(-140,72),(-125,60),(-130,48),
 (-118,32),(-105,22),(-97,17),(-82,25),
 (-80,35),(-65,48),(-55,55),(-80,70),
 (-110,75),(-140,73)],

[(-81,12),(-70,8),(-50,-5),(-42,-23),
 (-52,-40),(-68,-55),(-77,-35),(-80,-10)],

[(-18,36),(5,37),(30,31),(42,12),(50,-10),
 (38,-35),(18,-35),(5,-20),(-10,0),(-17,20)],

[(-10,36),(-5,55),(10,70),(35,72),(60,60),
 (80,55),(100,60),(130,50),(150,45),(160,60),
 (180,65),(170,45),(145,35),(125,20),
 (110,5),(100,0),(80,10),(65,25),(50,30),
 (35,35),(20,40),(10,45)],

[(112,-11),(130,-10),(153,-25),(145,-40),
 (125,-35),(114,-25)],

[(-50,60),(-40,65),(-25,70),(-35,82),(-55,80)]
]

def terminal_size():
    size = shutil.get_terminal_size((40, 30))
    width = max(24, min(38, size.columns - 2))
    height = max(12, min(width // 2, size.lines - 13))
    return width, height

def inside(lon, lat, poly):
    result = False
    j = len(poly)-1

    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]

        if (yi > lat) != (yj > lat):
            cross = (xj-xi)*(lat-yi)/(yj-yi+1e-10)+xi
            if lon < cross:
                result = not result

        j = i

    return result

def is_land(lon, lat):
    return any(inside(lon, lat, p) for p in LAND)

def fetch(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "WorldMap-iSH/3.0"}
    )
    with urllib.request.urlopen(req, timeout=12) as response:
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
                    result.append((float(c[0]), float(c[1])))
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
        return [
            (float(f["geometry"]["coordinates"][0]),
             float(f["geometry"]["coordinates"][1]))
            for f in data["features"]
        ]
    except Exception:
        errors.append("USGS FEED OFFLINE")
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
                    p = child.text.split()
                    if len(p) >= 2:
                        result.append((float(p[1]), float(p[0])))
                    break

        return result
    except Exception:
        errors.append("GDACS FEED OFFLINE")
        return []

def update_data():
    global fires, quakes, floods, errors, last_update

    errors = []
    fires = get_fires()
    quakes = get_quakes()
    floods = get_floods()

    last_update = datetime.now(timezone.utc).strftime(
        "%H:%M:%S UTC"
    )

# ------------------------------------------------------
# SPHERICAL PROJECTION
# ------------------------------------------------------

def project(lon, lat, w, h):
    rx = (w-2)/2
    ry = (h-2)/2

    lon = math.radians(lon-rotation)
    lat = math.radians(lat)

    x = math.cos(lat)*math.sin(lon)
    y = math.sin(lat)
    z = math.cos(lat)*math.cos(lon)

    if z <= 0:
        return None

    px = round((w-1)/2+x*rx)
    py = round((h-1)/2-y*ry)

    return px, py

def render_globe(w, h):
    rx = (w-2)/2
    ry = (h-2)/2

    grid = [[(" ", R) for _ in range(w)] for _ in range(h)]

    for py in range(h):
        for px in range(w):

            nx = (px-(w-1)/2)/rx
            ny = ((h-1)/2-py)/ry

            d = nx*nx+ny*ny

            if d > 1:
                continue

            z = math.sqrt(max(0,1-d))
            lat = math.degrees(math.asin(ny))
            lon = math.degrees(math.atan2(nx,z))+rotation
            lon = (lon+180)%360-180

            land = is_land(lon,lat)

            # Lighting and depth
            light = 0.25+0.75*z
            texture = (
                math.sin(math.radians(lon*4)) *
                math.cos(math.radians(lat*5))
            )

            if land:
                color = LG if light > 0.65 else GN
                char = "▓" if texture > -0.1 else "▒"
            else:
                color = BL if light > 0.4 else DB
                char = "~" if light > 0.4 else "."

            # Geographic grid
            if abs(lat/30-round(lat/30)) < 0.025:
                char, color = "·", CY

            if abs((lon+180)%30-15) < 0.35:
                char, color = "·", CY

            # Spherical illuminated edge
            if z < 0.10:
                char, color = "░", CY

            grid[py][px] = (char,color)

    def marker(lon, lat, char, color):
        p = project(lon,lat,w,h)
        if p:
            x,y = p
            if 0 <= x < w and 0 <= y < h:
                grid[y][x] = (char,color)

    # Events rotate with geographic coordinates
    for lon,lat in floods:
        marker(lon,lat,"■",CY)

    for lon,lat in quakes:
        marker(lon,lat,"◆",BR)

    for lon,lat in fires:
        marker(lon,lat,"▲",OR)

    result = []

    for row in grid:
        line = ""
        for char,color in row:
            line += color+char
        result.append(line+R)

    return result

# ------------------------------------------------------
# DASHBOARD
# ------------------------------------------------------

def make_screen():
    w,h = terminal_size()

    lines = []

    lines.append(CY+B+" WORLD MAP // EARTH INTELLIGENCE"+R)
    lines.append(GR+" GLOBAL DISASTER MONITOR 3.0"+R)
    lines.append("")

    lines.extend(render_globe(w,h))

    lines.append("")
    lines.append(CY+"------------------------------"+R)
    lines.append(OR+f" ▲ WILDFIRES:    {len(fires)}"+R)
    lines.append(BR+f" ◆ EARTHQUAKES:  {len(quakes)}"+R)
    lines.append(CY+f" ■ FLOODS:       {len(floods)}"+R)
    lines.append(GN+" ▓ LAND"+R+"  "+BL+"~ OCEANS"+R)
    lines.append(CY+"------------------------------"+R)

    lines.append(WH+" UTC: "+datetime.now(timezone.utc).strftime(
        "%H:%M:%S")+R)

    lines.append(WH+" DATA: "+last_update+R)
    lines.append(WH+f" ROTATION: {rotation:.1f}°"+R)

    for error in errors:
        lines.append(OR+"! "+error+R)

    lines.append(GN+B+"● MONITOR ACTIVE"+R)
    lines.append(GR+"CTRL+C TO EXIT"+R)

    return lines

# ------------------------------------------------------
# STABLE TERMINAL OUTPUT
# ------------------------------------------------------

def draw_screen(lines):
    # Move cursor to home, do NOT clear the entire screen.
    sys.stdout.write("\033[H")

    for line in lines:
        sys.stdout.write(line+"\033[K\n")

    sys.stdout.flush()

def main():
    global rotation

    sys.stdout.write("\033[2J\033[H\033[?25l")
    sys.stdout.flush()

    try:
        # Fetch once at startup
        update_data()
        last_fetch = time.time()

        while True:

            if time.time()-last_fetch >= 300:
                update_data()
                last_fetch = time.time()

            rotation = (rotation+0.65)%360

            lines = make_screen()
            draw_screen(lines)

            # Slower redraw for smoother iSH rendering
            time.sleep(0.25)

    except KeyboardInterrupt:
        pass

    finally:
        sys.stdout.write("\033[?25h\033[2J\033[H")
        sys.stdout.flush()
        print(CY+B+"WORLD MAP OFFLINE"+R)

if __name__ == "__main__":
    main()
