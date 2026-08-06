#!/usr/bin/env python3
"""Vectorise the cleaned A500 keyboard membrane PNGs into PCB primitives.

The two PNGs in ``docs/a500-keyboard-membrane`` are a cleaned, colour coded
rendering of the original Amiga 500 keyboard membrane:

    dark green      bare board
    light green     copper trace
    yellow          exposed solder / contact pad
    transparent     board outline cut-out, mounting hole or via hole

This module turns those rasters into crisp geometry:

    * board outline (rectilinear, filleted corners)
    * NPTH mounting holes
    * vias
    * contact pads
    * octilinear trace centre lines of one uniform width

``generate_open_mitsumi_pcb.py`` consumes the result and writes the KiCad
project.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

# --------------------------------------------------------------------------
# Geometry of the physical board.  The PNGs are 3125 x 956 px and cover the
# complete 441.0 x 134.9 mm outline, which gives an isotropic 0.1411 mm/px.
# --------------------------------------------------------------------------
IMG_W, IMG_H = 3125, 956
BOARD_W_MM = 441.0
BOARD_H_MM = 134.9
SX = BOARD_W_MM / IMG_W          # 0.141120 mm/px
SY = BOARD_H_MM / IMG_H          # 0.141109 mm/px


def px_to_mm(x: float, y: float) -> tuple[float, float]:
    """Image pixel -> KiCad board millimetres (origin top-left, Y down)."""
    return x * SX, y * SY


# --------------------------------------------------------------------------
# Raster loading / colour classification
# --------------------------------------------------------------------------
@dataclass
class Layer:
    """Classified raster of one side of the membrane."""

    name: str
    opaque: np.ndarray      # bool, board material present
    pad: np.ndarray         # bool, yellow contact metal
    trace: np.ndarray       # bool, light green copper
    silhouette: np.ndarray  # uint8, board outline with all holes filled


# Exact colours used by the cleaned renderings.
BOARD_RGB = {"front": (29.0, 78.0, 29.0), "back": (25.0, 74.0, 25.0)}
COPPER_RGB = {"front": (51.0, 98.0, 50.0), "back": (51.0, 100.0, 51.0)}
COPPER_RESIDUAL = 6.0   # max distance from the board->copper colour axis


def load_layer(path: Path, name: str, side: str, mirror: bool) -> Layer:
    """Load one membrane PNG and split it into material classes.

    ``a500-keyboard-membrane-back.png`` is drawn as seen *from the back*, so it
    has to be mirrored horizontally to end up in board (top view) coordinates.

    Copper is identified by projecting every pixel onto the bare-board ->
    copper colour axis.  Requiring a small perpendicular residual rejects the
    1 px wide colour fringes that the renderer left along the connector
    fingers and the board outline; a plain brightness threshold would turn
    those fringes into a bus bar shorting all 31 connector pins together.
    """
    rgba = np.array(Image.open(path).convert("RGBA"))
    if rgba.shape[:2] != (IMG_H, IMG_W):
        raise ValueError(f"{path.name}: expected {IMG_W}x{IMG_H}, got {rgba.shape[1]}x{rgba.shape[0]}")
    if mirror:
        rgba = rgba[:, ::-1, :].copy()

    rgb = rgba[..., :3].astype(np.float64)
    opaque = rgba[..., 3] >= 128

    # Yellow contact metal is the only class where red dominates green.
    pad = opaque & (rgb[..., 0] > rgb[..., 1])

    board = np.array(BOARD_RGB[side])
    axis = np.array(COPPER_RGB[side]) - board
    delta = rgb - board
    t = (delta @ axis) / (axis @ axis)
    residual = np.linalg.norm(delta - t[..., None] * axis, axis=-1)
    trace = opaque & ~pad & (t >= 0.5) & (residual <= COPPER_RESIDUAL)

    contours, _ = cv2.findContours(opaque.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    outer = max(contours, key=cv2.contourArea)
    silhouette = np.zeros(opaque.shape, np.uint8)
    cv2.drawContours(silhouette, [outer], -1, 1, -1)

    return Layer(name=name, opaque=opaque, pad=pad, trace=trace, silhouette=silhouette)


# --------------------------------------------------------------------------
# Holes (vias, mounting holes)
# --------------------------------------------------------------------------
@dataclass
class Hole:
    cx: float               # px
    cy: float               # px
    width: float            # mm, horizontal extent
    height: float           # mm, vertical extent
    diameter: float         # mm, area equivalent diameter
    area_px: float

    @property
    def is_round(self) -> bool:
        return abs(self.width - self.height) < 0.35


def find_holes(layer: Layer) -> tuple[list[Hole], list[Hole]]:
    """Split the transparent islands inside the board into vias and holes."""
    alpha_hole = (~layer.opaque) & (layer.silhouette > 0)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(alpha_hole.astype(np.uint8), 8)

    vias: list[Hole] = []
    holes: list[Hole] = []
    for i in range(1, count):
        x, y, w, h, area = stats[i]
        pad = 4
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(IMG_W, x + w + pad), min(IMG_H, y + h + pad)

        # Sub-pixel coverage of this hole only (ignore neighbouring holes).
        sub_lab = labels[y0:y1, x0:x1]
        cover = (~layer.opaque[y0:y1, x0:x1]).astype(np.float64)
        cover *= (sub_lab == i) | (sub_lab == 0)
        total = float(cover.sum())
        ys, xs = np.mgrid[y0:y1, x0:x1]
        cx = float((cover * xs).sum() / total)
        cy = float((cover * ys).sum() / total)
        hole = Hole(
            cx=cx,
            cy=cy,
            width=float(cover.sum(axis=1).max()) * SX,
            height=float(cover.sum(axis=0).max()) * SY,
            diameter=2.0 * math.sqrt(total / math.pi) * SX,
            area_px=total,
        )
        (vias if area <= 100 else holes).append(hole)

    vias.sort(key=lambda hh: (round(hh.cy, 1), hh.cx))
    holes.sort(key=lambda hh: (hh.cx, hh.cy))
    return vias, holes


# --------------------------------------------------------------------------
# Contact pads
# --------------------------------------------------------------------------
@dataclass
class Pad:
    cx: float               # px
    cy: float               # px
    long_mm: float
    short_mm: float
    angle_deg: float        # CCW, KiCad convention
    area_px: int


def find_pads(layer: Layer) -> list[Pad]:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(layer.pad.astype(np.uint8), 8)
    pads: list[Pad] = []
    for i in range(1, count):
        blob = (labels == i).astype(np.uint8)
        contours, _ = cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        (cx, cy), (w, h), angle = cv2.minAreaRect(max(contours, key=cv2.contourArea))
        if w < h:
            w, h, angle = h, w, angle + 90.0
        pads.append(
            Pad(
                cx=float(cx),
                cy=float(cy),
                long_mm=float(w) * SX,
                short_mm=float(h) * SX,
                # OpenCV angles are clockwise in image space (Y down); KiCad
                # rotations are counter-clockwise.
                angle_deg=(-float(angle)) % 180.0,
                area_px=int(stats[i][4]),
            )
        )
    return pads


# --------------------------------------------------------------------------
# Skeletonisation (Guo-Hall), vectorised over the whole image
# --------------------------------------------------------------------------
def _neighbours(img: np.ndarray) -> tuple[np.ndarray, ...]:
    """P2..P9 = N, NE, E, SE, S, SW, W, NW as boolean planes."""
    p = np.pad(img, 1).astype(bool)
    return (
        p[0:-2, 1:-1],  # P2  N
        p[0:-2, 2:],    # P3  NE
        p[1:-1, 2:],    # P4  E
        p[2:, 2:],      # P5  SE
        p[2:, 1:-1],    # P6  S
        p[2:, 0:-2],    # P7  SW
        p[1:-1, 0:-2],  # P8  W
        p[0:-2, 0:-2],  # P9  NW
    )


def skeletonize(mask: np.ndarray, max_passes: int = 512) -> np.ndarray:
    """Guo-Hall thinning; returns a uint8 array of 1 px wide centre lines.

    Guo-Hall rather than the more common Zhang-Suen: the artwork is octilinear
    and Zhang-Suen leaves 45 degree strokes two pixels wide, which makes it
    nibble whole diagonal branches away one end pixel per pass.  Guo-Hall's
    connectivity number keeps those end points and produces a genuinely one
    pixel wide result on diagonals.
    """
    img = mask.astype(np.uint8).copy()
    for _ in range(max_passes):
        changed = False
        for step in (0, 1):
            p2, p3, p4, p5, p6, p7, p8, p9 = _neighbours(img)
            c = (((~p2) & (p3 | p4)).astype(np.uint8)
                 + ((~p4) & (p5 | p6)).astype(np.uint8)
                 + ((~p6) & (p7 | p8)).astype(np.uint8)
                 + ((~p8) & (p9 | p2)).astype(np.uint8))
            n1 = ((p9 | p2).astype(np.uint8) + (p3 | p4).astype(np.uint8)
                  + (p5 | p6).astype(np.uint8) + (p7 | p8).astype(np.uint8))
            n2 = ((p2 | p3).astype(np.uint8) + (p4 | p5).astype(np.uint8)
                  + (p6 | p7).astype(np.uint8) + (p8 | p9).astype(np.uint8))
            n = np.minimum(n1, n2)
            if step == 0:
                m = (p6 | p7 | (~p9)) & p8
            else:
                m = (p2 | p3 | (~p5)) & p4
            kill = (img == 1) & (c == 1) & (n >= 2) & (n <= 3) & (~m)
            if kill.any():
                img[kill] = 0
                changed = True
        if not changed:
            break
    return img


_OFFSETS = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))


def skeleton_adjacency(pixels: set[tuple[int, int]]) -> dict[tuple[int, int], list[tuple[int, int]]]:
    """8-connected adjacency with redundant diagonal links removed.

    Thinning leaves staircase artefacts where a pixel is diagonally *and*
    orthogonally connected to the same part of the line.  Dropping the diagonal
    can never disconnect anything (the orthogonal detour is always one step
    longer) and it turns those artefacts back into plain degree-2 pixels.
    """
    nbrs: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for x, y in pixels:
        adj = []
        for dx, dy in _OFFSETS:
            q = (x + dx, y + dy)
            if q not in pixels:
                continue
            if dx and dy and ((x + dx, y) in pixels or (x, y + dy) in pixels):
                continue
            adj.append(q)
        nbrs[(x, y)] = adj
    return nbrs


def skeleton_chains(sk: np.ndarray) -> list[list[tuple[int, int]]]:
    """Split a skeleton into pixel chains between end points and junctions."""
    pixels = set(zip(*np.nonzero(sk)[::-1]))          # (x, y)
    nbrs = skeleton_adjacency(pixels)

    nodes = {p for p, adj in nbrs.items() if len(adj) != 2}
    chains: list[list[tuple[int, int]]] = []
    used: set[frozenset[tuple[int, int]]] = set()

    def walk(start, first):
        chain = [start, first]
        prev, cur = start, first
        while cur not in nodes:
            nxt = [q for q in nbrs[cur] if q != prev]
            if len(nxt) != 1:
                break
            prev, cur = cur, nxt[0]
            chain.append(cur)
        return chain

    for node in nodes:
        for nb in nbrs[node]:
            key = frozenset((node, nb))
            if key in used:
                continue
            chain = walk(node, nb)
            used.add(frozenset((chain[0], chain[1])))
            if len(chain) > 1:
                used.add(frozenset((chain[-1], chain[-2])))
            chains.append(chain)

    # Closed loops have no nodes at all.
    seen = {p for ch in chains for p in ch}
    for start in pixels - seen:
        if start in seen:
            continue
        chain = [start]
        seen.add(start)
        cur, prev = start, None
        while True:
            nxt = [q for q in nbrs[cur] if q != prev and (q not in seen or q == start)]
            if not nxt:
                break
            step = nxt[0]
            chain.append(step)
            if step == start:
                break
            seen.add(step)
            prev, cur = cur, step
        if len(chain) > 2:
            chains.append(chain)
    return chains


def prune_spurs(chains: list[list[tuple[int, int]]], min_len: int) -> list[list[tuple[int, int]]]:
    """Drop short dead-end chains produced by thinning artefacts."""
    degree: dict[tuple[int, int], int] = defaultdict(int)
    for ch in chains:
        degree[ch[0]] += 1
        degree[ch[-1]] += 1
    keep = []
    for ch in chains:
        dead_end = degree[ch[0]] == 1 or degree[ch[-1]] == 1
        if dead_end and len(ch) < min_len and not (degree[ch[0]] == 1 and degree[ch[-1]] == 1):
            continue
        keep.append(ch)
    return keep


# --------------------------------------------------------------------------
# Polyline simplification and octilinear snapping
# --------------------------------------------------------------------------
OCTILINEAR = [(math.cos(math.radians(k * 45.0)), math.sin(math.radians(k * 45.0))) for k in range(8)]

# Radius, in pixels, of the via land that is cut out of the copper raster
# before thinning.  Measured: the drawn land reaches r = 5 px on both sides and
# only the incoming tracks remain beyond that.  The closest two vias on the
# board are 24 px apart, so this never severs a via-to-via link.
VIA_PUNCH_PX = 5


def rdp_indices(points: np.ndarray, epsilon: float) -> list[int]:
    """Ramer-Douglas-Peucker, returning indices of the kept vertices."""
    keep = [0, len(points) - 1]
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = points[i], points[j]
        ab = b - a
        norm = float(np.hypot(*ab))
        seg = points[i + 1:j] - a
        if norm < 1e-9:
            dist = np.hypot(seg[:, 0], seg[:, 1])
        else:
            dist = np.abs(seg[:, 0] * ab[1] - seg[:, 1] * ab[0]) / norm
        k = int(np.argmax(dist))
        if dist[k] > epsilon:
            k += i + 1
            keep.append(k)
            stack.append((i, k))
            stack.append((k, j))
    return sorted(set(keep))


def _fit_direction(points: np.ndarray, snap_deg: float) -> tuple[float, float]:
    """Total-least-squares direction of a point run, snapped to 45 deg steps."""
    centred = points - points.mean(axis=0)
    if len(points) >= 3:
        _, _, vt = np.linalg.svd(centred, full_matrices=False)
        dx, dy = float(vt[0][0]), float(vt[0][1])
    else:
        dx, dy = float(points[-1][0] - points[0][0]), float(points[-1][1] - points[0][1])
    span = points[-1] - points[0]
    if dx * span[0] + dy * span[1] < 0:
        dx, dy = -dx, -dy
    norm = math.hypot(dx, dy)
    if norm < 1e-9:
        return 1.0, 0.0
    dx, dy = dx / norm, dy / norm
    best = max(OCTILINEAR, key=lambda d: d[0] * dx + d[1] * dy)
    if math.degrees(math.acos(max(-1.0, min(1.0, best[0] * dx + best[1] * dy)))) <= snap_deg:
        return best
    return dx, dy


def fit_polyline(chain_px: list[tuple[int, int]], epsilon: float, snap_deg: float) -> list[tuple[float, float]]:
    """Turn a pixel chain into a crisp, mostly octilinear polyline."""
    pts = np.asarray(chain_px, dtype=float)
    if len(pts) < 2:
        return []
    if len(pts) == 2:
        return [tuple(pts[0]), tuple(pts[1])]

    breaks = rdp_indices(pts, epsilon)
    runs = [(breaks[i], breaks[i + 1]) for i in range(len(breaks) - 1)]

    lines = []           # (direction, offset, first index, last index)
    for i0, i1 in runs:
        run = pts[i0:i1 + 1]
        d = _fit_direction(run, snap_deg)
        n = (-d[1], d[0])
        offset = float(np.mean(run[:, 0] * n[0] + run[:, 1] * n[1]))
        lines.append([d, offset, i0, i1])

    # Merge neighbouring runs that ended up collinear.
    merged: list[list] = []
    for line in lines:
        if merged:
            pd, po = merged[-1][0], merged[-1][1]
            if abs(pd[0] * line[0][0] + pd[1] * line[0][1]) > 0.9998:
                merged[-1][3] = line[3]
                run = pts[merged[-1][2]:merged[-1][3] + 1]
                d = _fit_direction(run, snap_deg)
                n = (-d[1], d[0])
                merged[-1][0] = d
                merged[-1][1] = float(np.mean(run[:, 0] * n[0] + run[:, 1] * n[1]))
                continue
        merged.append(line)

    if len(merged) == 1:
        d, off, i0, i1 = merged[0]
        n = (-d[1], d[0])
        out = []
        for idx in (i0, i1):
            p = pts[idx]
            t = p[0] * d[0] + p[1] * d[1]
            out.append((d[0] * t + n[0] * off, d[1] * t + n[1] * off))
        return out

    verts: list[tuple[float, float]] = []
    d0, off0, i0, _ = merged[0]
    n0 = (-d0[1], d0[0])
    p = pts[i0]
    t = p[0] * d0[0] + p[1] * d0[1]
    verts.append((d0[0] * t + n0[0] * off0, d0[1] * t + n0[1] * off0))

    for k in range(len(merged) - 1):
        (dx1, dy1), c1 = merged[k][0], merged[k][1]
        (dx2, dy2), c2 = merged[k + 1][0], merged[k + 1][1]
        a1, b1 = -dy1, dx1
        a2, b2 = -dy2, dx2
        det = a1 * b2 - a2 * b1
        if abs(det) < 1e-6:
            continue
        verts.append(((c1 * b2 - c2 * b1) / det, (a1 * c2 - a2 * c1) / det))

    dl, offl, _, i1 = merged[-1]
    nl = (-dl[1], dl[0])
    p = pts[i1]
    t = p[0] * dl[0] + p[1] * dl[1]
    verts.append((dl[0] * t + nl[0] * offl, dl[1] * t + nl[1] * offl))

    out = [verts[0]]
    for v in verts[1:]:
        if math.hypot(v[0] - out[-1][0], v[1] - out[-1][1]) > 1e-6:
            out.append(v)
    return out if len(out) >= 2 else []


# --------------------------------------------------------------------------
# Terminal snapping
# --------------------------------------------------------------------------
@dataclass
class Terminal:
    """A via or contact pad that trace ends have to be anchored to."""

    x: float
    y: float
    kind: str                       # "via" | "pad"
    radius: float = 0.0             # px, vias
    half_long: float = 0.0          # px, pads
    half_short: float = 0.0         # px, pads
    angle_deg: float = 0.0          # pads, CCW
    ident: int = -1                 # index into the owning list
    net: int = 0

    @property
    def reach(self) -> float:
        if self.kind == "via":
            return self.radius
        return math.hypot(self.half_long, self.half_short)

    def contains(self, x: float, y: float, margin: float = 0.0) -> bool:
        dx, dy = x - self.x, y - self.y
        if self.kind == "via":
            return math.hypot(dx, dy) <= self.radius + margin
        # ``angle_deg`` is the KiCad rotation (counter clockwise on screen).
        # In image space, where Y grows downwards, the pad's long axis
        # therefore points along (cos a, -sin a).
        a = math.radians(self.angle_deg)
        ex, ey = math.cos(a), -math.sin(a)
        u = dx * ex + dy * ey
        v = -dx * ey + dy * ex
        return abs(u) <= self.half_long + margin and abs(v) <= self.half_short + margin


class TerminalIndex:
    """Uniform grid lookup for terminals."""

    def __init__(self, terminals: list[Terminal], cell: float = 40.0, reach_slack: float = 12.0):
        self.terminals = terminals
        self.cell = cell
        self.slack = reach_slack
        self.grid: dict[tuple[int, int], list[int]] = defaultdict(list)
        for i, t in enumerate(terminals):
            r = t.reach + reach_slack + cell
            x0, x1 = int((t.x - r) // cell), int((t.x + r) // cell)
            y0, y1 = int((t.y - r) // cell), int((t.y + r) // cell)
            for gx in range(x0, x1 + 1):
                for gy in range(y0, y1 + 1):
                    self.grid[(gx, gy)].append(i)

    def find(self, x: float, y: float, margin: float, net: int | None = None,
             kind: str | None = None) -> Terminal | None:
        """Closest terminal covering (x, y).

        When ``net`` is given the search is restricted to terminals on that
        net, which makes it safe to use a generous margin: a track can only
        ever be pulled into copper it is already electrically part of.
        ``kind`` restricts the search to vias or to pads.
        """
        best: tuple[float, Terminal] | None = None
        for i in self.grid.get((int(x // self.cell), int(y // self.cell)), ()):
            t = self.terminals[i]
            if net is not None and t.net != net:
                continue
            if kind is not None and t.kind != kind:
                continue
            if t.contains(x, y, margin):
                d = math.hypot(t.x - x, t.y - y)
                if best is None or d < best[0]:
                    best = (d, t)
        return best[1] if best else None


def _foot(p0: tuple[float, float], p1: tuple[float, float], c: tuple[float, float]) -> tuple[float, float]:
    """Closest point to ``c`` on the infinite line through p0 -> p1."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    norm = math.hypot(dx, dy)
    if norm < 1e-9:
        return p1
    t = ((c[0] - p0[0]) * dx + (c[1] - p0[1]) * dy) / norm
    return p0[0] + dx / norm * t, p0[1] + dy / norm * t


def snap_polyline(poly: list[tuple[float, float]], index: TerminalIndex,
                  margin: float, net: int | None = None,
                  net_margin: float = 0.0) -> list[tuple[float, float]]:
    """Anchor both ends of a polyline onto the pad / via it runs into.

    Vias become the exact end point, because a via is a single connection
    point.  For pads the end is pulled to the point of the *existing* trace
    line that is closest to the pad centre, so the visible geometry keeps its
    original direction while the end sits safely inside the pad copper.

    The generous, net-gated capture distance applies to pads only.  A via is a
    0.4 mm point whose land has just been punched out of the raster, so a real
    track end sits a known short distance away; letting a via reach any
    further pulls in unrelated stubs from neighbouring pads.
    """
    for end in (0, -1):
        x, y = poly[end]
        term = index.find(x, y, margin, kind="via")
        if term is None and net:
            term = index.find(x, y, max(margin, net_margin), net=net, kind="pad")
        if term is None:
            term = index.find(x, y, margin)
        if term is None:
            continue
        inner = poly[1] if end == 0 else poly[-2]
        if term.kind == "via":
            target = (term.x, term.y)
        else:
            target = _foot(inner, (x, y), (term.x, term.y))
            if not term.contains(*target):
                target = (term.x, term.y)
        if end == 0:
            poly[0] = target
        else:
            poly[-1] = target
    return poly


def dedupe_vertices(poly: list[tuple[float, float]], tol: float = 0.15) -> list[tuple[float, float]]:
    """Remove duplicate and collinear vertices."""
    out = [poly[0]]
    for p in poly[1:]:
        if math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > tol:
            out.append(p)
    if len(out) < 3:
        return out
    slim = [out[0]]
    for i in range(1, len(out) - 1):
        ax, ay = out[i][0] - slim[-1][0], out[i][1] - slim[-1][1]
        bx, by = out[i + 1][0] - out[i][0], out[i + 1][1] - out[i][1]
        cross = ax * by - ay * bx
        if abs(cross) > tol * max(1.0, math.hypot(bx, by)):
            slim.append(out[i])
    slim.append(out[-1])
    return slim


# --------------------------------------------------------------------------
# Full trace extraction for one layer
# --------------------------------------------------------------------------
@dataclass
class Polyline:
    points: list[tuple[float, float]]   # px
    net: int = 0


@dataclass
class Trace:
    """A fitted centre line plus the skeleton nodes it started and ended on."""

    points: list[tuple[float, float]]
    head: tuple[int, int]
    tail: tuple[int, int]
    net: int = 0

    def node(self, end: int) -> tuple[int, int]:
        return self.head if end == 0 else self.tail


def extract_traces(layer: Layer, vias: list[Hole], via_punch_px: int = VIA_PUNCH_PX,
                   rdp_epsilon: float = 1.0, snap_deg: float = 14.0,
                   spur_px: int = 4) -> list[Trace]:
    """Turn the copper raster of one layer into crisp polylines (pixel space).

    The via land is *cut out* of the copper before thinning.  On the back side
    a via is drawn as an annular ring, and thinning a ring produces a ring: a
    little closed squiggle of track around every via.  Cutting the land away
    lets each incoming track stop cleanly just outside the via, after which
    :func:`finish_traces` anchors it to the exact via centre - which is what
    the round via pad in KiCad already covers.

    The result is not anchored to pads or vias yet; call :func:`finish_traces`
    once the via positions have been refined and the junctions welded.
    """
    mask = layer.trace.astype(np.uint8).copy()
    for v in vias:
        cv2.circle(mask, (int(round(v.cx)), int(round(v.cy))), via_punch_px, 0, -1)

    traces: list[Trace] = []
    for chain in prune_spurs(skeleton_chains(skeletonize(mask)), spur_px):
        poly = fit_polyline(chain, rdp_epsilon, snap_deg)
        if len(poly) >= 2:
            traces.append(Trace(points=poly, head=chain[0], tail=chain[-1]))
    return traces


def finish_traces(traces: list[Trace], index: TerminalIndex, snap_margin: float = 1.5,
                  net_margin: float = 10.0, min_length_px: float = 0.2) -> list[Polyline]:
    """Anchor polylines to their pads / vias and drop the leftover fragments."""
    out: list[Polyline] = []
    for trace in traces:
        points = snap_polyline(list(trace.points), index, snap_margin,
                               net=trace.net, net_margin=net_margin)
        out.append(Polyline(points=points, net=trace.net))
    kept = []
    for poly in out:
        term = index.find(poly.points[0][0], poly.points[0][1], snap_margin)
        if term is not None and all(term.contains(x, y, snap_margin) for x, y in poly.points):
            continue
        poly.points = dedupe_vertices(poly.points)
        if len(poly.points) < 2:
            continue
        length = sum(math.dist(poly.points[i], poly.points[i + 1])
                     for i in range(len(poly.points) - 1))
        if length < min_length_px:
            continue
        kept.append(poly)
    return kept


def _meeting_point(constraints: list[tuple[tuple[float, float], tuple[float, float], float]],
                   anchor: tuple[float, float], pull: float) -> np.ndarray | None:
    """Least-squares point satisfying a set of (point-on-line, direction) pairs.

    Every constraint is weighted by the length of the track that produced it,
    because a long track fixes a position far more precisely than a short stub.
    """
    a = np.eye(2) * pull
    b = np.array(anchor, float) * pull
    for (ax, ay), (dx, dy), length in constraints:
        weight = min(length, 60.0) ** 2
        n = np.array([-dy, dx])
        a += np.outer(n, n) * weight
        b += n * (n @ np.array([ax, ay])) * weight
    try:
        return np.linalg.solve(a, b)
    except np.linalg.LinAlgError:
        return None


def _end_constraint(poly: list[tuple[float, float]], end: int):
    point = poly[end]
    inner = poly[1] if end == 0 else poly[-2]
    dx, dy = point[0] - inner[0], point[1] - inner[1]
    norm = math.hypot(dx, dy)
    if norm < 1e-9:
        return None
    return inner, (dx / norm, dy / norm), norm


def refine_via_positions(vias: list[Hole], traces: list[Trace], index: TerminalIndex,
                         snap_margin: float = 1.5, max_shift_px: float = 1.5,
                         pull: float = 0.02) -> int:
    """Pull each via centre onto the track centre lines that run into it.

    A via hole is only 3 px across in the artwork, so its raster centroid is
    quantised to whole pixels.  The tracks on the other hand are fitted from
    hundreds of pixels and are accurate to a fraction of one.  Solving for the
    point that best satisfies all incident centre lines removes the residual
    half-pixel stagger, which is what makes a long via-to-via track come out
    exactly horizontal or vertical instead of 0.6 degrees off.
    """
    incident: dict[int, list] = defaultdict(list)
    for trace in traces:
        for end in (0, -1):
            point = trace.points[end]
            term = index.find(point[0], point[1], snap_margin)
            if term is None or term.kind != "via":
                continue
            constraint = _end_constraint(trace.points, end)
            if constraint:
                incident[term.ident].append(constraint)

    moved = 0
    for ident, constraints in incident.items():
        via = vias[ident]
        solution = _meeting_point(constraints, (via.cx, via.cy), pull)
        if solution is None:
            continue
        shift = math.hypot(solution[0] - via.cx, solution[1] - via.cy)
        if shift > max_shift_px:
            continue
        if shift > 1e-4:
            moved += 1
        via.cx, via.cy = float(solution[0]), float(solution[1])
    return moved


def weld_junctions(traces: list[Trace], index: TerminalIndex, snap_margin: float = 1.5,
                   max_shift_px: float = 1.5, pull: float = 0.02) -> int:
    """Make all branches of a skeleton junction share one exact end point.

    Each branch is fitted independently, so they end up to half a pixel apart.
    That still overlaps electrically, but it makes the board unpleasant to edit
    and looks frayed when zoomed in.
    """
    groups: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    for i, trace in enumerate(traces):
        groups[trace.head].append((i, 0))
        groups[trace.tail].append((i, -1))

    welded = 0
    for node, members in groups.items():
        if len(members) < 2:
            continue
        # Pads and vias own their own end points; leave those to the snapper.
        if index.find(node[0], node[1], snap_margin + 1.0) is not None:
            continue
        constraints = []
        for i, end in members:
            constraint = _end_constraint(traces[i].points, end)
            if constraint:
                constraints.append(constraint)
        if len(constraints) < 2:
            continue
        solution = _meeting_point(constraints, node, pull)
        if solution is None or math.hypot(solution[0] - node[0], solution[1] - node[1]) > max_shift_px:
            continue
        target = (float(solution[0]), float(solution[1]))
        for i, end in members:
            traces[i].points[end] = target
        welded += 1
    return welded


def prune_dead_copper(front: Layer, back: Layer, vias: list[Hole], pads: list[Pad],
                      via_bridge_px: int = 2) -> int:
    """Delete copper islands that reach neither a pad nor a via.

    The renderings carry a one pixel colour fringe along the board outline and
    around the larger holes.  It survives the copper colour test in a few
    places and would otherwise show up as short, floating, unconnected tracks.
    """
    removed = 0
    for layer, use_pads in ((front, True), (back, False)):
        mask = layer.trace.astype(np.uint8).copy()
        if use_pads:
            mask |= layer.pad.astype(np.uint8)
        for v in vias:
            cv2.circle(mask, (int(round(v.cx)), int(round(v.cy))), via_bridge_px, 1, -1)

        _, labels = cv2.connectedComponents(mask, 8)
        alive = {int(labels[int(round(v.cy)), int(round(v.cx))]) for v in vias}
        if use_pads:
            alive |= {int(labels[int(round(p.cy)), int(round(p.cx))]) for p in pads}
        alive.discard(0)

        dead = (labels > 0) & ~np.isin(labels, list(alive))
        removed += int((layer.trace & dead).sum())
        layer.trace = layer.trace & ~dead
    return removed


# --------------------------------------------------------------------------
# Net extraction
# --------------------------------------------------------------------------
class UnionFind:
    def __init__(self) -> None:
        self.parent: dict[object, object] = {}

    def find(self, a):
        self.parent.setdefault(a, a)
        root = a
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[a] != root:
            self.parent[a], a = root, self.parent[a]
        return root

    def union(self, a, b) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


@dataclass
class NetMap:
    """Copper connectivity derived straight from the raster."""

    labels: dict[str, np.ndarray]
    net_of: dict[tuple[str, int], int]
    count: int = 0

    def at(self, side: str, x: float, y: float, search: int = 3) -> int:
        """Net number of the copper at (or nearest to) a pixel position."""
        lab = self.labels[side]
        xi, yi = int(round(x)), int(round(y))
        for radius in range(0, search + 1):
            for dy in range(-radius, radius + 1):
                for dx in range(-radius, radius + 1):
                    if radius and max(abs(dx), abs(dy)) != radius:
                        continue
                    px, py = xi + dx, yi + dy
                    if 0 <= px < IMG_W and 0 <= py < IMG_H and lab[py, px]:
                        return self.net_of[(side, int(lab[py, px]))]
        return 0


def build_nets(front: Layer, back: Layer, vias: list[Hole], via_bridge_px: int = 2) -> NetMap:
    """Label copper islands per side and merge them through the vias."""
    masks = {}
    for side, layer, include_pads in (("F", front, True), ("B", back, False)):
        m = layer.trace.astype(np.uint8).copy()
        if include_pads:
            m |= layer.pad.astype(np.uint8)
        for v in vias:
            cv2.circle(m, (int(round(v.cx)), int(round(v.cy))), via_bridge_px, 1, -1)
        masks[side] = m

    labels = {}
    uf = UnionFind()
    for side, m in masks.items():
        _, lab = cv2.connectedComponents(m, 8)
        labels[side] = lab
        for value in np.unique(lab):
            if value:
                uf.find((side, int(value)))

    for v in vias:
        x, y = int(round(v.cx)), int(round(v.cy))
        a, b = int(labels["F"][y, x]), int(labels["B"][y, x])
        if a and b:
            uf.union(("F", a), ("B", b))

    roots = sorted({uf.find(k) for k in uf.parent}, key=lambda r: (str(r[0]), r[1]))
    number = {root: i + 1 for i, root in enumerate(roots)}
    net_of = {key: number[uf.find(key)] for key in uf.parent}
    return NetMap(labels=labels, net_of=net_of, count=len(roots))


# --------------------------------------------------------------------------
# Pad pairing
# --------------------------------------------------------------------------
def pair_pads(pads: list[Pad]) -> list[tuple[int, int]]:
    """Group the contact pads into switch pairs.

    Almost every key is a pair of parallel rectangles offset by the same
    vector, so the modal nearest-neighbour offset is used as a template.  That
    resolves the diagonal runs of pads where plain nearest-neighbour matching
    would happily pair two pads belonging to different keys.
    """
    pts = np.array([[p.cx * SX, p.cy * SY] for p in pads])
    n = len(pts)
    dx = pts[:, 0][None, :] - pts[:, 0][:, None]
    dy = pts[:, 1][None, :] - pts[:, 1][:, None]
    dist = np.hypot(dx, dy)
    np.fill_diagonal(dist, np.inf)

    nn = dist.argmin(axis=1)
    offs = np.array([[dx[i, nn[i]], dy[i, nn[i]]] for i in range(n)])
    offs *= np.where(offs[:, 0:1] + offs[:, 1:2] < 0, -1.0, 1.0)
    ox, oy = np.median(offs, axis=0)

    error = np.minimum(np.hypot(dx - ox, dy - oy), np.hypot(dx + ox, dy + oy))
    candidates = sorted(
        (float(error[i, j]), i, j)
        for i in range(n) for j in range(i + 1, n) if error[i, j] < 1.0
    )
    taken: set[int] = set()
    pairs: list[tuple[int, int]] = []
    for _, i, j in candidates:
        if i in taken or j in taken:
            continue
        taken |= {i, j}
        pairs.append((i, j))

    rest = sorted(set(range(n)) - taken)
    while len(rest) >= 2:
        _, i, j = min((float(dist[a, b]), a, b) for k, a in enumerate(rest) for b in rest[k + 1:])
        pairs.append((i, j))
        rest.remove(i)
        rest.remove(j)
    return pairs


# --------------------------------------------------------------------------
# Outline filleting
# --------------------------------------------------------------------------
@dataclass
class OutlineSegment:
    kind: str                                   # "line" | "arc"
    start: tuple[float, float]
    end: tuple[float, float]
    mid: tuple[float, float] | None = None


def fillet_polygon(vertices: list[tuple[float, float]], radii: list[float]) -> list[OutlineSegment]:
    """Round the corners of a closed polygon.

    Works for convex and concave corners alike; the arc mid point is derived
    from the fillet centre, so KiCad gets the sweep direction for free.
    """
    n = len(vertices)
    tangents: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float] | None]] = []
    for i in range(n):
        prev_v = np.array(vertices[(i - 1) % n], float)
        cur = np.array(vertices[i], float)
        next_v = np.array(vertices[(i + 1) % n], float)
        d1 = prev_v - cur
        d2 = next_v - cur
        d1 /= np.linalg.norm(d1)
        d2 /= np.linalg.norm(d2)
        r = radii[i]
        cosine = float(np.clip(d1 @ d2, -1.0, 1.0))
        theta = math.acos(cosine)
        if r <= 0.0 or theta < 1e-6 or abs(theta - math.pi) < 1e-6:
            tangents.append((tuple(cur), tuple(cur), None))
            continue
        offset = r / math.tan(theta / 2.0)
        p1 = cur + d1 * offset
        p2 = cur + d2 * offset
        bisector = d1 + d2
        bisector /= np.linalg.norm(bisector)
        centre = cur + bisector * (r / math.sin(theta / 2.0))
        u = (p1 - centre) + (p2 - centre)
        u /= np.linalg.norm(u)
        tangents.append((tuple(p1), tuple(p2), tuple(centre + u * r)))

    out: list[OutlineSegment] = []
    for i in range(n):
        p1, p2, mid = tangents[i]
        if mid is not None:
            out.append(OutlineSegment("arc", p1, p2, mid))
        start = tangents[i][1]
        end = tangents[(i + 1) % n][0]
        if math.dist(start, end) > 1e-9:
            out.append(OutlineSegment("line", start, end))
    return out
