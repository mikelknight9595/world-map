

import os, sys, time, math, json, shutil, urllib.request
from datetime import datetime, timezone

# WORLD MAP 4.0
# Natural Earth geography + rotating spherical projection

R = "\033[0m"
B = "\033[1m"
CY = "\033[96m"
BLUE = "\033[38;5;33m"
DEEP = "\033[38;5;17m"
GREEN = "\033[38;5;70m"
LIGHT = "\033[38;5;120m"
ORANGE = "\033[38;5;208m"
BROWN = "\033[38;5;130m"
WHITE = "\033[97m"
GRAY = "\033[90m"

GEO_URL = (
    "https://raw.githubusercontent.com/nvkelso/"
    "natural-earth-vector/master/geojson/"
    "ne_110m_admin_0_countries.geojson"
)

GEO_FILE = "world_countries.geojson"

fires = []
quakes = []
floods = []
polygons = []
errors = []
last_update = "WAITING"
rotation = 0.0

def fetch(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "WorldMap-iSH/4.0"}
    )
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()

# ---------------------------------------
# LOAD REAL COUNTRY GEOGRAPHY
# ---------------------------------------

def load_geography():
    global polygons

    if not os.path.exists(GEO_FILE):
        print(CY + "DOWNLOADING WORLD GEOGRAPHY..." + R)
        with open(GEO_FILE, "wb") as f:
            f.write(fetch(GEO_URL))

    with open(GEO_FILE, encoding="utf-8") as f:
        data = json.load(f)

    polygons = []

    for feature in data["features"]:
        geometry = feature.get("geometry")
        if not geometry:
            continue

        kind = geometry["type"]
        coords = geometry["coordinates"]

        if kind == "Polygon":
            polygons.append(coords)

        elif kind == "MultiPolygon":
            polygons.extend(coords)

    print(GREEN + "COUNTRY GEOGRAPHY LOADED" + R)

# ---------------------------------------
# ACCURATE POINT-IN-POLYGON
# ---------------------------------------

def ring_contains(lon, lat, ring):
    inside = False
    j = len(ring)-1

    for i in range(len(ring)):
        x1 = ((ring[i][0]-lon+180) % 360)-180
        y1 = ring[i][1]

        x2 = ((ring[j][0]-lon+180) % 360)-180
        y2 = ring[j][1]

        if (y1 > lat) != (y2 > lat):
            cross = x1+(x2-x1)*(lat-y1)/(y2-y1)
            if 0 < cross:
                inside = not inside

        j = i

    return inside

def is_land(lon, lat):
    for polygon in polygons:
        if not polygon:
            continue

        outer = polygon[0]

        if not outer:
            continue

        minlat = min(p[1] for p in outer)
        maxlat = max(p[1] for p in outer)

        if lat < minlat or lat > maxlat:
            continue

        if not ring_contains(lon, lat, outer):
            continue

        # Exclude holes such as inland lakes
        hole = False

        for inner in polygon[1:]:
            if ring_contains(lon, lat, inner):
                hole = True
                break

        if not hole:
            return True

    return False

# ---------------------------------------
# DISASTER DATA
# ---------------------------------------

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
                kind = geo.get("type")
                c = geo.get("coordinates", [])

                point = None

                if kind == "Point":
                    point = c

                elif kind == "Polygon" and c:
                    ring = c[0]
                    if ring:
                        point = [
                            sum(p[0] for p in ring)/len(ring),
                            sum(p[1] for p in ring)/len(ring)
                        ]

                elif kind == "MultiPolygon" and c:
                    ring = c[0][0]
                    if ring:
                        point = [
                            sum(p[0] for p in ring)/len(ring),
                            sum(p[1] for p in ring)/len(ring)
                        ]

                if point and len(point) >= 2:
                    lon, lat = float(point[0]), float(point[1])

                    # NEVER SHOW A WILDFIRE IN THE OCEAN
                    if is_land(lon, lat):
                        result.append((lon, lat))

                    break

        return result

    except Exception as e:
        errors.append("NASA FIRE DATA UNAVAILABLE")
        return []

def get_quakes():
    try:
        url = (
            "https://earthquake.usgs.gov/earthquakes/feed/"
            "v1.0/summary/all_day.geojson"
        )

        data = json.loads(fetch(url))
        result = []

        for f in data["features"]:
            c = f["geometry"]["coordinates"]
            result.append((float(c[0]), float(c[1])))

        return result

    except Exception:
        errors.append("USGS DATA UNAVAILABLE")
        return []

def get_floods():
    try:
        import xml.etree.ElementTree as ET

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
                        lon = float(p[1])
                        lat = float(p[0])

                        if is_land(lon, lat):
                            result.append((lon, lat))

                    break

        return result

    except Exception:
        errors.append("GDACS DATA UNAVAILABLE")
        return []

def update_data():
    global fires, quakes, floods, last_update, errors

    errors = []

    fires = get_fires()
    quakes = get_quakes()
    floods = get_floods()

    last_update = datetime.now(timezone.utc).strftime(
        "%H:%M:%S UTC"
    )

# ---------------------------------------
# ROTATING EARTH
# ---------------------------------------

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

            z = math.sqrt(1-d)
            lat = math.degrees(math.asin(ny))
            lon = math.degrees(math.atan2(nx,z))+rotation
            lon = (lon+180)%360-180

            land = is_land(lon,lat)

            # Spherical lighting
            light = 0.22+0.78*z

            # Terrain and ocean appearance
            if land:
                color = LIGHT if light > 0.65 else GREEN
                char = "▓" if light > 0.45 else "▒"
            else:
                color = BLUE if light > 0.45 else DEEP
                char = "~" if light > 0.45 else "."

            # Geographic coordinate lines
            if abs(lat/30-round(lat/30)) < 0.025:
                char, color = "·", CY

            if abs((lon+180)%30-15) < 0.35:
                char, color = "·", CY

            # Sphere edge
            if z < 0.10:
                char, color = "░", CY

            grid[py][px] = (char,color)

    def mark(lon,lat,char,color):
        p = project(lon,lat,w,h)

        if p:
            x,y = p

            if 0 <= x < w and 0 <= y < h:
                grid[y][x] = (char,color)

    for lon,lat in floods:
        mark(lon,lat,"■",CY)

    for lon,lat in quakes:
        mark(lon,lat,"◆",BROWN)

    for lon,lat in fires:
        mark(lon,lat,"▲",ORANGE)

    return [
        "".join(color+char for char,color in row)+R
        for row in grid
    ]

# ---------------------------------------
# DASHBOARD
# ---------------------------------------

def build_screen():
    size = shutil.get_terminal_size((40,30))

    w = max(24,min(38,size.columns-2))
    h = max(12,min(w//2,size.lines-13))

    lines = [
        CY+B+" WORLD MAP // EARTH INTELLIGENCE"+R,
        GR+" REAL GEOGRAPHIC DATA | VERSION 4.0"+R,
        ""
    ]

    lines.extend(render_globe(w,h))

    lines += [
        "",
        CY+"------------------------------"+R,
        OR+f" ▲ WILDFIRES: {len(fires)}"+R,
        BROWN+f" ◆ EARTHQUAKES: {len(quakes)}"+R,
        CY+f" ■ FLOOD ALERTS: {len(floods)}"+R,
        GREEN+" ▓ LAND"+R+"  "+BLUE+"~ WATER"+R,
        CY+"------------------------------"+R,
        WHITE+" UTC: "+datetime.now(timezone.utc).strftime(
            "%H:%M:%S")+R,
        WHITE+" DATA: "+last_update+R,
        WHITE+f" ROTATION: {rotation:.1f}°"+R
    ]

    for error in errors:
        lines.append(OR+"! "+error+R)

    lines += [
        GREEN+B+"● GLOBAL MONITOR ACTIVE"+R,
        GR+"CTRL+C TO EXIT"+R
    ]

    return lines

def draw(lines):
    sys.stdout.write("\033[H")

    for line in lines:
        sys.stdout.write(line+"\033[K\n")

    sys.stdout.write("\033[J")
    sys.stdout.flush()

# ---------------------------------------
# MAIN
# ---------------------------------------

def main():
    global rotation

    sys.stdout.write("\033[2J\033[H\033[?25l")
    sys.stdout.flush()

    try:
        load_geography()
        update_data()

        last_fetch = time.time()

        while True:
            if time.time()-last_fetch >= 300:
                update_data()
                last_fetch = time.time()

            rotation = (rotation+0.7)%360

            draw(build_screen())

            time.sleep(0.25)

    except KeyboardInterrupt:
        pass

    except Exception as e:
        print(OR+"SYSTEM ERROR: "+str(e)+R)

    finally:
        sys.stdout.write("\033[?25h\033[2J\033[H")
        sys.stdout.flush()
        print(CY+B+"WORLD MAP OFFLINE"+R)

if __name__ == "__main__":
    main()
