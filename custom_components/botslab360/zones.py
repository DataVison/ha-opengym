"""Zones interdites / murs virtuels lus dans le MapInfo brut.

Les clés exactes du protocole 360 ne sont pas documentées : on récupère
toute structure qui ressemble à ``smartArea`` (listes d'objets avec
``vertexs``), sauf les pièces elles-mêmes. 2 sommets = mur virtuel,
3 et plus = zone. Les clés trouvées sont exposées pour affiner ensuite.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ROOM_KEYS = {"smartArea"}
SKIP_KEYS = {"map"}


@dataclass
class MapZone:
    source: str  # clé du MapInfo d'où vient la zone
    id: Any
    vertices_mm: list[tuple[int, int]]
    zone_type: Any = None

    @property
    def is_wall(self) -> bool:
        return len(self.vertices_mm) == 2

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "id": self.id,
            "type": "mur" if self.is_wall else "zone",
            "type_brut": self.zone_type,
            "points_cm": [[round(x / 10), round(y / 10)] for x, y in self.vertices_mm],
        }


def _items(value: Any) -> list[dict]:
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    return []


def _verts(item: dict) -> list[tuple[int, int]]:
    raw = item.get("vertexs") or item.get("vertexes") or item.get("points") or []
    out = []
    for v in raw:
        if isinstance(v, (list, tuple)) and len(v) >= 2:
            out.append((int(v[0]), int(v[1])))
        elif isinstance(v, dict) and "x" in v and "y" in v:
            out.append((int(v["x"]), int(v["y"])))
    return out


def parse_zones(info: dict[str, Any]) -> list[MapZone]:
    zones: list[MapZone] = []
    for key, value in info.items():
        if key in ROOM_KEYS or key in SKIP_KEYS:
            continue
        for item in _items(value):
            verts = _verts(item)
            if len(verts) >= 2:
                zones.append(MapZone(key, item.get("id"), verts, item.get("type", item.get("forbidType"))))
    return zones


def summarize_keys(info: dict[str, Any]) -> dict[str, str]:
    """Clés du MapInfo et un aperçu court de chaque valeur (sans la grille)."""
    out = {}
    for key, value in info.items():
        if key in SKIP_KEYS:
            out[key] = f"<grille {len(str(value))} car.>"
            continue
        text = repr(value)
        out[key] = text if len(text) <= 160 else text[:157] + "..."
    return out


def draw_zones(img, zones: list[MapZone], to_px, scale: int) -> None:
    """Dessine les zones (rouge translucide) et murs (trait rouge) sur l'image RGBA."""
    from PIL import Image, ImageDraw

    if not zones:
        return
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    red = (230, 60, 60)
    for z in zones:
        pts = [to_px(x / 10, y / 10) for x, y in z.vertices_mm]
        if z.is_wall:
            d.line(pts, fill=red + (255,), width=max(3, scale))
        else:
            d.polygon(pts, fill=red + (70,), outline=red + (255,), width=max(2, scale // 2))
    img.alpha_composite(layer)
