#!/usr/bin/env python3
"""Sanity check the generated ``open-mitsumi`` KiCad board.

Parses ``open-mitsumi.kicad_pcb`` back in and verifies the things that matter
for a membrane clone:

    * S-expression nesting is balanced and every net reference is declared
    * board envelope is 441.0 x 134.9 mm and every feature sits inside it
    * one uniform track width, one uniform contact pad size
    * the two pads of a key are on different nets, connector pins are unique
    * every key's connector nets match ``A500_keyboard_schematic_nocash.txt``
    * copper to copper clearance between different nets

It also renders ``open-mitsumi-preview.png`` next to the board so the result
can be compared against the source artwork by eye.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

FAILURES: list[str] = []

BOARD_W_MM, BOARD_H_MM = 441.0, 134.9
# The source renderings are 3125 x 956 px over the full outline, i.e. exactly
# 180 dpi.  The preview is drawn on the same grid so the two can be overlaid.
ARTWORK_PX = (3125, 956)
PREVIEW_DPI = 180
BOARD_RGB = (29, 78, 29)         # same bare-board green as the artwork

CONNECTOR_SIGNALS = {
    "CON01": "X4", "CON02": "X5", "CON03": "X6", "CON04": "X7",
    "CON05": "X3", "CON06": "RSH", "CON07": "X2", "CON08": "RAL",
    "CON09": "VCC", "CON10": "RAM", "CON11": "CTL", "CON12": "LSH",
    "CON13": "LAL", "CON14": "LAM", "CON15": "Y14", "CON16": "Y13",
    "CON17": "Y12", "CON18": "Y11", "CON19": "Y10", "CON20": "Y9",
    "CON21": "Y8", "CON22": "Y7", "CON23": "Y6", "CON24": "Y5",
    "CON25": "Y4", "CON26": "Y3", "CON27": "Y2", "CON28": "Y1",
    "CON29": "Y0", "CON30": "GND", "CON31": "LED",
}

SCHEMATIC_KEY_NETS = {
    # Amiga 500 keyboard matrix from docs/A500_keyboard_schematic_nocash.txt.
    "KP_ASTERISK": {"X7", "Y14"}, "BLANK2": {"X6", "Y14"},
    "CAPSLOCK": {"X5", "Y14"}, "TAB": {"X4", "Y14"},
    "GRAVE": {"X3", "Y14"}, "ESC": {"X2", "Y14"},
    "KP_PLUS": {"X7", "Y13"}, "Z": {"X6", "Y13"},
    "A": {"X5", "Y13"}, "Q": {"X4", "Y13"},
    "1": {"X3", "Y13"}, "KP_LPAREN": {"X2", "Y13"},
    "KP9": {"X7", "Y12"}, "X": {"X6", "Y12"},
    "S": {"X5", "Y12"}, "W": {"X4", "Y12"},
    "2": {"X3", "Y12"}, "F1": {"X2", "Y12"},
    "KP6": {"X7", "Y11"}, "C": {"X6", "Y11"},
    "D": {"X5", "Y11"}, "E": {"X4", "Y11"},
    "3": {"X3", "Y11"}, "F2": {"X2", "Y11"},
    "KP3": {"X7", "Y10"}, "V": {"X6", "Y10"},
    "F": {"X5", "Y10"}, "R": {"X4", "Y10"},
    "4": {"X3", "Y10"}, "F3": {"X2", "Y10"},
    "KP_PERIOD": {"X7", "Y9"}, "B": {"X6", "Y9"},
    "G": {"X5", "Y9"}, "T": {"X4", "Y9"},
    "5": {"X3", "Y9"}, "F4": {"X2", "Y9"},
    "KP8": {"X7", "Y8"}, "N": {"X6", "Y8"},
    "H": {"X5", "Y8"}, "Y": {"X4", "Y8"},
    "6": {"X3", "Y8"}, "F5": {"X2", "Y8"},
    "KP5": {"X7", "Y7"}, "M": {"X6", "Y7"},
    "J": {"X5", "Y7"}, "U": {"X4", "Y7"},
    "7": {"X3", "Y7"}, "KP_RPAREN": {"X2", "Y7"},
    "KP2": {"X7", "Y6"}, "COMMA": {"X6", "Y6"},
    "K": {"X5", "Y6"}, "I": {"X4", "Y6"},
    "8": {"X3", "Y6"}, "F6": {"X2", "Y6"},
    "KP_ENTER": {"X7", "Y5"}, "PERIOD": {"X6", "Y5"},
    "L": {"X5", "Y5"}, "O": {"X4", "Y5"},
    "9": {"X3", "Y5"}, "KP_SLASH": {"X2", "Y5"},
    "KP7": {"X7", "Y4"}, "SLASH": {"X6", "Y4"},
    "SEMICOLON": {"X5", "Y4"}, "P": {"X4", "Y4"},
    "0": {"X3", "Y4"}, "F7": {"X2", "Y4"},
    "KP4": {"X7", "Y3"}, "QUOTE": {"X5", "Y3"},
    "LBRACKET": {"X4", "Y3"}, "MINUS": {"X3", "Y3"},
    "F8": {"X2", "Y3"},
    "KP1": {"X7", "Y2"}, "SPACE": {"X6", "Y2"},
    "BLANK1": {"X5", "Y2"}, "RBRACKET": {"X4", "Y2"},
    "EQUAL": {"X3", "Y2"}, "F9": {"X2", "Y2"},
    "KP0": {"X7", "Y1"}, "BACKSPACE": {"X6", "Y1"},
    "DEL": {"X5", "Y1"}, "RETURN_A": {"X4", "Y1"},
    "RETURN_B": {"X4", "Y1"}, "BACKSLASH": {"X3", "Y1"},
    "F10": {"X2", "Y1"},
    "KP_MINUS": {"X7", "Y0"}, "DOWN": {"X6", "Y0"},
    "RIGHT": {"X5", "Y0"}, "LEFT": {"X4", "Y0"},
    "UP": {"X3", "Y0"}, "HELP": {"X2", "Y0"},
    # Direct-to-ground modifier and LED contacts on the membrane tail.
    "RSHIFT": {"RSH", "GND"}, "RALT": {"RAL", "GND"},
    "RAMIGA": {"RAM", "GND"}, "LSHIFT_A": {"LSH", "GND"},
    "LSHIFT_B": {"LSH", "GND"}, "LALT": {"LAL", "GND"},
    "LAMIGA": {"LAM", "GND"}, "CTRL": {"CTL", "GND"},
    "CAPSLOCK_LED": {"VCC", "LED"},
}


def check(condition: bool, message: str) -> None:
    status = "ok  " if condition else "FAIL"
    print(f"  [{status}] {message}")
    if not condition:
        FAILURES.append(message)


# --------------------------------------------------------------------------
def parse_sexpr(text: str):
    tokens = re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+', text)
    stack: list[list] = [[]]
    for token in tokens:
        if token == "(":
            stack.append([])
        elif token == ")":
            node = stack.pop()
            if not stack:
                raise ValueError("unbalanced closing parenthesis")
            stack[-1].append(node)
        elif token.startswith('"'):
            stack[-1].append(token[1:-1].replace('\\"', '"'))
        else:
            stack[-1].append(token)
    if len(stack) != 1:
        raise ValueError("unbalanced opening parenthesis")
    return stack[0][0]


def children(node, tag):
    return [c for c in node if isinstance(c, list) and c and c[0] == tag]


def child(node, tag):
    found = children(node, tag)
    return found[0] if found else None


def numbers(node, start=1):
    return [float(v) for v in node[start:] if isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v)]


# --------------------------------------------------------------------------
def collect(pcb):
    nets = {int(n[1]): n[2] for n in children(pcb, "net")}

    segments = []
    for s in children(pcb, "segment"):
        start = numbers(child(s, "start"))
        end = numbers(child(s, "end"))
        segments.append({
            "start": (start[0], start[1]),
            "end": (end[0], end[1]),
            "width": numbers(child(s, "width"))[0],
            "layer": child(s, "layer")[1],
            "net": int(child(s, "net")[1]),
        })

    vias = []
    for v in children(pcb, "via"):
        at = numbers(child(v, "at"))
        vias.append({
            "at": (at[0], at[1]),
            "size": numbers(child(v, "size"))[0],
            "drill": numbers(child(v, "drill"))[0],
            "net": int(child(v, "net")[1]),
        })

    footprints = []
    for f in children(pcb, "footprint"):
        at = numbers(child(f, "at"))
        angle = at[2] if len(at) > 2 else 0.0
        ref = ""
        value = ""
        for p in children(f, "property"):
            if p[1] == "Reference":
                ref = p[2]
            elif p[1] == "Value":
                value = p[2]
        pads = []
        for p in children(f, "pad"):
            pat = numbers(child(p, "at"))
            prot = pat[2] if len(pat) > 2 else 0.0
            size = numbers(child(p, "size"))
            net_node = child(p, "net")
            local = (pat[0], pat[1])
            ca, sa = math.cos(math.radians(-angle)), math.sin(math.radians(-angle))
            world = (at[0] + local[0] * ca - local[1] * sa,
                     at[1] + local[0] * sa + local[1] * ca)
            pads.append({
                "number": p[1],
                "type": p[2],
                "shape": p[3],
                "at": world,
                "angle": (prot + angle) % 360.0,
                "size": (size[0], size[1]),
                "net": int(net_node[1]) if net_node else 0,
                "layers": [c for c in child(p, "layers")[1:]],
                "drill": child(p, "drill"),
            })
        texts = []
        for t in children(f, "fp_text"):
            tat = numbers(child(t, "at"))
            font = child(child(t, "effects"), "font")
            fsize = numbers(child(font, "size"))
            texts.append({
                "kind": t[1],
                "text": t[2],
                "at": (at[0] + tat[0], at[1] + tat[1]),
                "angle": (tat[2] if len(tat) > 2 else 0.0) % 360.0,
                "layer": child(t, "layer")[1],
                "size": fsize[0],
                "thickness": numbers(child(font, "thickness"))[0],
            })
        footprints.append({"lib": f[1], "ref": ref, "value": value, "at": (at[0], at[1]),
                           "pads": pads, "texts": texts})

    edges = []
    # Keep document order: the outline is emitted as a single path, and the
    # preview needs to be able to close it back into a polygon.
    for e in pcb:
        if not isinstance(e, list) or e[0] not in ("gr_line", "gr_arc"):
            continue
        if child(e, "layer")[1] != "Edge.Cuts":
            continue
        item = {"kind": e[0], "start": tuple(numbers(child(e, "start"))[:2]),
                "end": tuple(numbers(child(e, "end"))[:2])}
        mid = child(e, "mid")
        if mid:
            item["mid"] = tuple(numbers(mid)[:2])
        edges.append(item)

    return nets, segments, vias, footprints, edges


# --------------------------------------------------------------------------
def segment_distance(a0, a1, b0, b1) -> float:
    def clamp(v, lo, hi):
        return max(lo, min(hi, v))

    def point_seg(p, q0, q1):
        dx, dy = q1[0] - q0[0], q1[1] - q0[1]
        denom = dx * dx + dy * dy
        t = 0.0 if denom < 1e-12 else clamp(((p[0] - q0[0]) * dx + (p[1] - q0[1]) * dy) / denom, 0.0, 1.0)
        return math.hypot(p[0] - (q0[0] + t * dx), p[1] - (q0[1] + t * dy))

    d1x, d1y = a1[0] - a0[0], a1[1] - a0[1]
    d2x, d2y = b1[0] - b0[0], b1[1] - b0[1]
    denom = d1x * d2y - d1y * d2x
    if abs(denom) > 1e-12:
        t = ((b0[0] - a0[0]) * d2y - (b0[1] - a0[1]) * d2x) / denom
        u = ((b0[0] - a0[0]) * d1y - (b0[1] - a0[1]) * d1x) / denom
        if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
            return 0.0
    return min(point_seg(a0, b0, b1), point_seg(a1, b0, b1),
               point_seg(b0, a0, a1), point_seg(b1, a0, a1))


def clearance_check(segments, min_gap: float, cell: float = 6.0):
    """Grid-bucketed nearest approach between copper of different nets."""
    worst = (1e9, None)
    buckets = bucket_segments(segments, cell)

    checked: set[tuple[int, int]] = set()
    for (layer, gx, gy), items in buckets.items():
        near = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                near.extend(buckets.get((layer, gx + dx, gy + dy), ()))
        for i in items:
            si = segments[i]
            for j in near:
                if j <= i or segments[j]["net"] == si["net"]:
                    continue
                key = (i, j)
                if key in checked:
                    continue
                checked.add(key)
                sj = segments[j]
                gap = segment_distance(si["start"], si["end"], sj["start"], sj["end"]) \
                    - (si["width"] + sj["width"]) / 2
                if gap < worst[0]:
                    worst = (gap, (si, sj))
                    if gap < -0.5:
                        return worst
    return worst


# --------------------------------------------------------------------------
# Geometric connectivity - the netlist the copper actually implements
# --------------------------------------------------------------------------
def bucket_segments(segments, cell: float):
    buckets: dict[tuple[str, int, int], list[int]] = defaultdict(list)
    for i, s in enumerate(segments):
        x0, x1 = sorted((s["start"][0], s["end"][0]))
        y0, y1 = sorted((s["start"][1], s["end"][1]))
        for gx in range(int(x0 // cell), int(x1 // cell) + 1):
            for gy in range(int(y0 // cell), int(y1 // cell) + 1):
                buckets[(s["layer"], gx, gy)].append(i)
    return buckets


def pad_axes(angle_deg: float) -> tuple[float, float]:
    """Unit vector of the pad's long axis in board space (Y downwards)."""
    a = math.radians(angle_deg)
    return math.cos(a), -math.sin(a)


def rect_corners(centre, size, angle_deg):
    ex, ey = pad_axes(angle_deg)
    px, py = -ey, ex
    hw, hh = size[0] / 2, size[1] / 2
    return [(centre[0] + ex * hw * sx + px * hh * sy,
             centre[1] + ey * hw * sx + py * hh * sy)
            for sx, sy in ((1, 1), (1, -1), (-1, -1), (-1, 1))]


def rects_overlap(a, b) -> bool:
    for quad in (a, b):
        for i in range(len(quad)):
            ex = quad[(i + 1) % len(quad)][0] - quad[i][0]
            ey = quad[(i + 1) % len(quad)][1] - quad[i][1]
            norm = math.hypot(ex, ey)
            if norm < 1e-12:
                continue
            ax, ay = -ey / norm, ex / norm
            pa = [p[0] * ax + p[1] * ay for p in a]
            pb = [p[0] * ax + p[1] * ay for p in b]
            if max(pa) < min(pb) or max(pb) < min(pa):
                return False
    return True


def point_in_pad(point, pad, margin: float = 0.0) -> bool:
    ex, ey = pad_axes(pad["angle"])
    dx, dy = point[0] - pad["at"][0], point[1] - pad["at"][1]
    u = dx * ex + dy * ey
    v = -dx * ey + dy * ex
    return abs(u) <= pad["size"][0] / 2 + margin and abs(v) <= pad["size"][1] / 2 + margin


def build_polylines(segments):
    """Chain segments back into tracks by shared end points."""
    adj = defaultdict(list)

    def key(seg, end):
        p = seg[end]
        return seg["layer"], round(p[0], 4), round(p[1], 4)

    for i, s in enumerate(segments):
        adj[key(s, "start")].append(i)
        adj[key(s, "end")].append(i)

    seen: set[int] = set()
    polys = []
    for i, s in enumerate(segments):
        if i in seen:
            continue
        seen.add(i)
        chain = [i]
        ends = [key(s, "start"), key(s, "end")]
        for k, node in enumerate(ends):
            cur = node
            while len(adj[cur]) == 2:
                nxt = [j for j in adj[cur] if j not in seen]
                if not nxt:
                    break
                j = nxt[0]
                seen.add(j)
                chain.append(j)
                t = segments[j]
                a, b = key(t, "start"), key(t, "end")
                cur = b if a == cur else a
            ends[k] = cur
        polys.append({
            "segs": chain, "ends": ends, "net": s["net"], "layer": s["layer"],
            "length": sum(math.dist(segments[j]["start"], segments[j]["end"]) for j in chain),
        })
    return polys


def resolve_terminal(node, vias, footprints):
    """Map a track end onto the pad or via it lands in, if any."""
    layer, x, y = node
    for v in vias:
        if math.dist((x, y), v["at"]) <= v["size"] / 2 + 0.05:
            return "via", round(v["at"][0], 3), round(v["at"][1], 3)
    if layer == "F.Cu":
        for f in footprints:
            for pi, p in enumerate(f["pads"]):
                if p["type"] == "smd" and point_in_pad((x, y), p, 0.05):
                    return "pad", f["ref"], pi
    return node


def redundant_tracks(segments, vias, footprints):
    """Tracks that duplicate a connection something else already makes."""
    polys = build_polylines(segments)
    pairs = defaultdict(list)
    loops = []
    for p in polys:
        a = resolve_terminal(p["ends"][0], vias, footprints)
        b = resolve_terminal(p["ends"][1], vias, footprints)
        if a == b:
            loops.append(p)
        else:
            pairs[(p["layer"], frozenset((a, b)))].append(p)
    duplicates = [g for g in pairs.values() if len(g) > 1]
    return polys, loops, duplicates


class UnionFind:
    def __init__(self):
        self.parent: dict[object, object] = {}

    def find(self, a):
        self.parent.setdefault(a, a)
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = self.parent[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def geometric_nets(segments, vias, footprints, cell: float = 4.0):
    """Union everything whose copper physically overlaps."""
    uf = UnionFind()
    buckets = bucket_segments(segments, cell)

    for (layer, gx, gy), items in buckets.items():
        near = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                near.extend(buckets.get((layer, gx + dx, gy + dy), ()))
        for i in items:
            si = segments[i]
            uf.find(("S", i))
            for j in near:
                if j <= i:
                    continue
                sj = segments[j]
                if segment_distance(si["start"], si["end"], sj["start"], sj["end"]) \
                        <= (si["width"] + sj["width"]) / 2:
                    uf.union(("S", i), ("S", j))

    def nearby(layer, x, y, reach):
        span = int(reach // cell) + 1
        gx, gy = int(x // cell), int(y // cell)
        out = []
        for dx in range(-span, span + 1):
            for dy in range(-span, span + 1):
                out.extend(buckets.get((layer, gx + dx, gy + dy), ()))
        return out

    for k, v in enumerate(vias):
        uf.find(("V", k))
        for layer in ("F.Cu", "B.Cu"):
            for i in nearby(layer, v["at"][0], v["at"][1], v["size"]):
                s = segments[i]
                if segment_distance(v["at"], v["at"], s["start"], s["end"]) <= v["size"] / 2 + s["width"] / 2:
                    uf.union(("V", k), ("S", i))

    for fi, f in enumerate(footprints):
        for pi, pad in enumerate(f["pads"]):
            if pad["type"] != "smd":
                continue
            key = ("P", fi, pi)
            uf.find(key)
            reach = math.hypot(*pad["size"])
            for i in nearby("F.Cu", pad["at"][0], pad["at"][1], reach):
                s = segments[i]
                steps = max(4, int(math.dist(s["start"], s["end"]) / 0.2) + 1)
                for t in range(steps + 1):
                    q = (s["start"][0] + (s["end"][0] - s["start"][0]) * t / steps,
                         s["start"][1] + (s["end"][1] - s["start"][1]) * t / steps)
                    if point_in_pad(q, pad, s["width"] / 2):
                        uf.union(key, ("S", i))
                        break

    groups: dict[object, set[int]] = defaultdict(set)
    for i, s in enumerate(segments):
        groups[uf.find(("S", i))].add(s["net"])
    for k, v in enumerate(vias):
        groups[uf.find(("V", k))].add(v["net"])
    for fi, f in enumerate(footprints):
        for pi, pad in enumerate(f["pads"]):
            if pad["type"] == "smd":
                groups[uf.find(("P", fi, pi))].add(pad["net"])
    return groups


# --------------------------------------------------------------------------
def draw_rotated_text(img, text: str, centre, angle_deg: float, size_px: float, colour):
    """Blend a rotated text label onto the preview (approximates KiCad's font)."""
    import cv2
    scale = size_px / 22.0
    thickness = max(1, int(round(size_px / 7)))
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, scale, thickness)
    pad = 4
    tile = np.zeros((th + 2 * pad, tw + 2 * pad, 3), np.uint8)
    cv2.putText(tile, text, (pad, th + pad - 1), cv2.FONT_HERSHEY_DUPLEX, scale, colour,
                thickness, cv2.LINE_AA)
    m = cv2.getRotationMatrix2D((tile.shape[1] / 2, tile.shape[0] / 2), angle_deg, 1.0)
    diag = int(math.hypot(*tile.shape[:2])) + 2
    m[0, 2] += diag / 2 - tile.shape[1] / 2
    m[1, 2] += diag / 2 - tile.shape[0] / 2
    tile = cv2.warpAffine(tile, m, (diag, diag))
    x0, y0 = int(centre[0] - diag / 2), int(centre[1] - diag / 2)
    x1, y1 = x0 + diag, y0 + diag
    if x0 < 0 or y0 < 0 or x1 > img.shape[1] or y1 > img.shape[0]:
        return
    region = img[y0:y1, x0:x1]
    np.copyto(region, np.maximum(region, tile))


def outline_polygon(edges, steps: int = 24):
    """Flatten the Edge.Cuts path (emitted in order) into a closed polygon."""
    points = []
    for e in edges:
        if e["kind"] == "gr_line":
            points.append(e["start"])
        else:
            a, b, c = e["start"], e["mid"], e["end"]
            for k in range(steps):
                t = k / steps
                points.append(((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * b[0] + t ** 2 * c[0],
                               (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * b[1] + t ** 2 * c[1]))
        points.append(e["end"])
    return points


def artwork_size(root: Path) -> tuple[int, int]:
    """Pixel size of the source renderings, so the preview can overlay them."""
    try:
        from PIL import Image
        with Image.open(root / "docs" / "a500-keyboard-membrane"
                        / "a500-keyboard-membrane-front.png") as im:
            return im.size
    except Exception:
        return ARTWORK_PX


def render_preview(pcb_path: Path, segments, vias, footprints, edges,
                   size_px: tuple[int, int] = ARTWORK_PX, supersample: int = 3):
    """Draw the board at exactly the size and scale of the source artwork.

    Both images then cover 441.0 x 134.9 mm over the same pixel grid, so they
    can be flicked between, subtracted, or printed on top of each other.  The
    file is tagged 180 dpi, which is the artwork's true scale, so printing at
    100 % gives a 1:1 check against a real membrane.
    """
    try:
        import cv2
    except ImportError:
        print("  (opencv not available, skipping preview render)")
        return

    width, height = size_px
    sx = width / BOARD_W_MM
    sy = height / BOARD_H_MM
    s = supersample
    bias = (s - 1) / 2.0
    img = np.zeros((height * s, width * s, 3), np.uint8)

    def pt(p):
        return int(round(p[0] * sx * s + bias)), int(round(p[1] * sy * s + bias))

    def px(mm):
        return max(1, int(round(mm * sx * s)))

    board = np.array([pt(p) for p in outline_polygon(edges)], np.int32)
    cv2.fillPoly(img, [board], BOARD_RGB[::-1], cv2.LINE_AA)

    # Bottom copper first, so a top layer track that crosses it hides it, the
    # same way it does on the real board and in the front artwork.
    colours = {"F.Cu": (70, 70, 225), "B.Cu": (90, 210, 90)}
    for layer in ("B.Cu", "F.Cu"):
        for seg in segments:
            if seg["layer"] == layer:
                cv2.line(img, pt(seg["start"]), pt(seg["end"]), colours[layer],
                         px(seg["width"]), cv2.LINE_AA)
    for f in footprints:
        for p in f["pads"]:
            if p["type"] == "np_thru_hole":
                cv2.ellipse(img, pt(p["at"]), (px(p["size"][0]) // 2, px(p["size"][1]) // 2),
                            0, 0, 360, (255, 255, 255), -1, cv2.LINE_AA)
                cv2.ellipse(img, pt(p["at"]), (px(p["size"][0]) // 2, px(p["size"][1]) // 2),
                            0, 0, 360, (90, 90, 90), max(1, s), cv2.LINE_AA)
            else:
                corners = np.array([pt(c) for c in
                                    rect_corners(p["at"], p["size"], p["angle"])], np.int32)
                cv2.fillPoly(img, [corners], (60, 165, 215), cv2.LINE_AA)
    for v in vias:
        cv2.circle(img, pt(v["at"]), px(v["size"]) // 2, (185, 185, 200), -1, cv2.LINE_AA)
        cv2.circle(img, pt(v["at"]), max(1, px(v["drill"]) // 2), (255, 255, 255), -1, cv2.LINE_AA)
    for f in footprints:
        for t in f["texts"]:
            if t["layer"] == "F.SilkS":
                draw_rotated_text(img, t["text"], pt(t["at"]), t["angle"],
                                  t["size"] * sx * s, (250, 250, 250))
    cv2.polylines(img, [board], True, (255, 255, 255), max(1, px(0.25)), cv2.LINE_AA)

    img = cv2.resize(img, (width, height), interpolation=cv2.INTER_AREA)
    out = pcb_path.with_name("open-mitsumi-preview.png")
    try:
        from PIL import Image
        Image.fromarray(img[:, :, ::-1]).save(out, dpi=(PREVIEW_DPI, PREVIEW_DPI))
    except ImportError:
        cv2.imwrite(str(out), img)
    print(f"  preview written to {out}  ({width} x {height} px, {PREVIEW_DPI} dpi, 1:1 at 100 %)")


# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# 1:1 PDF preview
# --------------------------------------------------------------------------
PDF_MARGIN = 10.0                # mm around the board on the overview page
PDF_HEADER = 22.0                # mm reserved above the board on the overview page
PDF_TILE = (297.0, 210.0)        # A4 landscape
PDF_TILE_VIEW = 240.0            # mm of board shown per tile
PDF_TILE_OVERLAP = 39.0          # mm the tiles share, matching the mechanical master
PDF_COLOURS = {
    "grid": "#D8DCE0",
    "outline": "#111111",
    "F.Cu": "#C0392B",
    "B.Cu": "#1E8449",
    "pad": "#C8961E",
    "pad_edge": "#7A5C10",
    "via": "#4A4A4A",
    "hole": "#111111",
    "silk": "#4A4A4A",
}


def flatten_outline(edges, steps: int = 16):
    """Edge.Cuts path as a list of mm points, arcs flattened."""
    return outline_polygon(edges, steps)


def render_pdf(pdf_path: Path, segments, vias, footprints, edges, source: str) -> int:
    """Write a vector, true 1:1 PDF: one overview page plus A4 tiles.

    Vector rather than an embedded bitmap, so it stays crisp at any zoom and
    the printed geometry is the board geometry rather than a resampled image.
    """
    from reportlab.lib import colors
    from reportlab.lib.colors import HexColor
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    outline = flatten_outline(edges)
    silk = [(f, t) for f in footprints for t in f["texts"] if t["layer"] == "F.SilkS"]

    def to_page(p, ox, oy, x0):
        """Board mm (Y down) -> page mm (Y up)."""
        return ox + p[0] - x0, oy + (BOARD_H_MM - p[1])

    def draw_board(pdf, ox, oy, x0, view_w):
        # Everything is clipped to the view, but culling first keeps each tile
        # page carrying only the geometry it actually shows.
        lo, hi = x0 - 2.0, x0 + view_w + 2.0

        def visible(x, slack=0.0):
            return lo - slack <= x <= hi + slack

        pdf.saveState()
        clip = pdf.beginPath()
        clip.rect(ox * mm, oy * mm, view_w * mm, BOARD_H_MM * mm)
        pdf.clipPath(clip, stroke=0)

        # 10 mm grid, aligned to the board origin
        pdf.setStrokeColor(HexColor(PDF_COLOURS["grid"]))
        pdf.setLineWidth(0.08 * mm)
        gx = math.ceil(x0 / 10.0) * 10.0
        while gx <= x0 + view_w + 1e-6:
            pdf.line((ox + gx - x0) * mm, oy * mm, (ox + gx - x0) * mm, (oy + BOARD_H_MM) * mm)
            gx += 10.0
        gy = 0.0
        while gy <= BOARD_H_MM + 1e-6:
            pdf.line(ox * mm, (oy + gy) * mm, (ox + view_w) * mm, (oy + gy) * mm)
            gy += 10.0

        # Copper: bottom layer first, top layer over it.
        pdf.setLineCap(1)
        pdf.setLineJoin(1)
        for layer in ("B.Cu", "F.Cu"):
            pdf.setStrokeColor(HexColor(PDF_COLOURS[layer]))
            last_width = None
            for seg in segments:
                if seg["layer"] != layer:
                    continue
                if max(seg["start"][0], seg["end"][0]) < lo or min(seg["start"][0], seg["end"][0]) > hi:
                    continue
                if seg["width"] != last_width:
                    pdf.setLineWidth(seg["width"] * mm)
                    last_width = seg["width"]
                a = to_page(seg["start"], ox, oy, x0)
                b = to_page(seg["end"], ox, oy, x0)
                pdf.line(a[0] * mm, a[1] * mm, b[0] * mm, b[1] * mm)
        pdf.setLineCap(0)
        pdf.setLineJoin(0)

        # Contacts and connector fingers.
        pdf.setFillColor(HexColor(PDF_COLOURS["pad"]))
        pdf.setStrokeColor(HexColor(PDF_COLOURS["pad_edge"]))
        pdf.setLineWidth(0.06 * mm)
        for f in footprints:
            for p in f["pads"]:
                if p["type"] != "smd" or not visible(p["at"][0], 5.0):
                    continue
                path = pdf.beginPath()
                for i, c in enumerate(rect_corners(p["at"], p["size"], p["angle"])):
                    x, y = to_page(c, ox, oy, x0)
                    (path.moveTo if i == 0 else path.lineTo)(x * mm, y * mm)
                path.close()
                pdf.drawPath(path, stroke=1, fill=1)

        # Vias.
        pdf.setFillColor(HexColor(PDF_COLOURS["via"]))
        pdf.setStrokeColor(HexColor(PDF_COLOURS["via"]))
        shown = [v for v in vias if visible(v["at"][0], 2.0)]
        for v in shown:
            x, y = to_page(v["at"], ox, oy, x0)
            pdf.circle(x * mm, y * mm, v["size"] / 2 * mm, stroke=0, fill=1)
        pdf.setFillColor(colors.white)
        for v in shown:
            x, y = to_page(v["at"], ox, oy, x0)
            pdf.circle(x * mm, y * mm, v["drill"] / 2 * mm, stroke=0, fill=1)

        # Non plated holes, drawn last so they read as holes.
        pdf.setFillColor(colors.white)
        pdf.setStrokeColor(HexColor(PDF_COLOURS["hole"]))
        pdf.setLineWidth(0.2 * mm)
        for f in footprints:
            for p in f["pads"]:
                if p["type"] != "np_thru_hole" or not visible(p["at"][0], 10.0):
                    continue
                x, y = to_page(p["at"], ox, oy, x0)
                w, h = p["size"]
                if abs(w - h) < 1e-9:
                    pdf.circle(x * mm, y * mm, w / 2 * mm, stroke=1, fill=1)
                else:
                    pdf.roundRect((x - w / 2) * mm, (y - h / 2) * mm,
                                  w * mm, h * mm, min(w, h) / 2 * mm, stroke=1, fill=1)

        # Key legends, at their true size and rotation.
        pdf.setFillColor(HexColor(PDF_COLOURS["silk"]))
        for f, t in silk:
            if not visible(t["at"][0], 12.0):
                continue
            x, y = to_page(t["at"], ox, oy, x0)
            pdf.saveState()
            pdf.translate(x * mm, y * mm)
            pdf.rotate(t["angle"])
            # KiCad sizes text by glyph height; Helvetica's cap height is 0.717 em.
            pdf.setFont("Helvetica", t["size"] / 0.717 * mm)
            pdf.drawCentredString(0, -t["size"] / 2 * mm, t["text"])
            pdf.restoreState()

        # Board outline on top of everything.
        pdf.setStrokeColor(HexColor(PDF_COLOURS["outline"]))
        pdf.setLineWidth(0.25 * mm)
        path = pdf.beginPath()
        for i, p in enumerate(outline):
            x, y = to_page(p, ox, oy, x0)
            (path.moveTo if i == 0 else path.lineTo)(x * mm, y * mm)
        path.close()
        pdf.drawPath(path, stroke=1, fill=0)
        pdf.restoreState()

    def header(pdf, title, page_w, page_h):
        pdf.setFillColor(colors.black)
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(10 * mm, (page_h - 7) * mm, title)
        pdf.setFont("Helvetica", 6.5)
        pdf.drawRightString((page_w - 10) * mm, (page_h - 7) * mm, "Print 100% / actual size")

    overview_w = BOARD_W_MM + 2 * PDF_MARGIN
    overview_h = BOARD_H_MM + PDF_MARGIN + PDF_HEADER
    pdf = canvas.Canvas(str(pdf_path), pagesize=(overview_w * mm, overview_h * mm), invariant=1)
    pdf.setTitle("OpenMitsumi keyboard membrane - 1:1 control print")
    pdf.setAuthor("scripts/verify_open_mitsumi_pcb.py")
    pdf.setSubject(f"Generated from {source}")

    header(pdf, "OpenMitsumi keyboard membrane - 1:1 overview", overview_w, overview_h)
    draw_board(pdf, PDF_MARGIN, PDF_MARGIN, 0.0, BOARD_W_MM)
    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica", 6.5)
    counts = Counter(s["layer"] for s in segments)
    smd = sum(1 for f in footprints for p in f["pads"] if p["type"] == "smd")
    npth = sum(1 for f in footprints for p in f["pads"] if p["type"] == "np_thru_hole")
    pdf.drawString(PDF_MARGIN * mm, (overview_h - 13) * mm,
                   f"{BOARD_W_MM:.1f} x {BOARD_H_MM:.1f} mm  |  2 layer FR-4 0.6 mm  |  "
                   f"F.Cu {counts.get('F.Cu', 0)} / B.Cu {counts.get('B.Cu', 0)} segments  |  "
                   f"{len(vias)} vias  |  {smd} pads  |  {npth} NPTH holes  |  grid 10 mm")
    pdf.drawString(PDF_MARGIN * mm, 4.2 * mm,
                   "Red = F.Cu, green = B.Cu, gold = exposed contact, grey = via, "
                   "white = non plated hole, grey text = F.Silkscreen")
    pdf.showPage()

    view = min(PDF_TILE_VIEW, BOARD_W_MM)
    step = max(view - PDF_TILE_OVERLAP, 1.0)
    starts = [0.0]
    while starts[-1] + view < BOARD_W_MM - 1e-6:
        starts.append(min(starts[-1] + step, BOARD_W_MM - view))
    page_w, page_h = PDF_TILE
    for index, x0 in enumerate(starts, 1):
        pdf.setPageSize((page_w * mm, page_h * mm))
        header(pdf, f"OpenMitsumi keyboard membrane - A4 tile {index}/{len(starts)}",
               page_w, page_h)
        draw_board(pdf, 10.0, 32.0, x0, view)
        pdf.setStrokeColor(colors.red)
        pdf.setFillColor(colors.red)
        pdf.setLineWidth(0.3 * mm)
        pdf.rect(10 * mm, 5 * mm, 100 * mm, 20 * mm)
        pdf.setFont("Helvetica-Bold", 7)
        pdf.drawCentredString(60 * mm, 13 * mm, "CALIBRATION 100.0 x 20.0 mm")
        pdf.setFillColor(colors.black)
        pdf.setFont("Helvetica", 6.5)
        pdf.drawString(118 * mm, 15 * mm, f"Global X: {x0:.1f} to {x0 + view:.1f} mm")
        pdf.drawString(118 * mm, 10 * mm, f"Tile overlap: {PDF_TILE_OVERLAP:.1f} mm")
        pdf.showPage()

    pdf.save()
    return 1 + len(starts)


def check_preview(pcb_path: Path, root: Path, expected: tuple[int, int]) -> None:
    """The preview only helps if it prints at the same scale as the artwork."""
    try:
        from PIL import Image
    except ImportError:
        return
    out = pcb_path.with_name("open-mitsumi-preview.png")
    with Image.open(out) as im:
        size = im.size
        dpi = im.info.get("dpi", (0, 0))
        preview = np.array(im.convert("RGB"))
    check(size == expected, f"preview is {size[0]} x {size[1]} px, same as the artwork")
    check(abs(dpi[0] - PREVIEW_DPI) < 0.5 and abs(dpi[1] - PREVIEW_DPI) < 0.5,
          f"preview is tagged {dpi[0]:.0f} dpi, so 100 % print is 1:1")
    implied = (expected[0] / BOARD_W_MM * 25.4, expected[1] / BOARD_H_MM * 25.4)
    check(abs(implied[0] - PREVIEW_DPI) < 0.5 and abs(implied[1] - PREVIEW_DPI) < 0.5,
          f"artwork grid really is {implied[0]:.2f} x {implied[1]:.2f} dpi")

    art = root / "docs" / "a500-keyboard-membrane" / "a500-keyboard-membrane-front.png"
    if not art.exists():
        return
    try:
        import cv2
    except ImportError:
        return

    def silhouette(mask):
        contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        filled = np.zeros(mask.shape, np.uint8)
        cv2.drawContours(filled, [max(contours, key=cv2.contourArea)], -1, 1, -1)
        return filled.astype(bool)

    with Image.open(art) as im:
        source = np.array(im.convert("RGBA"))
    a = silhouette(source[..., 3] >= 128)
    b = silhouette(preview.sum(axis=2) > 20)
    iou = float((a & b).sum()) / float((a | b).sum())
    check(iou > 0.99, f"preview outline overlays the artwork outline (IoU {iou:.4f})")


def check_pdf(pdf_path: Path, pages: int) -> None:
    """A control print is only worth anything if it is genuinely 1:1."""
    data = pdf_path.read_bytes()
    boxes = [tuple(float(v) for v in m) for m in
             re.findall(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", data)]
    check(bool(boxes), f"pdf declares page sizes ({len(boxes)} found)")
    if not boxes:
        return
    pt = 72.0 / 25.4
    first = boxes[0]
    want = ((BOARD_W_MM + 2 * PDF_MARGIN) * pt, (BOARD_H_MM + PDF_MARGIN + PDF_HEADER) * pt)
    check(abs(first[2] - want[0]) < 1.0 and abs(first[3] - want[1]) < 1.0,
          f"overview page is {first[2] / pt:.1f} x {first[3] / pt:.1f} mm "
          f"({BOARD_W_MM} x {BOARD_H_MM} mm board plus margins)")
    tiles = boxes[1:]
    check(bool(tiles) and all(abs(b[2] / pt - PDF_TILE[0]) < 1.0 and abs(b[3] / pt - PDF_TILE[1]) < 1.0
                              for b in tiles),
          f"{len(tiles)} A4 landscape tile page(s), 297 x 210 mm")
    check(len(boxes) == pages, f"pdf has {len(boxes)} pages")
    covered = PDF_TILE_VIEW + (len(tiles) - 1) * (PDF_TILE_VIEW - PDF_TILE_OVERLAP)
    check(covered >= BOARD_W_MM,
          f"tiles cover {covered:.1f} mm of the {BOARD_W_MM:.1f} mm width")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()

    pcb_path = args.root / "hardware" / "kicad" / "open-mitsumi" / "open-mitsumi.kicad_pcb"
    text = pcb_path.read_text(encoding="utf-8")
    pcb = parse_sexpr(text)
    check(pcb[0] == "kicad_pcb", "file parses as a kicad_pcb S-expression")

    nets, segments, vias, footprints, edges = collect(pcb)
    print(f"\nnets {len(nets)} | segments {len(segments)} | vias {len(vias)} | "
          f"footprints {len(footprints)} | edge items {len(edges)}")

    print("\nstack-up")
    thickness = float(numbers(child(child(pcb, "general"), "thickness"))[0])
    check(abs(thickness - 0.6) < 1e-9, f"board thickness is {thickness} mm")
    stack = child(child(pcb, "setup"), "stackup")
    total = sum(numbers(child(l, "thickness"))[0] for l in children(stack, "layer") if child(l, "thickness"))
    check(abs(total - 0.6) < 1e-6, f"stack-up layers add up to {total:.3f} mm")
    core = [l for l in children(stack, "layer") if child(l, "material")]
    check(bool(core) and core[0][child(core[0], "material") and 0] is not None
          and child(core[0], "material")[1] == "FR4", "dielectric material is FR-4")
    copper = [l[1] for l in children(child(pcb, "layers"), None)] if False else None
    layer_names = {row[2] for row in child(pcb, "layers")[1:]} if False else set()
    signal = [row for row in child(pcb, "layers")[1:] if isinstance(row, list) and row[-1] == "signal"]
    check(len(signal) == 2, f"exactly two copper layers ({[r[1] for r in signal]})")

    print("\ngeometry")
    xs, ys = [], []
    for e in edges:
        for k in ("start", "mid", "end"):
            if k in e:
                xs.append(e[k][0]); ys.append(e[k][1])
    check(abs(min(xs)) < 1e-6 and abs(max(xs) - 441.0) < 1e-6,
          f"outline spans X {min(xs):.3f} .. {max(xs):.3f} mm")
    check(abs(min(ys)) < 1e-6 and abs(max(ys) - 134.9) < 1e-6,
          f"outline spans Y {min(ys):.3f} .. {max(ys):.3f} mm")
    inside = all(-0.01 <= p[0] <= 441.01 and -0.01 <= p[1] <= 134.91
                 for s in segments for p in (s["start"], s["end"]))
    check(inside, "every track end point is inside the board envelope")
    check(all(-0.01 <= v["at"][0] <= 441.01 and -0.01 <= v["at"][1] <= 134.91 for v in vias),
          "every via is inside the board envelope")

    print("\nuniformity")
    widths = Counter(s["width"] for s in segments)
    check(len(widths) == 1, f"single track width {sorted(widths)} mm")
    via_sizes = Counter((v["size"], v["drill"]) for v in vias)
    check(len(via_sizes) == 1, f"single via size/drill {sorted(via_sizes)} mm")
    contact_pads = [p for f in footprints if f["ref"].startswith(("SW", "D")) for p in f["pads"]]
    sizes = Counter(p["size"] for p in contact_pads)
    check(len(sizes) == 1, f"single contact pad size {sorted(sizes)} mm")
    angles = Counter(round(p["angle"]) for p in contact_pads)
    check(all(a % 45 == 0 for a in angles), f"contact pad rotations {sorted(angles)} deg")
    finger_pads = [p for f in footprints if f["ref"] == "J1" for p in f["pads"]]
    fsizes = Counter(p["size"] for p in finger_pads)
    check(len(fsizes) == 1, f"single connector finger size {sorted(fsizes)} mm")
    pitch = sorted(p["at"][0] for p in finger_pads)
    deltas = Counter(round(pitch[i + 1] - pitch[i], 6) for i in range(len(pitch) - 1))
    check(len(deltas) == 1 and list(deltas)[0] == 1.25, f"connector pitch {sorted(deltas)} mm")

    tab = [e for e in edges
           if e["kind"] == "gr_line" and abs(e["start"][0] - e["end"][0]) < 1e-6
           and min(e["start"][1], e["end"][1]) >= 24.0
           and max(e["start"][1], e["end"][1]) <= 34.5]
    check(len(tab) == 2, f"found the two tail side edges ({len(tab)})")
    if len(tab) == 2:
        half = finger_pads[0]["size"][0] / 2
        left, right = sorted(e["start"][0] for e in tab)
        gaps = ((pitch[0] - half) - left, right - (pitch[-1] + half))
        check(abs(gaps[0] - gaps[1]) < 0.005,
              f"tail edge to first/last finger: {gaps[0]:.3f} / {gaps[1]:.3f} mm")

    print("\ndirections")
    octi = 0
    for s in segments:
        dx = s["end"][0] - s["start"][0]
        dy = s["end"][1] - s["start"][1]
        if math.hypot(dx, dy) < 1e-9:
            continue
        angle = math.degrees(math.atan2(dy, dx)) % 45.0
        if min(angle, 45.0 - angle) < 0.5:
            octi += 1
    check(octi / len(segments) > 0.9,
          f"{100 * octi / len(segments):.1f}% of segments are horizontal / vertical / 45 deg")

    print("\nconnectivity")
    declared = set(nets)
    used = {s["net"] for s in segments} | {v["net"] for v in vias} | \
           {p["net"] for f in footprints for p in f["pads"]}
    check(used <= declared, f"all referenced nets are declared (undeclared: {sorted(used - declared)})")
    check(0 not in {s["net"] for s in segments}, "no track is left on the unconnected net")
    check(0 not in {v["net"] for v in vias}, "no via is left on the unconnected net")
    check(0 not in {p["net"] for p in contact_pads}, "every contact pad has a net")
    check(0 not in {p["net"] for p in finger_pads}, "every connector finger has a net")
    check(len({p["net"] for p in finger_pads}) == len(finger_pads),
          "all 31 connector fingers are on separate nets")
    shorted = [f["ref"] for f in footprints
               if f["ref"].startswith("SW") and len({p["net"] for p in f["pads"]}) == 1]
    check(not shorted, f"no key has both contacts on one net (bad: {shorted})")

    switches = [f for f in footprints if f["ref"].startswith("SW")]
    holes = [f for f in footprints if f["ref"].startswith("H")]
    check(len(switches) == 98, f"{len(switches)} key footprints")
    check(len(holes) == 31, f"{len(holes)} mounting holes")
    check(all(p["type"] == "np_thru_hole" for f in holes for p in f["pads"]),
          "mounting holes are non plated")
    reachable = {p["net"] for p in finger_pads}
    orphan = sorted({p["net"] for p in contact_pads} - reachable)
    print(f"  note: {len(orphan)} contact net(s) do not reach the connector: {orphan}")

    print("\nschematic matrix")
    generated = {}
    for f in footprints:
        if not (f["ref"].startswith("SW") or f["ref"] == "D1"):
            continue
        generated[f["value"]] = {CONNECTOR_SIGNALS.get(nets[p["net"]], nets[p["net"]])
                                  for p in f["pads"]}
    missing = sorted(set(SCHEMATIC_KEY_NETS) - set(generated))
    extra = sorted(set(generated) - set(SCHEMATIC_KEY_NETS))
    mismatched = sorted(
        (name, generated[name], SCHEMATIC_KEY_NETS[name])
        for name in set(generated) & set(SCHEMATIC_KEY_NETS)
        if generated[name] != SCHEMATIC_KEY_NETS[name]
    )
    check(not missing, f"every schematic key exists on the board (missing: {missing})")
    check(not extra, f"every board key is in the schematic expectation (extra: {extra})")
    check(not mismatched, f"all key nets match nocash schematic ({len(mismatched)} mismatch(es))")
    for name, actual, expected in mismatched[:10]:
        print(f"    {name}: got {sorted(actual)}, expected {sorted(expected)}")

    print("\nclearance")
    gap, pair = clearance_check(segments, 0.2)
    check(gap > 0.05, f"minimum copper gap between different nets is {gap:.3f} mm")
    if pair and gap <= 0.05:
        print(f"        worst pair: {pair[0]['layer']} net {pair[0]['net']} {pair[0]['start']}->{pair[0]['end']}"
              f" vs net {pair[1]['net']} {pair[1]['start']}->{pair[1]['end']}")

    print("\nsilkscreen key legends")
    labelled = [f for f in footprints if f["ref"].startswith(("SW", "D"))]
    legends = {f["ref"]: [t for t in f["texts"] if t["layer"] == "F.SilkS"] for f in labelled}
    check(all(len(v) == 1 for v in legends.values()),
          f"every key/LED carries exactly one F.SilkS legend ({len(labelled)} footprints)")
    all_legends = [(f, f["texts"][0]) for f in labelled if f["texts"]]
    check(all(t["text"] == f["value"] for f, t in all_legends),
          "each legend shows the key name")
    angles = Counter(round(t["angle"]) for _, t in all_legends)
    check(set(angles) <= {45, 315}, f"legend rotations are 45 deg left or right {dict(angles)}")
    check(all(math.dist(t["at"], f["at"]) < 1e-9 for f, t in all_legends),
          "each legend sits at the centre of its key")
    sizes = Counter(round(t["size"], 2) for _, t in all_legends)
    print(f"  sizes: {', '.join(f'{n}x {s} mm' for s, n in sorted(sizes.items(), reverse=True))}")

    boxes = []
    for f, t in all_legends:
        width = len(t["text"]) * t["size"] + 2 * 0.2
        boxes.append((f["ref"], rect_corners(t["at"], (width, t["size"] + 2 * 0.2), t["angle"])))
    exposed = [rect_corners(p["at"], p["size"], p["angle"])
               for f in footprints for p in f["pads"] if p["type"] == "smd"]
    hits = [ref for ref, box in boxes if any(rects_overlap(box, e) for e in exposed)]
    check(not hits, f"no legend overlaps exposed contact copper (bad: {hits[:8]})")
    clash = []
    for i, (ref_a, box_a) in enumerate(boxes):
        for ref_b, box_b in boxes[i + 1:]:
            if abs(box_a[0][0] - box_b[0][0]) < 40 and rects_overlap(box_a, box_b):
                clash.append(f"{ref_a}/{ref_b}")
    check(not clash, f"no two legends overlap (bad: {clash[:8]})")

    print("\nvias")
    buried = [s for s in segments
              if any(math.dist(s["start"], v["at"]) <= v["size"] / 2
                     and math.dist(s["end"], v["at"]) <= v["size"] / 2 for v in vias)]
    check(not buried, f"no track fragment is buried inside a via land ({len(buried)} found)")
    per_layer = Counter(s["layer"] for s in segments)
    shortest = min(math.dist(s["start"], s["end"]) for s in segments)
    check(shortest > 0.05, f"shortest track segment is {shortest:.3f} mm")
    print(f"  segments per layer: {dict(per_layer)}")

    print("\nredundant copper")
    polys, loops, duplicates = redundant_tracks(segments, vias, footprints)
    print(f"  {len(polys)} tracks chained from {len(segments)} segments")
    check(not loops,
          f"no track starts and ends on the same pad or via ({len(loops)} found)")
    for p in loops[:5]:
        print(f"        loop: {p['layer']} net {nets[p['net']]} {p['length']:.3f} mm at "
              f"{tuple(round(v, 2) for v in segments[p['segs'][0]]['start'])}")
    check(not duplicates,
          f"no two tracks connect the same pair of terminals ({len(duplicates)} found)")
    for group in duplicates[:5]:
        print(f"        duplicate: {group[0]['layer']} net {nets[group[0]['net']]} x{len(group)} "
              f"at {tuple(round(v, 2) for v in segments[group[0]['segs'][0]]['start'])}")

    print("\ngeometric netlist (what the copper actually implements)")
    groups = geometric_nets(segments, vias, footprints)
    shorts = {frozenset(n) for n in groups.values() if len(n) > 1}
    check(not shorts, f"no copper island bridges two declared nets ({len(shorts)} found)")
    for s in sorted(shorts, key=len, reverse=True)[:6]:
        print(f"        bridged: {sorted(nets[n] for n in s)}")
    islands = Counter()
    for members in groups.values():
        for net in members:
            islands[net] += 1
    broken = {nets[n]: c for n, c in islands.items() if c > 1}
    check(not broken, f"every declared net is one connected copper island ({len(broken)} split)")
    for name, count in sorted(broken.items(), key=lambda kv: -kv[1])[:10]:
        print(f"        split: {name} -> {count} islands")

    if args.preview:
        print("\npreview")
        size = artwork_size(args.root)
        if size != ARTWORK_PX:
            print(f"  note: source artwork is {size[0]} x {size[1]} px, matching it")
        render_preview(pcb_path, segments, vias, footprints, edges, size_px=size)
        check_preview(pcb_path, args.root, size)
        pdf_path = pcb_path.with_name("open-mitsumi-preview.pdf")
        try:
            pages = render_pdf(pdf_path, segments, vias, footprints, edges, pcb_path.name)
        except ImportError:
            print("  (reportlab not available, skipping pdf; pip install reportlab)")
        except PermissionError:
            check(False, f"could not write {pdf_path.name} - close it in your pdf viewer")
        else:
            print(f"  pdf written to {pdf_path}  ({pages} pages, vector, 1:1 at 100 %)")
            check_pdf(pdf_path, pages)

    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) FAILED")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
