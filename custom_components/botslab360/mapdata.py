"""Carte : récupération brute (MapInfo), décodage de la grille et rendu PNG."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import math
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from botslab360 import Botslab360Client
from botslab360.protocol import PushClient
from botslab360.rooms import COMPOSITE_INFO_TYPE, LOAD_DATA, _map_from_protocol

from .zones import MapZone, draw_zones, parse_zones, summarize_keys

_LOGGER = logging.getLogger(__name__)

ROOM_COLORS = [
    (168, 170, 245), (140, 232, 200), (247, 222, 110), (150, 200, 235),
    (120, 170, 230), (245, 170, 190), (190, 230, 140), (240, 190, 140),
]
WALL = (70, 60, 110)
FLOOR = (225, 225, 228)
BACKGROUND = (0, 0, 0, 0)


def lz4_block_decompress(src: bytes, size: int) -> bytes:
    """Décompression LZ4 « block » en Python pur (pas de dépendance native)."""
    dst = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        dst += src[i:i + lit]
        i += lit
        if i >= n:
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        mlen = token & 15
        if mlen == 15:
            while True:
                b = src[i]
                i += 1
                mlen += b
                if b != 255:
                    break
        mlen += 4
        start = len(dst) - offset
        if offset >= mlen:
            dst += dst[start:start + mlen]
        else:
            for k in range(mlen):
                dst.append(dst[start + k])
    if len(dst) != size:
        raise ValueError(f"LZ4 : taille {len(dst)} au lieu de {size}")
    return bytes(dst)


def room_label(name: str) -> str:
    return "Chambre " + name[5:] if name.startswith("Room ") else name


@dataclass
class MapRoom:
    id: int
    name: str
    vertices_mm: list[tuple[int, int]]
    default_name: str = ""

    def __post_init__(self) -> None:
        if not self.default_name:
            self.default_name = self.name

    def contains_mm(self, x: float, y: float) -> bool:
        inside = False
        pts = self.vertices_mm
        j = len(pts) - 1
        for i, (xi, yi) in enumerate(pts):
            xj, yj = pts[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
                inside = not inside
            j = i
        return inside


@dataclass
class VacuumMap:
    map_id: int
    width: int
    height: int
    resolution: float
    x_min: float
    y_min: float
    grid: bytes
    rooms: list[MapRoom] = field(default_factory=list)
    path_id: int | None = None
    zones: list[MapZone] = field(default_factory=list)
    raw_keys: dict[str, str] = field(default_factory=dict)

    def room_at_cm(self, x_cm: float, y_cm: float) -> MapRoom | None:
        for room in self.rooms:
            if room.contains_mm(x_cm * 10, y_cm * 10):
                return room
        return None


def _decode_name(raw: str) -> str:
    with suppress(Exception):
        return base64.b64decode(raw).decode()
    return raw


def parse_map(info: dict[str, Any]) -> VacuumMap:
    width, height = int(info["width"]), int(info["height"])
    blob = base64.b64decode(str(info["map"]).replace(" ", "+"))
    grid = lz4_block_decompress(blob, width * height)
    rooms = []
    for area in (info.get("smartArea") or {}).get("value") or []:
        verts = [(int(v[0]), int(v[1])) for v in area.get("vertexs") or []]
        if len(verts) >= 3:
            rooms.append(
                MapRoom(int(area["id"]), room_label(_decode_name(area.get("name", ""))), verts)
            )
    zones: list[MapZone] = []
    with suppress(Exception):
        zones = parse_zones(info)
    raw_keys: dict[str, str] = {}
    with suppress(Exception):
        raw_keys = summarize_keys(info)
    return VacuumMap(
        map_id=int(info.get("mapId", 0)),
        width=width,
        height=height,
        resolution=float(info["resolution"]),
        x_min=float(info["x_min"]),
        y_min=float(info["y_min"]),
        grid=grid,
        rooms=rooms,
        path_id=info.get("pathId"),
        zones=zones,
        raw_keys=raw_keys,
    )


async def fetch_raw_map(client: Botslab360Client, device_id: str, timeout: float = 45) -> dict[str, Any]:
    """Demande la carte (même requête que l'app) et renvoie le MapInfo brut."""
    session = client.session
    push = PushClient(
        session.sid, session.push_key,
        host=client._push_host, port=client._push_port,
        client_version=client._push_client_version,
        heartbeat_timeout=client._push_heartbeat_timeout,
        heartbeat_interval=client._push_heartbeat_interval,
    )

    async def wait() -> dict[str, Any]:
        while True:
            event = await push.read_event()
            if event.get("sn") != device_id:
                continue
            protocol = load_protocol(event.get("data"))
            if protocol is None:
                continue
            info = await _map_from_protocol(protocol, http_client=client._http_client)
            if info is not None and "map" in info:
                return info

    async with push:
        waiter = asyncio.create_task(wait())
        await asyncio.sleep(0)
        try:
            await client._post_robot_request(
                device_id=device_id,
                info_type=COMPOSITE_INFO_TYPE,
                data=json.dumps(LOAD_DATA, separators=(",", ":")),
                task_id=str(uuid4()),
                operation="map request",
            )
            return await asyncio.wait_for(waiter, timeout)
        finally:
            if not waiter.done():
                waiter.cancel()
                with suppress(asyncio.CancelledError):
                    await waiter


def load_protocol(data: Any) -> dict[str, Any] | None:
    """Décode le JSON d'un message push (répare les champs vides du robot)."""
    if isinstance(data, dict):
        return data
    if not isinstance(data, str):
        return None
    for text in (data, data.replace(":,", ":null,").replace(":}", ":null}")):
        with suppress(ValueError):
            obj = json.loads(text)
            return obj if isinstance(obj, dict) else None
    return None


def parse_path(data: dict[str, Any]) -> list[tuple[float, float]]:
    """posArray : [[x,y],…] ou [x,y,x,y,…] en mm (origine = base) -> cm."""
    arr = data.get("posArray") or []
    pts: list[tuple[float, float]] = []
    if arr and isinstance(arr[0], (list, tuple)):
        pts = [(float(p[0]), float(p[1])) for p in arr if len(p) >= 2]
    elif arr and isinstance(arr[0], (int, float)):
        pts = [(float(arr[i]), float(arr[i + 1])) for i in range(0, len(arr) - 1, 2)]
    elif arr and isinstance(arr[0], dict):
        pts = [(float(p.get("x", 0)), float(p.get("y", 0))) for p in arr]
    return [(x / 10, y / 10) for x, y in pts]



SCALE = 5


def map_px(vmap: VacuumMap, x_cm: float, y_cm: float, scale: int = SCALE) -> tuple[float, float]:
    """Coordonnées robot (cm, origine = base) -> pixels de l'image rendue."""
    px = (x_cm / 100 - vmap.x_min) / vmap.resolution
    py = (y_cm / 100 - vmap.y_min) / vmap.resolution
    return ((vmap.width - 1 - px + 0.5) * scale, (py + 0.5) * scale)


def calibration_points(vmap: VacuumMap, scale: int = SCALE) -> list[dict]:
    """Format attendu par xiaomi-vacuum-map-card (calibration_source: camera: true)."""
    pts = []
    for x, y in ((0, 0), (100, 0), (0, 100)):
        mx, my = map_px(vmap, x, y, scale)
        pts.append({"vacuum": {"x": x, "y": y}, "map": {"x": round(mx, 2), "y": round(my, 2)}})
    return pts


def room_outlines_cm(vmap: VacuumMap, max_points: int = 40) -> dict[int, dict]:
    """Contours simplifiés (cm) + centre, pour les sélections de pièces de la carte."""
    out = {}
    for room in vmap.rooms:
        verts = room.vertices_mm
        step = max(1, len(verts) // max_points)
        outline = [[round(x / 10), round(y / 10)] for x, y in verts[::step]]
        cx = round(sum(x for x, _ in verts) / len(verts) / 10)
        cy = round(sum(y for _, y in verts) / len(verts) / 10)
        out[room.id] = {"name": room.name, "outline": outline, "x": cx, "y": cy}
    return out


STYLE_LABELS = {"Plan architectural": "plan", "Moderne clair": "clair", "Sombre": "sombre", "Style app 360": "app360"}


STYLES = {
    "clair": dict(bg=(0,0,0,0), floor=(236,238,242), wall=(58,64,84), wall_w=1.6, shadow=True,
        rooms=[(155,163,255),(110,214,184),(255,207,102),(118,190,240),(242,140,170),(170,214,120),(245,170,120),(190,160,240)],
        room_alpha=235, label_bg=(255,255,255,235), label_fg=(40,44,60), robot=(108,92,231), dock=(46,190,120), path=(255,255,255,210), outline=None),
    "sombre": dict(bg=(0,0,0,0), floor=(44,48,58), wall=(200,206,222), wall_w=1.4, shadow=False,
        rooms=[(98,108,220),(46,170,140),(214,160,46),(56,140,200),(200,80,120),(120,170,70),(210,120,70),(150,110,210)],
        room_alpha=200, label_bg=(20,22,28,220), label_fg=(235,238,245), robot=(255,255,255), dock=(46,210,130), path=(255,255,255,170), outline=None),
    "plan": dict(bg=(0,0,0,0), floor=(252,252,250), wall=(30,30,34), wall_w=2.2, shadow=True,
        rooms=[(110,120,240),(40,180,140),(230,170,30),(40,150,220),(220,80,120),(120,180,60),(230,130,60),(150,100,220)],
        room_alpha=38, label_bg=(255,255,255,200), label_fg=(30,30,34), robot=(230,70,60), dock=(30,30,34), path=(230,70,60,200), outline=3),
    "app360": dict(bg=(0,0,0,0), floor=(232,232,238), wall=(78,70,120), wall_w=1.8, shadow=False,
        rooms=[(170,172,248),(146,234,206),(248,226,118),(150,204,238),(122,176,232),(245,170,190),(190,230,140),(240,190,140)],
        room_alpha=255, label_bg=(110,110,130,190), label_fg=(255,255,255), robot=(108,80,240), dock=(70,190,110), path=(255,255,255,220), outline=None),
}

_FONT_PATH = __import__("os").path.join(__import__("os").path.dirname(__file__), "DejaVuSans-latin.ttf")


def _font(size):
    """Police embarquée (accents français), repli sur la police intégrée de Pillow."""
    from PIL import ImageFont
    try:
        return ImageFont.truetype(_FONT_PATH, size)
    except OSError:
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()

def _smooth_mask(mask, S, blur):
    from PIL import Image, ImageFilter
    m = mask.resize((mask.width*S, mask.height*S), Image.BILINEAR)
    if blur: m = m.filter(ImageFilter.GaussianBlur(blur))
    return m.point(lambda v: 255 if v > 127 else 0)

def render_png(vmap, robot_cm=None, heading_mrad=None, path_cm=(), style="plan", S=SCALE):
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps
    st = STYLES[style]
    w, h, res = vmap.width, vmap.height, vmap.resolution
    g = vmap.grid
    floor = Image.frombytes("L", (w, h), bytes(255 if v == 255 else 0 for v in g))
    wall = Image.frombytes("L", (w, h), bytes(255 if v == 0 else 0 for v in g))
    floor = ImageOps.mirror(floor); wall = ImageOps.mirror(wall)
    W, H = w*S, h*S
    floor_s = _smooth_mask(ImageChops.lighter(floor, wall), S, S*0.6)   # sol = intérieur (murs inclus)
    wall_s = _smooth_mask(wall, S, S*0.45)
    def P(x_cm, y_cm):
        px = (x_cm/100 - vmap.x_min)/res; py = (y_cm/100 - vmap.y_min)/res
        return ((w - 1 - px + 0.5)*S, (py + 0.5)*S)
    img = Image.new("RGBA", (W, H), st["bg"])
    if st["shadow"]:
        sh = Image.new("RGBA", (W, H), (0,0,0,0)); sh.putalpha(floor_s.filter(ImageFilter.GaussianBlur(S*2)).point(lambda v: v*45//255))
        img.alpha_composite(sh, (int(S*0.8), int(S*1.2)))
    img.paste(Image.new("RGBA", (W, H), st["floor"]+(255,)), (0,0), floor_s)
    # pièces : étiquetage par pixel (grille), trous comblés, puis contours lissés
    lab = Image.new("L", (w, h), 0); ld = ImageDraw.Draw(lab)
    for r in vmap.rooms:
        ld.polygon([((x/1000 - vmap.x_min)/res, (y/1000 - vmap.y_min)/res) for x, y in r.vertices_mm], fill=r.id + 1)
    lab = ImageOps.mirror(lab)
    inside = ImageChops.lighter(floor, wall)
    lab = ImageChops.darker(lab, inside)
    for _ in range(8):  # étend les pièces aux pixels de sol non attribués
        grown = lab.filter(ImageFilter.MaxFilter(3))
        empty = ImageChops.darker(inside, lab.point(lambda v: 255 if v == 0 else 0))
        lab = ImageChops.add(lab, ImageChops.darker(grown, empty))
    for r in vmap.rooms:
        col = st["rooms"][r.id % len(st["rooms"])]
        m = _smooth_mask(lab.point(lambda v, k=r.id + 1: 255 if v == k else 0), S, S*0.7)
        m = ImageChops.multiply(m, floor_s)
        if st["room_alpha"]:
            img.paste(Image.new("RGBA", (W, H), col + (255,)), (0, 0), m.point(lambda v: v * st["room_alpha"] // 255))
        if st["outline"]:
            edge = ImageChops.subtract(m, m.filter(ImageFilter.MinFilter(2*st["outline"]+1)))
            img.paste(Image.new("RGBA", (W, H), col + (255,)), (0, 0), edge)
    # murs
    img.paste(Image.new("RGBA", (W, H), st["wall"]+(255,)), (0,0), wall_s)
    # zones interdites / murs virtuels
    with suppress(Exception):
        draw_zones(img, vmap.zones, P, S)
    d = ImageDraw.Draw(img)
    # trajet
    if len(path_cm) >= 2:
        d.line([P(*p) for p in path_cm], fill=st["path"], width=max(2, S//2), joint="curve")
    # étiquettes
    f = _font(int(S*4.6))
    for r in vmap.rooms:
        xs = [x for x,_ in r.vertices_mm]; ys = [y for _,y in r.vertices_mm]
        cx, cy = P(sum(xs)/len(xs)/10, sum(ys)/len(ys)/10)
        tw = d.textlength(r.name, font=f); th = S*4.6
        box = [cx - tw/2 - S*1.6, cy - th/2 - S*0.9, cx + tw/2 + S*1.6, cy + th/2 + S*0.9]
        if st["label_bg"][3]: d.rounded_rectangle(box, radius=(box[3]-box[1])/2, fill=st["label_bg"])
        d.text((cx, cy), r.name, font=f, fill=st["label_fg"], anchor="mm")
    # base
    bx, by = P(0, 0); s = S*2.6
    d.rounded_rectangle([bx-s, by-s, bx+s, by+s], radius=S, fill=st["dock"]+(255,), outline=(255,255,255,255), width=max(1,S//3))
    d.line([bx-s*0.35, by-s*0.5, bx-s*0.35, by+s*0.5], fill=(255,255,255,255), width=max(1,S//3))
    d.line([bx+s*0.35, by-s*0.5, bx+s*0.35, by+s*0.5], fill=(255,255,255,255), width=max(1,S//3))
    # robot
    if robot_cm:
        rx, ry = P(*robot_cm); R = S*3.2
        glow = Image.new("RGBA", (W, H), (0,0,0,0)); gd = ImageDraw.Draw(glow)
        gd.ellipse([rx-R*2.2, ry-R*2.2, rx+R*2.2, ry+R*2.2], fill=st["robot"]+(70,))
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(S*1.5)))
        d = ImageDraw.Draw(img)
        d.ellipse([rx-R, ry-R, rx+R, ry+R], fill=st["robot"]+(255,), outline=(255,255,255,255), width=max(2,S//2))
        if heading_mrad is not None:
            a = heading_mrad/1000
            hx, hy = rx - math.cos(a)*R*0.55, ry + math.sin(a)*R*0.55
            d.ellipse([hx-R*0.28, hy-R*0.28, hx+R*0.28, hy+R*0.28], fill=(255,255,255,255) if style!="sombre" else (30,30,40,255))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False, compress_level=6)
    return buf.getvalue()
