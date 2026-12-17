

import os, sys, time, math, json, shutil, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

R = "\033[0m"
B = "\033[1m"
CY = "\033[96m"
BL = "\033[34m"
DB = "\033[38;5;18m"
GN = "\033[92m"
LG = "\033[38;5;120m"
OR = "\033[38;5;208m"
BR = "\033[38;5;130m"
WH = "\033[97m"
GR = "\033[90m"

# Fit the actual iSH terminal width
def dimensions():
    cols = shutil.get_terminal_size((40, 24)).columns
    w = max(25, min(37, cols - 3))
    h = max(13, w // 2)
    return w, h

W, H = dimensions()
rotation = 0.0
fires, quakes, floods = [], [], []
last_update = "WAITING"
errors = []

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
        url, headers={"User-Agent": "WorldMap-iSH/3.0"}
    )
    with urllib.request.urlopen(req, timeout=12) as r:
        return r.read()

def get_fires():
    try:
        url = ("https://eonet.gsfc.nasa.gov/api/v3/events"
               "?category=wildfires&status=open&limit=100")
        data = json.loads(fetch(url))
        result = []
        for event in data.get("events", []):
            for geo in event.get("geometry", []):
                c = geo.get("coordinates", [])
                if len(c) >= 2 and isinstance(c[0], (int,float)):
                    result.append((c[0], c[1]))
                    break
        return result
    except Exception:
        errors.append("NASA FIRE FEED UNAVAILABLE")
        return []

def get_quakes():
    try:
        url = ("https://earthquake.usgs.gov/earthquakes/feed/"
               "v1.0/summary/all_day.geojson")
        data = json.loads(fetch(url))
        return [
            (f["geometry"]["coordinates"][0],
             f["geometry"]["coordinates"][1])
            for f in data["features"]
        ]
    except Exception:
        errors.append("USGS FEED UNAVAILABLE")
        return []

def get_floods():
    try:
        root = ET.fromstring(fetch("https://www.gdacs.org/xml/rss.xml"))
        result = []
        for item in root.findall(".//item"):
            if "flood" not in item.findtext("title", "").lower():
                continue
            for child in item:
                if child.tag.endswith("point") and child.text:
                    p = child.text.split()
                    if len(p) >= 2:
                        result.append((float(p[1]), float(p[0])))
                    break
        return result
    except Exception:
        errors.append("GDACS FEED UNAVAILABLE")
        return []

def update():
    global fires, quakes, floods, last_update, errors
    errors = []
    fires = get_fires()
    quakes = get_quakes()
    floods = get_floods()
    last_update = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")

# True orthographic globe projection
def project(lon, lat, rx, ry):
    lon = math.radians(lon-rotation)
    lat = math.radians(lat)

    x = math.cos(lat)*math.sin(lon)
    y = math.sin(lat)
    z = math.cos(lat)*math.cos(lon)

    if z <= 0:
        return None

    px = round((W-1)/2 + x*rx)
    py = round((H-1)/2 - y*ry)
    return px, py

def render():
    rx = (W-2)/2
    ry = (H-2)/2

    grid = [[(" ", R) for _ in range(W)] for _ in range(H)]

    for py in range(H):
        for px in range(W):
            nx = (px-(W-1)/2)/rx
            ny = ((H-1)/2-py)/ry
            d = nx*nx + ny*ny

            if d > 1:
                continue

            z = math.sqrt(1-d)
            lat = math.degrees(math.asin(ny))
            lon = math.degrees(math.atan2(nx,z))+rotation
            lon = (lon+180)%360-180

            land = is_land(lon,lat)

            # Simulated lighting and spherical depth
            light = max(0, min(1, 0.3+0.7*z))
            texture = math.sin(math.radians(lon*4))*math.cos(
                math.radians(lat*5)
            )

            if land:
                color = LG if light > 0.65 else GN
                char = "▓" if texture > -0.1 else "▒"
            else:
                color = BL if light > 0.45 else DB
                char = "~" if light > 0.45 else "·"

            # Latitude and longitude lines
            if abs(lat/30-round(lat/30)) < 0.025:
                char, color = "·", CY

            if abs((lon+180)%30-15) < 0.35:
                char, color = "·", CY

            # Illuminated spherical edge
            if z < 0.10:
                char, color = "░", CY

            grid[py][px] = (char,color)

    def marker(lon,lat,char,color):
        p = project(lon,lat,rx,ry)
        if p:
            x,y = p
            if 0 <= x < W and 0 <= y < H:
                grid[y][x] = (char,color)

    for lon,lat in floods:
        marker(lon,lat,"■",CY)

    for lon,lat in quakes:
        marker(lon,lat,"◆",BR)

    for lon,lat in fires:
        marker(lon,lat,"▲",OR)

    # Draw the complete frame without wrapping
    output = []
    for row in grid:
        line = ""
        for char,color in row:
            line += color+char
        output.append(line+R)

    return "\n".join(output)

def dashboard():
    print(CY+B+" WORLD MAP // EARTH MONITOR"+R)
    print(GR+" GLOBAL DISASTER TRACKING"+R)
    print()
    print(render())
    print()
    print(CY+"-----------------------------"+R)
    print(OR+f" ▲ FIRES:     {len(fires)}"+R)
    print(BR+f" ◆ EARTHQUAKES: {len(quakes)}"+R)
    print(CY+f" ■ FLOODS:    {len(floods)}"+R)
    print(GN+" ▓ LAND"+R+BL+"  ~ OCEANS"+R)
    print(CY+"-----------------------------"+R)
    print(WH+" UTC: "+datetime.now(timezone.utc).strftime(
        "%H:%M:%S"
    )+R)
    print(WH+" UPDATED: "+last_update+R)
    print(WH+f" ROTATION: {rotation:.1f}°"+R)

    for error in errors:
        print(OR+" ! "+error+R)

    print(GN+B+" ● MONITOR ACTIVE"+R)
    print(GR+" CTRL+C TO EXIT"+R)

def main():
    global rotation, W, H

    print(CY+B+"INITIALIZING GLOBAL EARTH..."+R)
    update()
    last_fetch = time.time()

    try:
        while True:
            if time.time()-last_fetch >= 300:
                update()
                last_fetch = time.time()

            W,H = dimensions()
            rotation = (rotation+1.0)%360

            sys.stdout.write("\033[2J\033[H")
            dashboard()
            sys.stdout.flush()

            time.sleep(0.15)

    except KeyboardInterrupt:
        sys.stdout.write("\033[2J\033[H")
        print(CY+B+"EARTH MONITOR OFFLINE"+R)

if __name__ == "__main__":
    main()
