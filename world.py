

import os
import sys
import json
import math
import time
import shutil
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

# =====================================================
# WORLD MAP 6.0 - EARTH INTELLIGENCE
# All color identifiers use C_ prefix.
# No OR or GR variables exist in this program.
# =====================================================

RESET = "\033[0m"
BOLD = "\033[1m"

C_CYAN = "\033[38;5;51m"
C_BLUE = "\033[38;5;39m"
C_DEEP = "\033[38;5;17m"
C_GREEN = "\033[38;5;70m"
C_LIGHT = "\033[38;5;120m"
C_ORANGE = "\033[38;5;208m"
C_BROWN = "\033[38;5;130m"
C_WHITE = "\033[97m"
C_GRAY = "\033[90m"
C_YELLOW = "\033[38;5;226m"

GEO_FILE = "world_countries.geojson"

GEO_URL = (
    "https://raw.githubusercontent.com/nvkelso/"
    "natural-earth-vector/master/geojson/"
    "ne_110m_admin_0_countries.geojson"
)

shapes = []
fires = []
quakes = []
floods = []
errors = []

rotation = 0.0
last_update = "WAITING"


# =====================================================
# NETWORK
# =====================================================

def download(url, timeout=20):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "WorldMap6-iSH"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


# =====================================================
# GEOGRAPHY
# =====================================================

def load_world():
    global shapes

    if not os.path.exists(GEO_FILE):
        print(C_CYAN + "DOWNLOADING EARTH GEOGRAPHY..." + RESET)

        raw = download(GEO_URL, 45)

        with open(GEO_FILE, "wb") as file:
            file.write(raw)

    with open(GEO_FILE, encoding="utf-8") as file:
        data = json.load(file)

    shapes = []

    for feature in data["features"]:
        geometry = feature.get("geometry")

        if not geometry:
            continue

        if geometry["type"] == "Polygon":
            polygons = [geometry["coordinates"]]

        elif geometry["type"] == "MultiPolygon":
            polygons = geometry["coordinates"]

        else:
            continue

        for polygon in polygons:
            if polygon and polygon[0]:
                shapes.append(polygon)

    if not shapes:
        raise RuntimeError("No geographic boundaries loaded")

    print(C_LIGHT + "EARTH GEOGRAPHY READY" + RESET)


def point_in_ring(lon, lat, ring):
    inside = False
    j = len(ring) - 1

    for i in range(len(ring)):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[j][0], ring[j][1]

        # Handle longitude crossing at the date line.
        x1 = lon + ((x1 - lon + 180) % 360 - 180)
        x2 = lon + ((x2 - lon + 180) % 360 - 180)

        if (y1 > lat) != (y2 > lat):
            cross = x1 + (x2-x1) * (lat-y1) / (
                y2-y1 + 1e-12
            )

            if cross > lon:
                inside = not inside

        j = i

    return inside


def is_land(lon, lat):
    for polygon in shapes:
        if not point_in_ring(lon, lat, polygon[0]):
            continue

        # Exclude holes such as inland lakes.
        if any(
            point_in_ring(lon, lat, hole)
            for hole in polygon[1:]
        ):
            continue

        return True

    return False


# =====================================================
# WILDFIRE DATA - NASA EONET
# =====================================================

def get_fires():
    try:
        url = (
            "https://eonet.gsfc.nasa.gov/api/v3/events"
            "?category=wildfires&status=open&limit=100"
        )

        data = json.loads(download(url))
        result = []

        for event in data.get("events", []):
            for geometry in event.get("geometry", []):
                coords = geometry.get("coordinates", [])

                if geometry.get("type") != "Point":
                    continue

                if len(coords) < 2:
                    continue

                lon = float(coords[0])
                lat = float(coords[1])

                if is_land(lon, lat):
                    result.append((lon, lat))

                break

        return result

    except Exception:
        errors.append("NASA FIRE FEED UNAVAILABLE")
        return []


# =====================================================
# EARTHQUAKE DATA - USGS
# =====================================================

def get_quakes():
    try:
        url = (
            "https://earthquake.usgs.gov/earthquakes/feed/"
            "v1.0/summary/all_day.geojson"
        )

        data = json.loads(download(url))
        result = []

        for feature in data.get("features", []):
            coords = feature["geometry"]["coordinates"]
            magnitude = feature["properties"].get("mag") or 0

            result.append((
                float(coords[0]),
                float(coords[1]),
                float(magnitude)
            ))

        return result

    except Exception:
        errors.append("USGS FEED UNAVAILABLE")
        return []


# =====================================================
# FLOOD DATA - GDACS
# =====================================================

def get_floods():
    try:
        root = ET.fromstring(
            download("https://www.gdacs.org/xml/rss.xml")
        )

        result = []

        for item in root.findall(".//item"):
            title = item.findtext("title", "")

            if "flood" not in title.lower():
                continue

            for child in item:
                if child.tag.endswith("point") and child.text:
                    values = child.text.split()

                    if len(values) >= 2:
                        lat = float(values[0])
                        lon = float(values[1])
                        result.append((lon, lat))

                    break

        return result

    except Exception:
        errors.append("GDACS FLOOD FEED UNAVAILABLE")
        return []


# =====================================================
# DATA REFRESH
# =====================================================

def refresh_data():
    global fires, quakes, floods, errors, last_update

    errors = []

    fires = get_fires()
    quakes = get_quakes()
    floods = get_floods()

    last_update = datetime.now(timezone.utc).strftime(
        "%H:%M:%S UTC"
    )


# =====================================================
# SPHERICAL EARTH PROJECTION
# =====================================================

def project(lon, lat, width, height):
    radius_x = (width - 2) / 2
    radius_y = (height - 2) / 2

    longitude = math.radians(lon - rotation)
    latitude = math.radians(lat)

    x = math.cos(latitude) * math.sin(longitude)
    y = math.sin(latitude)
    z = math.cos(latitude) * math.cos(longitude)

    if z <= 0:
        return None

    px = round((width - 1) / 2 + x * radius_x)
    py = round((height - 1) / 2 - y * radius_y)

    return px, py


# =====================================================
# EARTH RENDERER
# =====================================================

def render_earth(width, height):
    rx = (width - 2) / 2
    ry = (height - 2) / 2

    grid = [
        [(" ", RESET) for _ in range(width)]
        for _ in range(height)
    ]

    land_grid = [
        [False for _ in range(width)]
        for _ in range(height)
    ]

    for y in range(height):
        for x in range(width):

            nx = (x - (width-1)/2) / rx
            ny = ((height-1)/2 - y) / ry

            distance = nx*nx + ny*ny

            if distance > 1:
                continue

            z = math.sqrt(1-distance)

            lat = math.degrees(math.asin(ny))
            lon = math.degrees(math.atan2(nx,z))
            lon = ((lon + rotation + 180) % 360) - 180

            land = is_land(lon, lat)
            light = 0.25 + 0.75*z

            terrain = (
                math.sin(math.radians(lon*4)) *
                math.cos(math.radians(lat*5))
            )

            if land:
                land_grid[y][x] = True

                if light > 0.7:
                    color = C_LIGHT
                elif light > 0.35:
                    color = C_GREEN
                else:
                    color = "\033[38;5;22m"

                char = "▓" if terrain > 0 else "▒"

            else:
                if light > 0.65:
                    color = C_BLUE
                    char = "~"
                elif light > 0.35:
                    color = C_DEEP
                    char = "·"
                else:
                    color = "\033[38;5;16m"
                    char = "."

            # Geographic grid
            if abs(lat / 30 - round(lat / 30)) < 0.025:
                char = "·"
                color = C_CYAN

            if abs((lon + 180) % 30 - 15) < 0.35:
                char = "·"
                color = C_CYAN

            # Sphere edge
            if z < 0.10:
                char = "░"
                color = C_CYAN

            grid[y][x] = (char, color)

    # Country borders approximated from neighboring land cells.
    for y in range(1, height-1):
        for x in range(1, width-1):

            if not land_grid[y][x]:
                continue

            neighbors = [
                land_grid[y][x-1],
                land_grid[y][x+1],
                land_grid[y-1][x],
                land_grid[y+1][x]
            ]

            if not all(neighbors):
                grid[y][x] = ("·", C_CYAN)

    # Event markers
    def marker(lon, lat, symbol, color):
        point = project(lon, lat, width, height)

        if point is None:
            return

        x, y = point

        if 0 <= x < width and 0 <= y < height:
            grid[y][x] = (symbol, color)

    for lon, lat in floods:
        marker(lon, lat, "■", C_CYAN)

    for lon, lat, magnitude in quakes:
        marker(lon, lat, "◆", C_BROWN)

    for lon, lat in fires:
        marker(lon, lat, "▲", C_ORANGE)

    return [
        "".join(color + char for char, color in row) + RESET
        for row in grid
    ]


# =====================================================
# DASHBOARD
# =====================================================

def build_dashboard():
    terminal = shutil.get_terminal_size((40, 30))

    width = max(24, min(38, terminal.columns-2))
    height = max(12, min(width//2, terminal.lines-15))

    lines = [
        C_CYAN + BOLD + " WORLD MAP 6.0" + RESET,
        C_GRAY + " EARTH INTELLIGENCE SYSTEM" + RESET,
        "",
        C_WHITE + "       PLANET EARTH" + RESET,
        ""
    ]

    lines.extend(render_earth(width, height))

    lines.extend([
        "",
        C_CYAN + "------------------------------" + RESET,
        C_ORANGE + f" ▲ ACTIVE FIRES: {len(fires)}" + RESET,
        C_BROWN + f" ◆ EARTHQUAKES: {len(quakes)}" + RESET,
        C_CYAN + f" ■ FLOOD ALERTS: {len(floods)}" + RESET,
        "",
        C_LIGHT + " ▓ LAND" + RESET,
        C_BLUE + " ~ OCEANS" + RESET,
        C_ORANGE + " ▲ FIRES" + RESET,
        C_BROWN + " ◆ EARTHQUAKES" + RESET,
        C_CYAN + " ■ FLOODS" + RESET,
        C_CYAN + "------------------------------" + RESET,
        C_WHITE + " UTC: " + datetime.now(
            timezone.utc
        ).strftime("%H:%M:%S") + RESET,
        C_WHITE + " DATA: " + last_update + RESET,
        C_WHITE + f" ROTATION: {rotation:.1f}°" + RESET
    ])

    for error in errors:
        lines.append(C_YELLOW + "! " + error + RESET)

    lines.extend([
        "",
        C_LIGHT + BOLD + " ● MONITOR ACTIVE" + RESET,
        C_GRAY + " CTRL+C TO EXIT" + RESET
    ])

    return lines


# =====================================================
# DISPLAY
# =====================================================

def draw(lines):
    sys.stdout.write("\033[H")

    for line in lines:
        sys.stdout.write(line + "\033[K\n")

    sys.stdout.write("\033[J")
    sys.stdout.flush()


# =====================================================
# MAIN
# =====================================================

def main():
    global rotation

    sys.stdout.write("\033[2J\033[H\033[?25l")
    sys.stdout.flush()

    try:
        print(C_CYAN + BOLD + "INITIALIZING WORLD MAP 6.0..." + RESET)

        load_world()
        refresh_data()

        last_refresh = time.time()

        while True:

            if time.time() - last_refresh >= 300:
                refresh_data()
                last_refresh = time.time()

            rotation = (rotation + 0.5) % 360

            draw(build_dashboard())

            time.sleep(0.4)

    except KeyboardInterrupt:
        pass

    except Exception as error:
        print(
            C_ORANGE + BOLD +
            "SYSTEM ERROR: " + str(error) +
            RESET
        )

    finally:
        sys.stdout.write("\033[?25h")
        sys.stdout.flush()
        print(C_CYAN + BOLD + "WORLD MAP STOPPED" + RESET)


if __name__ == "__main__":
    main()
