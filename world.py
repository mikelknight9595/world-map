

import os, sys, time, math, json, shutil, urllib.request
from datetime import datetime, timezone

# ============================================================
# WORLD MAP 5.0
# EARTH INTELLIGENCE SYSTEM
# Accurate geography / spherical projection / live monitoring
# ============================================================

R = "\033[0m"
B = "\033[1m"
CY = "\033[38;5;51m"
BLUE = "\033[38;5;39m"
DEEP = "\033[38;5;17m"
DARK = "\033[38;5;18m"
GREEN = "\033[38;5;70m"
LIGHT = "\033[38;5;120m"
ORANGE = "\033[38;5;208m"
BROWN = "\033[38;5;130m"
WHITE = "\033[97m"
GRAY = "\033[90m"
YELLOW = "\033[38;5;226m"
GR = GRAY
OR = ORANGE

GEO_URLS = [
    "https://raw.githubusercontent.com/nvkelso/"
    "natural-earth-vector/master/geojson/"
    "ne_50m_admin_0_countries.geojson",

    "https://raw.githubusercontent.com/nvkelso/"
    "natural-earth-vector/master/geojson/"
    "ne_110m_admin_0_countries.geojson"
]

GEO_FILE = "world_countries.geojson"

fires = []
quakes = []
floods = []
shapes = []
errors = []

last_update = "WAITING"
rotation = 0.0

# ============================================================
# NETWORK
# ============================================================

def fetch(url, timeout=20):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "WorldMap-EarthMonitor/5.0"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read()

# ============================================================
# REAL WORLD GEOGRAPHY
# ============================================================

def load_geography():
    global shapes

    if not os.path.exists(GEO_FILE):
        print(CY + "DOWNLOADING HIGH-DETAIL WORLD GEOGRAPHY..." + R)

        downloaded = False

        for url in GEO_URLS:
            try:
                raw = fetch(url, 45)

                # Validate before saving
                data = json.loads(raw)

                if not data.get("features"):
                    continue

                with open(GEO_FILE, "wb") as f:
                    f.write(raw)

                downloaded = True
                break

            except Exception:
                continue

        if not downloaded:
            raise RuntimeError("Unable to download geographic database")

    with open(GEO_FILE, encoding="utf-8") as f:
        data = json.load(f)

    shapes = []

    for feature in data.get("features", []):
        geometry = feature.get("geometry")

        if not geometry:
            continue

        kind = geometry.get("type")
        coords = geometry.get("coordinates", [])

        if kind == "Polygon":
            polygons = [coords]
        elif kind == "MultiPolygon":
            polygons = coords
        else:
            continue

        for polygon in polygons:
            if not polygon or not polygon[0]:
                continue

            outer = polygon[0]

            xs = [p[0] for p in outer]
            ys = [p[1] for p in outer]

            shapes.append({
                "rings": polygon,
                "minx": min(xs),
                "maxx": max(xs),
                "miny": min(ys),
                "maxy": max(ys)
            })

    if not shapes:
        raise RuntimeError("Geographic database is empty")

# ============================================================
# POINT IN POLYGON
# ============================================================

def in_ring(lon, lat, ring):
    inside = False
    j = len(ring) - 1

    for i in range(len(ring)):
        x1 = ((ring[i][0] - lon + 180) % 360) - 180
        y1 = ring[i][1]

        x2 = ((ring[j][0] - lon + 180) % 360) - 180
        y2 = ring[j][1]

        if (y1 > lat) != (y2 > lat):
            cross = x1 + (x2 - x1) * (lat-y1) / (
                y2-y1 + 1e-12
            )

            if cross > 0:
                inside = not inside

        j = i

    return inside

def land_id(lon, lat):
    for index, shape in enumerate(shapes):
        if lat < shape["miny"] or lat > shape["maxy"]:
            continue

        # Skip polygons that cannot contain this longitude.
        if (
            lon < shape["minx"] - 1 and
            lon > shape["maxx"] + 1
        ):
            continue

        rings = shape["rings"]

        if not in_ring(lon, lat, rings[0]):
            continue

        # Inland holes are not land.
        hole = False

        for ring in rings[1:]:
            if in_ring(lon, lat, ring):
                hole = True
                break

        if not hole:
            return index

    return -1

def is_land(lon, lat):
    return land_id(lon, lat) >= 0

# ============================================================
# NASA WILDFIRES
# ============================================================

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
                kind = geo.get("type")

                point = None

                if kind == "Point":
                    point = coords

                elif kind == "Polygon" and coords:
                    ring = coords[0]
                    if ring:
                        point = [
                            sum(p[0] for p in ring) / len(ring),
                            sum(p[1] for p in ring) / len(ring)
                        ]

                elif kind == "MultiPolygon" and coords:
                    ring = coords[0][0]
                    if ring:
                        point = [
                            sum(p[0] for p in ring) / len(ring),
                            sum(p[1] for p in ring) / len(ring)
                        ]

                if point and len(point) >= 2:
                    lon, lat = float(point[0]), float(point[1])

                    # Reject ocean locations.
                    if is_land(lon, lat):
                        result.append((lon, lat))

                    break

        return result

    except Exception:
        errors.append("NASA WILDFIRE FEED UNAVAILABLE")
        return []

# ============================================================
# USGS EARTHQUAKES
# ============================================================

def get_quakes():
    try:
        url = (
            "https://earthquake.usgs.gov/earthquakes/feed/"
            "v1.0/summary/all_day.geojson"
        )

        data = json.loads(fetch(url))
        result = []

        for feature in data.get("features", []):
            coords = feature["geometry"]["coordinates"]
            props = feature["properties"]

            result.append((
                float(coords[0]),
                float(coords[1]),
                float(props.get("mag") or 0)
            ))

        return result

    except Exception:
        errors.append("USGS EARTHQUAKE FEED UNAVAILABLE")
        return []

# ============================================================
# GDACS FLOOD ALERTS
# ============================================================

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
                    parts = child.text.split()

                    if len(parts) >= 2:
                        lat = float(parts[0])
                        lon = float(parts[1])
                        result.append((lon, lat))

                    break

        return result

    except Exception:
        errors.append("GDACS FLOOD FEED UNAVAILABLE")
        return []

# ============================================================
# REFRESH MONITORING DATA
# ============================================================

def update_data():
    global fires, quakes, floods, errors, last_update

    errors = []

    fires = get_fires()
    quakes = get_quakes()
    floods = get_floods()

    last_update = datetime.now(timezone.utc).strftime(
        "%H:%M:%S UTC"
    )

# ============================================================
# SPHERICAL PROJECTION
# ============================================================

def project(lon, lat, w, h):
    rx = (w - 2) / 2
    ry = (h - 2) / 2

    lon = math.radians(lon - rotation)
    lat = math.radians(lat)

    x = math.cos(lat) * math.sin(lon)
    y = math.sin(lat)
    z = math.cos(lat) * math.cos(lon)

    if z <= 0:
        return None

    px = round((w-1)/2 + x*rx)
    py = round((h-1)/2 - y*ry)

    return px, py

# ============================================================
# DETAILED EARTH RENDERER
# ============================================================

def render_globe(w, h):
    rx = (w-2)/2
    ry = (h-2)/2

    grid = [[(" ", R) for _ in range(w)] for _ in range(h)]

    land_grid = [
        [-1 for _ in range(w)] for _ in range(h)
    ]

    for py in range(h):
        for px in range(w):

            nx = (px-(w-1)/2)/rx
            ny = ((h-1)/2-py)/ry

            d = nx*nx + ny*ny

            if d > 1:
                continue

            z = math.sqrt(max(0, 1-d))

            lat = math.degrees(math.asin(ny))
            lon = math.degrees(math.atan2(nx, z))
            lon = ((lon + rotation + 180) % 360) - 180

            country = land_id(lon, lat)
            land = country >= 0

            # Simulated sunlight and depth
            light = max(0, min(1, 0.25 + 0.75*z))

            # Terrain texture
            texture = (
                math.sin(math.radians(lon*3.5)) *
                math.cos(math.radians(lat*4.5))
            )

            if land:
                land_grid[py][px] = country

                if light > 0.75:
                    color = LIGHT
                elif light > 0.35:
                    color = GREEN
                else:
                    color = "\033[38;5;22m"

                if texture > 0.35:
                    char = "▓"
                elif texture > -0.25:
                    char = "▒"
                else:
                    char = "░"

            else:
                if light > 0.70:
                    color = BLUE
                    char = "~"
                elif light > 0.35:
                    color = DEEP
                    char = "·"
                else:
                    color = DARK
                    char = "."

            # Latitude lines
            if abs(lat / 30 - round(lat / 30)) < 0.025:
                char = "·"
                color = CY

            # Longitude lines
            if abs((lon+180) % 30 - 15) < 0.4:
                char = "·"
                color = CY

            # Equator
            if abs(lat) < 0.9:
                char = "─"
                color = CY

            # Spherical edge
            if z < 0.10:
                char = "░"
                color = CY

            grid[py][px] = (char, color)

    # Country boundaries: neighboring geographic regions.
    for py in range(1, h-1):
        for px in range(1, w-1):
            current = land_grid[py][px]

            if current < 0:
                continue

            neighbors = [
                land_grid[py][px-1],
                land_grid[py][px+1],
                land_grid[py-1][px],
                land_grid[py+1][px]
            ]

            if any(n >= 0 and n != current for n in neighbors):
                grid[py][px] = ("·", CY)

    # Geographic event markers
    def mark(lon, lat, symbol, color):
        pos = project(lon, lat, w, h)

        if pos:
            x, y = pos

            if 0 <= x < w and 0 <= y < h:
                grid[y][x] = (symbol, color)

    for lon, lat in floods:
        mark(lon, lat, "■", CY)

    for lon, lat, mag in quakes:
        mark(lon, lat, "◆", BROWN)

    for lon, lat in fires:
        mark(lon, lat, "▲", ORANGE)

    return [
        "".join(color+char for char, color in row) + R
        for row in grid
    ]

# ============================================================
# DASHBOARD
# ============================================================

def build_screen():
    size = shutil.get_terminal_size((40, 30))

    w = max(24, min(40, size.columns-2))
    h = max(12, min((w-2)//2, size.lines-15))

    lines = [
        CY+B+" WORLD MAP // EARTH INTELLIGENCE"+R,
        GR+" GLOBAL MONITORING SYSTEM 5.0"+R,
        "",
        WH+"       PLANET EARTH"+R,
        ""
    ]

    lines.extend(render_globe(w, h))

    lines.extend([
        "",
        CY+"--------------------------------"+R,
        OR+B+f" ▲ WILDFIRES:     {len(fires)}"+R,
        BROWN+B+f" ◆ EARTHQUAKES:   {len(quakes)}"+R,
        CY+B+f" ■ FLOOD ALERTS:  {len(floods)}"+R,
        "",
        LIGHT+" ▓ LAND / TERRAIN"+R,
        BLUE+" ~ OCEANS / WATER"+R,
        ORANGE+" ▲ WILDFIRES"+R,
        BROWN+" ◆ EARTHQUAKES"+R,
        CY+" ■ FLOOD ALERTS"+R,
        CY+"--------------------------------"+R,
        WH+" UTC: "+datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S")+R,
        WH+" DATA: "+last_update+R,
        WH+f" ROTATION: {rotation:.1f}°"+R
    ])

    for error in errors:
        lines.append(YELLOW+" ! "+error+R)

    lines.extend([
        "",
        GREEN+B+" ● GLOBAL MONITOR ACTIVE"+R,
        GR+" CTRL+C TO EXIT"+R
    ])

    return lines

# ============================================================
# STABLE TERMINAL DISPLAY
# ============================================================

def draw(lines):
    sys.stdout.write("\033[H")

    for line in lines:
        sys.stdout.write(line+"\033[K\n")

    sys.stdout.write("\033[J")
    sys.stdout.flush()

# ============================================================
# MAIN ENGINE
# ============================================================

def main():
    global rotation

    sys.stdout.write("\033[2J\033[H\033[?25l")
    sys.stdout.flush()

    try:
        print(CY+B+"WORLD MAP 5.0 INITIALIZING..."+R)

        load_geography()
        update_data()

        last_fetch = time.time()

        while True:

            if time.time() - last_fetch >= 300:
                update_data()
                last_fetch = time.time()

            rotation = (rotation + 0.45) % 360

            draw(build_screen())

            time.sleep(0.35)

    except KeyboardInterrupt:
        pass

    except Exception as e:
        sys.stdout.write("\033[?25h")
        print(OR+B+"SYSTEM ERROR: "+str(e)+R)

    finally:
        sys.stdout.write("\033[?25h\033[2J\033[H")
        sys.stdout.flush()
        print(CY+B+"WORLD MAP OFFLINE"+R)

if __name__ == "__main__":
    main()
