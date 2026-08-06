#!/usr/bin/env python3
"""Generate the ``open-mitsumi`` KiCad project from the A500 membrane PNGs.

The board is a two layer, 0.6 mm FR-4 clone of the original Amiga 500 keyboard
membrane.  Everything - outline, mounting holes, vias, contact pads and both
copper layers - is derived from the two cleaned renderings in
``docs/a500-keyboard-membrane``:

    light green  -> copper track      (redrawn with one uniform width)
    yellow       -> exposed contact   (redrawn with one uniform size)
    small hole   -> via
    large hole   -> non plated mounting hole
    transparent  -> outside the board outline

Run from the repository root::

    python scripts/generate_open_mitsumi_pcb.py

Use ``--report`` to print the extracted measurements without writing files.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

import membrane_vectorizer as mv  # noqa: E402

# --------------------------------------------------------------------------
# Board / process constants
#
# Every value below was measured on the source PNGs (see --report) and then
# rounded to a single crisp value so that all tracks share one width and all
# contact pads share one size, as required for a manufacturable board.
# --------------------------------------------------------------------------
BOARD_THICKNESS_MM = 0.6
COPPER_THICKNESS_MM = 0.035
MASK_THICKNESS_MM = 0.01
CORE_THICKNESS_MM = BOARD_THICKNESS_MM - 2 * (COPPER_THICKNESS_MM + MASK_THICKNESS_MM)

TRACK_WIDTH_MM = 0.30            # measured 0.28 - 0.42 mm, unified
CLEARANCE_MM = 0.20

VIA_DIAMETER_MM = 0.80           # measured hole 0.42 mm -> 0.4 mm drill
VIA_DRILL_MM = 0.40

CONTACT_LONG_MM = 3.90           # measured 3.859 +- 0.049 mm
CONTACT_SHORT_MM = 2.60          # measured 2.583 +- 0.051 mm

FINGER_WIDTH_MM = 0.70           # measured 0.674 mm
FINGER_LENGTH_MM = 4.10          # measured 4.092 mm
FINGER_PITCH_MM = 1.25           # measured 1.2536 mm
FINGER_COUNT = 31

SILK_SIZE_MM = 1.20              # nominal key legend height, shrunk where it does not fit
SILK_MIN_SIZE_MM = 0.60
SILK_THICKNESS_RATIO = 0.15
SILK_GLYPH_ADVANCE = 1.0         # KiCad stroke font: one glyph is about one size wide
SILK_KEEPOUT_MM = 0.25           # gap kept between a legend and any exposed copper

MOUNT_HOLE_MM = 6.60             # measured 6.575 +- 0.011 mm
SMALL_HOLE_MM = 3.50             # measured 3.507 mm
OVAL_HOLE_MM = (8.35, 6.40)      # measured 8.325 x 6.42 mm

# Outline, measured on the front PNG and rounded to 0.1 mm.  The outer edges
# are pinned to the nominal 441.0 x 134.9 mm envelope.
OUT_LEFT, OUT_TOP = 0.0, 0.0
OUT_RIGHT, OUT_BOTTOM = mv.BOARD_W_MM, mv.BOARD_H_MM
STEP_X = 272.6                   # right edge of the full height left section
STEP_Y = 34.4                    # top edge of the lower right section
TAB_LEFT, TAB_RIGHT, TAB_TOP = 293.0, 332.5, 25.8
R_OUTER, R_STEP, R_TAB_BASE, R_TAB_TOP = 2.0, 1.5, 1.0, 0.5

UUID_NAMESPACE = uuid.UUID("8f2c6f5e-6f1a-5c2a-9d0e-4a1b2c3d4e5f")

# Key names and positions from
# docs/mechanical-master/OpenMitsumi_Mechanical_Master_Measurements_Rev0.7.xlsx
# (X from the left edge, Y up from the bottom edge, millimetres).
KEY_REFERENCES: list[tuple[str, float, float]] = [
    ("ESC", 6.5, 117.0), ("F1", 37.0, 117.0), ("F2", 61.0, 117.0), ("F3", 85.0, 117.0),
    ("F4", 109.0, 117.0), ("F5", 133.0, 117.0), ("F6", 166.0, 117.0), ("F7", 190.0, 117.0),
    ("F8", 214.0, 117.0), ("F9", 238.0, 117.0), ("F10", 261.5, 117.0),
    ("GRAVE", 11.0, 88.5), ("1", 35.0, 88.5), ("2", 54.0, 88.5), ("3", 73.0, 88.5),
    ("4", 92.0, 88.5), ("5", 111.0, 88.5), ("6", 130.0, 88.5), ("7", 149.0, 88.5),
    ("8", 168.0, 88.5), ("9", 187.0, 88.5), ("0", 206.5, 88.5), ("MINUS", 225.5, 88.5),
    ("EQUAL", 244.5, 88.5), ("BACKSLASH", 263.5, 88.5), ("BACKSPACE", 283.0, 88.5),
    ("DEL", 316.0, 88.5), ("HELP", 344.5, 88.5),
    ("KP_RPAREN", 397.5, 88.5), ("KP_SLASH", 416.5, 88.5), ("KP_LPAREN", 378.0, 88.0),
    ("KP_ASTERISK", 435.5, 88.0),
    ("TAB", 15.5, 69.0), ("Q", 44.0, 69.0), ("W", 63.5, 69.0), ("E", 82.5, 69.0),
    ("R", 101.5, 69.0), ("T", 120.5, 69.0), ("Y", 139.5, 69.0), ("U", 158.5, 69.0),
    ("I", 177.5, 69.0), ("O", 197.0, 69.0), ("P", 216.0, 69.0), ("LBRACKET", 235.0, 69.0),
    ("RBRACKET", 254.0, 69.0), ("KP7", 378.0, 69.0), ("KP8", 397.5, 69.0),
    ("KP9", 416.5, 69.0), ("KP_MINUS", 435.5, 69.0),
    ("CTRL", 8.5, 50.0), ("CAPSLOCK", 30.0, 50.0), ("A", 49.0, 50.0), ("S", 68.0, 50.0),
    ("D", 87.0, 50.0), ("F", 106.0, 50.0), ("G", 125.5, 50.0), ("H", 144.5, 50.0),
    ("J", 163.5, 50.0), ("K", 182.5, 50.0), ("L", 201.5, 50.0), ("SEMICOLON", 220.5, 50.0),
    ("QUOTE", 239.5, 50.0), ("BLANK1", 259.0, 50.0), ("RETURN_A", 270.4, 50.3),
    ("RETURN_B", 280.0, 60.0),
    ("UP", 330.5, 50.0), ("KP4", 378.0, 50.0), ("KP5", 397.5, 50.0), ("KP6", 416.5, 50.0),
    ("KP_PLUS", 435.5, 50.0),
    ("LSHIFT_B", 13.0, 31.0), ("LSHIFT_A", 23.0, 31.2),
    ("BLANK2", 39.5, 31.0), ("Z", 58.5, 31.0), ("X", 77.5, 31.0),
    ("C", 96.5, 31.0), ("V", 115.5, 31.0), ("B", 134.5, 31.0), ("N", 154.0, 31.0),
    ("M", 173.0, 31.0), ("COMMA", 192.0, 31.0), ("PERIOD", 211.0, 31.0),
    ("SLASH", 230.0, 31.0), ("RSHIFT", 266.0, 31.0), ("LEFT", 311.5, 31.0),
    ("DOWN", 330.5, 31.0), ("RIGHT", 349.5, 31.0), ("KP1", 378.0, 31.0),
    ("KP2", 397.5, 31.0), ("KP3", 416.5, 31.0),
    ("LALT", 22.5, 12.0), ("LAMIGA", 46.5, 12.0), ("SPACE", 144.5, 12.0),
    ("RAMIGA", 242.0, 12.0), ("RALT", 266.0, 12.0), ("KP0", 387.5, 12.0),
    ("KP_PERIOD", 416.5, 12.0), ("KP_ENTER", 435.5, 22.0),
]
LED_REFERENCE = ("CAPSLOCK_LED", 27.0, 62.5)


def stable_uuid(key: str) -> str:
    return str(uuid.uuid5(UUID_NAMESPACE, key))


def fmt(value: float) -> str:
    """Millimetres with 1 nm resolution and no trailing noise."""
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def xy(point: tuple[float, float]) -> str:
    return f"{fmt(point[0])} {fmt(point[1])}"


# --------------------------------------------------------------------------
# Extraction
# --------------------------------------------------------------------------
@dataclass
class Contact:
    """One pair of contact pads (a key) or the caps lock LED."""

    name: str
    reference: str
    centre: tuple[float, float]                 # mm
    pads: list[tuple[tuple[float, float], float, int]]   # (mm position, angle, net)
    silk_angle: float = 315.0
    silk_size: float = SILK_SIZE_MM


@dataclass
class Board:
    vias: list[tuple[mv.Hole, int]]
    holes: list[mv.Hole]
    contacts: list[Contact]
    fingers: list[tuple[tuple[float, float], int]]
    tracks: dict[str, list[mv.Polyline]]
    nets: dict[int, str]


def snap_angle(angle: float) -> float:
    return round(angle / 45.0) * 45.0 % 180.0


def straighten_known_artwork_defects(tracks: dict[str, list[mv.Polyline]],
                                      vias: list[mv.Hole]) -> None:
    """Remove three local raster quantisation jogs around C, V and X."""
    def find_via(target_mm: tuple[float, float]) -> mv.Hole:
        matches = [v for v in vias if math.dist(mv.px_to_mm(v.cx, v.cy), target_mm) < 0.5]
        if len(matches) != 1:
            raise RuntimeError(f"expected one via near {target_mm}, found {len(matches)}")
        return matches[0]

    def incident(layer: str, point: tuple[float, float]) -> tuple[mv.Polyline, int]:
        matches = []
        for poly in tracks[layer]:
            for end in (0, -1):
                if math.dist(poly.points[end], point) < 0.01:
                    matches.append((poly, end))
        if len(matches) != 1:
            raise RuntimeError(f"expected one {layer} track at {mv.px_to_mm(*point)}, found {len(matches)}")
        return matches[0]

    def endpoint_indices(end: int) -> tuple[int, int, int]:
        return (0, 1, 2) if end == 0 else (-1, -2, -3)

    # Keep the C via on its long vertical back trace. Pull the preceding top
    # vertex under it and retain a true 45 degree approach from the prior turn.
    c_via = find_via((100.77, 114.58))
    c_poly, c_end = incident("F.Cu", (c_via.cx, c_via.cy))
    endpoint, adjacent, prior = endpoint_indices(c_end)
    px, py = c_poly.points[prior]
    diagonal_dy = abs(c_via.cx - px) * mv.SX / mv.SY
    c_poly.points[adjacent] = (c_via.cx, py - diagonal_dy)

    # The two vias below V belong on one vertical. Move the lower one by the
    # width of the raster jog, straighten B.Cu, and carry its F.Cu turn with it.
    v_top = find_via((108.95, 110.21))
    v_bottom = find_via((108.66, 123.19))
    old_bottom = (v_bottom.cx, v_bottom.cy)
    v_front, v_front_end = incident("F.Cu", old_bottom)
    v_back, _ = incident("B.Cu", old_bottom)
    other_back_end = min(
        (v_back.points[0], v_back.points[-1]),
        key=lambda p: math.dist(p, (v_top.cx, v_top.cy)),
    )
    if math.dist(other_back_end, (v_top.cx, v_top.cy)) >= 0.01:
        raise RuntimeError("expected the V back trace to join the vertically adjacent vias")
    shift_x = v_top.cx - v_bottom.cx
    v_bottom.cx = v_top.cx
    front_endpoint, front_adjacent, _ = endpoint_indices(v_front_end)
    v_front.points[front_endpoint] = (v_bottom.cx, v_bottom.cy)
    ax, ay = v_front.points[front_adjacent]
    v_front.points[front_adjacent] = (ax + shift_x, ay)
    v_back.points = mv.dedupe_vertices([(v_top.cx, y) for _, y in v_back.points])

    # Preserve the vertical back trace at X and move only the end of the
    # preceding horizontal run so its final top-layer segment is exactly 45.
    x_via = find_via((71.97, 114.02))
    x_poly, x_end = incident("F.Cu", (x_via.cx, x_via.cy))
    _, x_adjacent, _ = endpoint_indices(x_end)
    _, ay = x_poly.points[x_adjacent]
    diagonal_dx = abs(x_via.cy - ay) * mv.SY / mv.SX
    x_poly.points[x_adjacent] = (x_via.cx - diagonal_dx, ay)

    # The next CON20 via down has a short off-angle tail after an otherwise
    # diagonal run. Extend that diagonal directly to the via.
    x_lower_via = find_via((71.97, 128.27))
    x_lower_poly, x_lower_end = incident("F.Cu", (x_lower_via.cx, x_lower_via.cy))
    _, lower_adjacent, lower_prior = endpoint_indices(x_lower_end)
    _, py = x_lower_poly.points[lower_prior]
    diagonal_dx = abs(x_lower_via.cy - py) * mv.SY / mv.SX
    x_lower_poly.points[lower_prior] = (x_lower_via.cx + diagonal_dx, py)
    del x_lower_poly.points[lower_adjacent]


# --------------------------------------------------------------------------
# Silkscreen key legends
# --------------------------------------------------------------------------
def rect_corners(centre: tuple[float, float], size: tuple[float, float],
                 angle_deg: float) -> np.ndarray:
    """Corners of a rectangle rotated by a KiCad angle (Y grows downwards)."""
    a = math.radians(angle_deg)
    ex = np.array([math.cos(a), -math.sin(a)])
    ey = np.array([-ex[1], ex[0]])
    half = np.array(size) / 2.0
    c = np.array(centre)
    return np.array([c + ex * sx * half[0] + ey * sy * half[1]
                     for sx, sy in ((1, 1), (1, -1), (-1, -1), (-1, 1))])


def rects_overlap(a: np.ndarray, b: np.ndarray) -> bool:
    """Separating axis test for two convex quads."""
    for quad in (a, b):
        for i in range(len(quad)):
            edge = quad[(i + 1) % len(quad)] - quad[i]
            axis = np.array([-edge[1], edge[0]])
            norm = float(np.hypot(*axis))
            if norm < 1e-12:
                continue
            axis = axis / norm
            pa, pb = a @ axis, b @ axis
            if pa.max() < pb.min() or pb.max() < pa.min():
                return False
    return True


def legend_box(contact: Contact, size: float) -> np.ndarray:
    width = len(contact.name) * size * SILK_GLYPH_ADVANCE + 2 * SILK_KEEPOUT_MM
    height = size + 2 * SILK_KEEPOUT_MM
    return rect_corners(contact.centre, (width, height), contact.silk_angle)


def fit_silk_legends(contacts: list[Contact],
                     fingers: list[tuple[tuple[float, float], int]]) -> None:
    """Shrink each key legend until it clears all exposed copper and its peers.

    The two contacts of a key are offset along one diagonal, so the corridor
    between them runs along the other one - that is where the legend goes, at
    45 degrees left or right depending on which way round the key is built.
    """
    obstacles = [rect_corners(pos, (CONTACT_LONG_MM, CONTACT_SHORT_MM), angle)
                 for c in contacts for pos, angle, _ in c.pads]
    obstacles += [rect_corners(pos, (FINGER_WIDTH_MM, FINGER_LENGTH_MM), 0.0)
                  for pos, _ in fingers]

    steps = [SILK_SIZE_MM - 0.05 * i for i in range(int((SILK_SIZE_MM - SILK_MIN_SIZE_MM) / 0.05) + 1)]
    for contact in contacts:
        contact.silk_size = SILK_MIN_SIZE_MM
        for size in steps:
            box = legend_box(contact, size)
            if not any(rects_overlap(box, o) for o in obstacles):
                contact.silk_size = size
                break

    # Now resolve legend against legend, shrinking the larger one first.
    for _ in range(6):
        clash = False
        for i, a in enumerate(contacts):
            for b in contacts[i + 1:]:
                if math.dist(a.centre, b.centre) > 40.0:
                    continue
                if not rects_overlap(legend_box(a, a.silk_size), legend_box(b, b.silk_size)):
                    continue
                clash = True
                victim = a if a.silk_size >= b.silk_size else b
                victim.silk_size = round(victim.silk_size - 0.05, 2)
        if not clash:
            break


def extract(root: Path, verbose: bool = True) -> Board:
    doc = root / "docs" / "a500-keyboard-membrane"
    front = mv.load_layer(doc / "a500-keyboard-membrane-front.png", "F.Cu", "front", mirror=False)
    back = mv.load_layer(doc / "a500-keyboard-membrane-back.png", "B.Cu", "back", mirror=True)

    vias, holes = mv.find_holes(front)
    back_vias, back_holes = mv.find_holes(back)
    if len(vias) != len(back_vias) or len(holes) != len(back_holes):
        raise RuntimeError("front and back PNG disagree about the hole pattern")

    pads = mv.find_pads(front)
    fingers = sorted((p for p in pads if p.area_px < 300), key=lambda p: p.cx)
    contacts_px = [p for p in pads if p.area_px >= 300]
    if len(fingers) != FINGER_COUNT:
        raise RuntimeError(f"expected {FINGER_COUNT} connector fingers, found {len(fingers)}")

    dead = mv.prune_dead_copper(front, back, vias, pads)
    if verbose and dead:
        print(f"  discarded {dead} px of floating render fringe")

    nets = mv.build_nets(front, back, vias)

    # The via land is cut out of the copper before thinning, so a track stops
    # roughly VIA_PUNCH_PX away from the centre and has to be caught from there.
    via_capture_px = max(VIA_DIAMETER_MM / 2 / mv.SX, mv.VIA_PUNCH_PX + 2.0)

    def make_index() -> mv.TerminalIndex:
        terminals = [mv.Terminal(v.cx, v.cy, "via", radius=via_capture_px, ident=i,
                                 net=nets.at("F", v.cx, v.cy) or nets.at("B", v.cx, v.cy))
                     for i, v in enumerate(vias)]
        for i, p in enumerate(pads):
            terminals.append(mv.Terminal(
                p.cx, p.cy, "pad",
                half_long=p.long_mm / mv.SX / 2,
                half_short=p.short_mm / mv.SX / 2,
                angle_deg=p.angle_deg,
                ident=i,
                net=nets.at("F", p.cx, p.cy),
            ))
        return mv.TerminalIndex(terminals)

    # Pass 1: fit centre lines, then pull the coarse via centroids onto them.
    raw = {}
    for side, layer in (("F", front), ("B", back)):
        traces = mv.extract_traces(layer, vias)
        for trace in traces:
            mid = trace.points[len(trace.points) // 2]
            trace.net = nets.at(side, mid[0], mid[1], search=4) or \
                nets.at(side, trace.points[0][0], trace.points[0][1], search=4)
        raw[layer.name] = traces

    index = make_index()
    all_traces = [t for traces in raw.values() for t in traces]
    moved = mv.refine_via_positions(vias, all_traces, index)

    # Pass 2: weld the branch ends of every junction to a single point and
    # anchor the tracks to the refined pads and vias.
    index = make_index()
    welded = sum(mv.weld_junctions(traces, index) for traces in raw.values())
    if verbose:
        print(f"  refined {moved} via centres, welded {welded} track junctions")

    tracks: dict[str, list[mv.Polyline]] = {}
    for layer in (front, back):
        polys = mv.finish_traces(raw[layer.name], index)
        tracks[layer.name] = polys
        if verbose:
            print(f"  {layer.name}: {len(polys)} tracks, {sum(len(p.points) - 1 for p in polys)} segments")
    straighten_known_artwork_defects(tracks, vias)

    # ---- contacts -------------------------------------------------------
    pairs = mv.pair_pads(contacts_px)
    references = [(name, x, mv.BOARD_H_MM - y) for name, x, y in KEY_REFERENCES]
    led_ref = (LED_REFERENCE[0], LED_REFERENCE[1], mv.BOARD_H_MM - LED_REFERENCE[2])

    entries = []
    for i, j in pairs:
        a, b = contacts_px[i], contacts_px[j]
        pos = [(a.cx * mv.SX, a.cy * mv.SY), (b.cx * mv.SX, b.cy * mv.SY)]
        pos.sort()
        centre = ((pos[0][0] + pos[1][0]) / 2, (pos[0][1] + pos[1][1]) / 2)
        entries.append((centre, [a, b]))
    entries.sort(key=lambda e: (round(e[0][1] / 5), e[0][0]))

    names: dict[int, str] = {}
    for name, rx, ry in references + [led_ref]:
        k = min(range(len(entries)), key=lambda i: math.dist(entries[i][0], (rx, ry)))
        if k not in names:
            names[k] = name

    contacts: list[Contact] = []
    switch_no = 0
    for k, (centre, pair) in enumerate(entries):
        name = names.get(k, "")
        if name == LED_REFERENCE[0]:
            reference = "D1"
        else:
            switch_no += 1
            reference = f"SW{switch_no}"
        pad_info = []
        for p in sorted(pair, key=lambda q: (q.cx, q.cy)):
            pad_info.append((
                (p.cx * mv.SX, p.cy * mv.SY),
                snap_angle(p.angle_deg),
                nets.at("F", p.cx, p.cy),
            ))
        # The legend runs parallel to the contacts' long axis, i.e. along the
        # gap between them: 45 degrees one way or the other.
        silk_angle = 45.0 if pad_info[0][1] == 45.0 else 315.0
        contacts.append(Contact(name=name or f"KEY{switch_no}", reference=reference,
                                centre=centre, pads=pad_info, silk_angle=silk_angle))

    # ---- connector fingers ---------------------------------------------
    # Centre the finger array on the tail rather than on its measured
    # centroid, so the gap from the tail edge to the first finger matches the
    # gap to the last one.  The artwork is 0.13 mm off centre, which shows up
    # as visibly different margins at the two ends.
    centre_x = (TAB_LEFT + TAB_RIGHT) / 2
    first_x = centre_x - FINGER_PITCH_MM * (FINGER_COUNT - 1) / 2
    finger_y = TAB_TOP + FINGER_LENGTH_MM / 2
    finger_list = []
    for i, p in enumerate(fingers):
        finger_list.append(((first_x + i * FINGER_PITCH_MM, finger_y), nets.at("F", p.cx, p.cy)))
    if verbose:
        edge_gap = (first_x - FINGER_WIDTH_MM / 2) - TAB_LEFT
        print(f"  connector: {FINGER_COUNT} fingers at {FINGER_PITCH_MM} mm pitch, "
              f"{edge_gap:.3f} mm to each tail edge")

    net_names = name_nets(nets, finger_list)
    via_list = [(v, nets.at("F", v.cx, v.cy) or nets.at("B", v.cx, v.cy)) for v in vias]
    fit_silk_legends(contacts, finger_list)
    if verbose:
        sizes = collections.Counter(c.silk_size for c in contacts)
        print("  key legends: " + ", ".join(f"{n}x {s:.2f} mm" for s, n in sorted(sizes.items(), reverse=True)))
    board = Board(vias=via_list, holes=holes, contacts=contacts, fingers=finger_list,
                  tracks=tracks, nets=net_names)
    compact_nets(board)
    return board


def compact_nets(board: Board) -> None:
    """Renumber the nets so only the ones actually used end up in the board."""
    used = {net for polys in board.tracks.values() for net in (p.net for p in polys)}
    used |= {net for _, net in board.vias}
    used |= {net for c in board.contacts for _, _, net in c.pads}
    used |= {net for _, net in board.fingers}
    used.discard(0)

    order = sorted(used, key=lambda n: (not board.nets[n].startswith("CON"), board.nets[n]))
    remap = {old: i + 1 for i, old in enumerate(order)}

    counter = 0
    names: dict[int, str] = {}
    for old in order:
        name = board.nets[old]
        if not name.startswith("CON"):
            counter += 1
            name = f"N{counter:02d}"
        names[remap[old]] = name

    for polys in board.tracks.values():
        for poly in polys:
            poly.net = remap.get(poly.net, 0)
    board.vias = [(v, remap.get(net, 0)) for v, net in board.vias]
    for contact in board.contacts:
        contact.pads = [(pos, angle, remap.get(net, 0)) for pos, angle, net in contact.pads]
    board.fingers = [(pos, remap.get(net, 0)) for pos, net in board.fingers]
    board.nets = names


def name_nets(nets: mv.NetMap, fingers: list[tuple[tuple[float, float], int]]) -> dict[int, str]:
    """Name every net; the ones that reach the connector get its pin number."""
    names: dict[int, str] = {}
    for i, (_, net) in enumerate(fingers, start=1):
        if net and net not in names:
            names[net] = f"CON{i:02d}"
    counter = 0
    for net in range(1, nets.count + 1):
        if net not in names:
            counter += 1
            names[net] = f"NET{counter:03d}"
    return names


# --------------------------------------------------------------------------
# KiCad output
# --------------------------------------------------------------------------
LAYER_TABLE = """\
\t\t(0 "F.Cu" signal)
\t\t(31 "B.Cu" signal)
\t\t(32 "B.Adhes" user "B.Adhesive")
\t\t(33 "F.Adhes" user "F.Adhesive")
\t\t(34 "B.Paste" user)
\t\t(35 "F.Paste" user)
\t\t(36 "B.SilkS" user "B.Silkscreen")
\t\t(37 "F.SilkS" user "F.Silkscreen")
\t\t(38 "B.Mask" user)
\t\t(39 "F.Mask" user)
\t\t(40 "Dwgs.User" user "User.Drawings")
\t\t(41 "Cmts.User" user "User.Comments")
\t\t(42 "Eco1.User" user "User.Eco1")
\t\t(43 "Eco2.User" user "User.Eco2")
\t\t(44 "Edge.Cuts" user)
\t\t(45 "Margin" user)
\t\t(46 "B.CrtYd" user "B.Courtyard")
\t\t(47 "F.CrtYd" user "F.Courtyard")
\t\t(48 "B.Fab" user)
\t\t(49 "F.Fab" user)"""


def outline_segments() -> list[mv.OutlineSegment]:
    vertices = [
        (OUT_LEFT, OUT_TOP),
        (STEP_X, OUT_TOP),
        (STEP_X, STEP_Y),
        (TAB_LEFT, STEP_Y),
        (TAB_LEFT, TAB_TOP),
        (TAB_RIGHT, TAB_TOP),
        (TAB_RIGHT, STEP_Y),
        (OUT_RIGHT, STEP_Y),
        (OUT_RIGHT, OUT_BOTTOM),
        (OUT_LEFT, OUT_BOTTOM),
    ]
    radii = [R_OUTER, R_OUTER, R_STEP, R_TAB_BASE, R_TAB_TOP,
             R_TAB_TOP, R_TAB_BASE, R_OUTER, R_OUTER, R_OUTER]
    return mv.fillet_polygon(vertices, radii)


def property_block(name: str, value: str, at: tuple[float, float], layer: str,
                   key: str, hide: bool) -> str:
    lines = [f'\t\t(property "{name}" "{value}"',
             f"\t\t\t(at {xy(at)} 0)",
             f'\t\t\t(layer "{layer}")']
    if hide:
        lines.append("\t\t\t(hide yes)")
    lines += [f'\t\t\t(uuid "{stable_uuid(key)}")',
              "\t\t\t(effects",
              "\t\t\t\t(font",
              "\t\t\t\t\t(size 1 1)",
              "\t\t\t\t\t(thickness 0.15)",
              "\t\t\t\t)",
              "\t\t\t)",
              "\t\t)"]
    return "\n".join(lines)


def silk_text(text: str, angle: float, key: str, size: float, thickness: float) -> str:
    return "\n".join([
        f'\t\t(fp_text user "{text}"',
        f"\t\t\t(at 0 0 {fmt(angle)})",
        '\t\t\t(layer "F.SilkS")',
        f'\t\t\t(uuid "{stable_uuid(key)}")',
        "\t\t\t(effects",
        "\t\t\t\t(font",
        f"\t\t\t\t\t(size {fmt(size)} {fmt(size)})",
        f"\t\t\t\t\t(thickness {fmt(thickness)})",
        "\t\t\t\t)",
        "\t\t\t)",
        "\t\t)",
    ])


def contact_footprint(contact: Contact, nets: dict[int, str]) -> str:
    cx, cy = contact.centre
    lib = "OpenMitsumi:MembraneContact_LED" if contact.reference == "D1" else "OpenMitsumi:MembraneContact_Key"
    out = [f'\t(footprint "{lib}"',
           '\t\t(layer "F.Cu")',
           f'\t\t(uuid "{stable_uuid("fp:" + contact.reference)}")',
           f"\t\t(at {xy((cx, cy))})",
           '\t\t(descr "Amiga 500 keyboard membrane contact pair")',
           '\t\t(attr smd exclude_from_pos_files exclude_from_bom)']
    out.append(property_block("Reference", contact.reference, (0, -4.5), "F.SilkS",
                              "ref:" + contact.reference, hide=True))
    out.append(property_block("Value", contact.name, (0, 4.5), "F.Fab",
                              "val:" + contact.reference, hide=True))
    out.append(property_block("Footprint", lib, (0, 0), "F.Fab",
                              "fpp:" + contact.reference, hide=True))
    # Key legend, laid along the free corridor between the two contacts.
    out.append(silk_text(contact.name, contact.silk_angle, "silk:" + contact.reference,
                         contact.silk_size, contact.silk_size * SILK_THICKNESS_RATIO))
    for i, ((px, py), angle, net) in enumerate(contact.pads, start=1):
        key = f"pad:{contact.reference}:{i}"
        out += [f'\t\t(pad "{i}" smd rect',
                f"\t\t\t(at {xy((px - cx, py - cy))} {fmt(angle)})",
                f"\t\t\t(size {fmt(CONTACT_LONG_MM)} {fmt(CONTACT_SHORT_MM)})",
                '\t\t\t(layers "F.Cu" "F.Mask")',
                f'\t\t\t(net {net} "{nets.get(net, "")}")' if net else "",
                f'\t\t\t(uuid "{stable_uuid(key)}")',
                "\t\t)"]
    out.append("\t)")
    return "\n".join(line for line in out if line != "") + "\n"


def connector_footprint(fingers: list[tuple[tuple[float, float], int]], nets: dict[int, str]) -> str:
    cx = sum(p[0][0] for p in fingers) / len(fingers)
    cy = fingers[0][0][1]
    out = ['\t(footprint "OpenMitsumi:MembraneTail_31x1.25mm"',
           '\t\t(layer "F.Cu")',
           f'\t\t(uuid "{stable_uuid("fp:J1")}")',
           f"\t\t(at {xy((cx, cy))})",
           '\t\t(descr "31 way 1.25 mm pitch membrane tail, gold fingers on the top side")',
           '\t\t(attr smd exclude_from_pos_files exclude_from_bom)']
    out.append(property_block("Reference", "J1", (0, -4.0), "F.SilkS", "ref:J1", hide=False))
    out.append(property_block("Value", "MembraneTail_31", (0, 4.0), "F.Fab", "val:J1", hide=True))
    for i, ((px, py), net) in enumerate(fingers, start=1):
        out += [f'\t\t(pad "{i}" smd rect',
                f"\t\t\t(at {xy((px - cx, py - cy))})",
                f"\t\t\t(size {fmt(FINGER_WIDTH_MM)} {fmt(FINGER_LENGTH_MM)})",
                '\t\t\t(layers "F.Cu" "F.Mask")',
                f'\t\t\t(net {net} "{nets.get(net, "")}")' if net else "",
                f'\t\t\t(uuid "{stable_uuid(f"pad:J1:{i}")}")',
                "\t\t)"]
    out.append("\t)")
    return "\n".join(line for line in out if line != "") + "\n"


def hole_footprint(reference: str, centre: tuple[float, float], size: tuple[float, float]) -> str:
    width, height = size
    round_hole = abs(width - height) < 1e-6
    shape = "circle" if round_hole else "oval"
    drill = f"(drill {fmt(width)})" if round_hole else f"(drill oval {fmt(width)} {fmt(height)})"
    value = f"{fmt(width)}mm" if round_hole else f"{fmt(width)}x{fmt(height)}mm"
    out = [f'\t(footprint "OpenMitsumi:MountingHole_{value}_NPTH"',
           '\t\t(layer "F.Cu")',
           f'\t\t(uuid "{stable_uuid("fp:" + reference)}")',
           f"\t\t(at {xy(centre)})",
           '\t\t(descr "Non plated membrane locating hole")',
           '\t\t(attr through_hole exclude_from_pos_files exclude_from_bom)']
    out.append(property_block("Reference", reference, (0, -(height / 2 + 1.2)), "F.SilkS",
                              "ref:" + reference, hide=True))
    out.append(property_block("Value", value, (0, height / 2 + 1.2), "F.Fab",
                              "val:" + reference, hide=True))
    out += ['\t\t(pad "" np_thru_hole ' + shape,
            "\t\t\t(at 0 0)",
            f"\t\t\t(size {fmt(width)} {fmt(height)})",
            "\t\t\t" + drill,
            '\t\t\t(layers "F&B.Cu" "F.Mask" "B.Mask")',
            f'\t\t\t(uuid "{stable_uuid("pad:" + reference)}")',
            "\t\t)",
            "\t)"]
    return "\n".join(out) + "\n"


def build_pcb(board: Board) -> str:
    lines: list[str] = []
    add = lines.append

    add("(kicad_pcb")
    add("\t(version 20240108)")
    add('\t(generator "openmitsumi_membrane_import")')
    add('\t(generator_version "8.0")')
    add("\t(general")
    add(f"\t\t(thickness {fmt(BOARD_THICKNESS_MM)})")
    add("\t\t(legacy_teardrops no)")
    add("\t)")
    add('\t(paper "A2")')
    add("\t(title_block")
    add('\t\t(title "OpenMitsumi - Amiga 500 keyboard membrane")')
    add('\t\t(rev "0.1")')
    add('\t\t(company "OpenMitsumi")')
    add('\t\t(comment 1 "Generated by scripts/generate_open_mitsumi_pcb.py")')
    add('\t\t(comment 2 "Source: docs/a500-keyboard-membrane/*.png")')
    add("\t)")
    add("\t(layers")
    add(LAYER_TABLE)
    add("\t)")

    add("\t(setup")
    add("\t\t(stackup")
    add('\t\t\t(layer "F.SilkS"')
    add('\t\t\t\t(type "Top Silk Screen")')
    add("\t\t\t)")
    add('\t\t\t(layer "F.Paste"')
    add('\t\t\t\t(type "Top Solder Paste")')
    add("\t\t\t)")
    add('\t\t\t(layer "F.Mask"')
    add('\t\t\t\t(type "Top Solder Mask")')
    add(f"\t\t\t\t(thickness {fmt(MASK_THICKNESS_MM)})")
    add("\t\t\t)")
    add('\t\t\t(layer "F.Cu"')
    add('\t\t\t\t(type "copper")')
    add(f"\t\t\t\t(thickness {fmt(COPPER_THICKNESS_MM)})")
    add("\t\t\t)")
    add('\t\t\t(layer "dielectric 1"')
    add('\t\t\t\t(type "core")')
    add(f"\t\t\t\t(thickness {fmt(CORE_THICKNESS_MM)})")
    add('\t\t\t\t(material "FR4")')
    add("\t\t\t\t(epsilon_r 4.5)")
    add("\t\t\t\t(loss_tangent 0.02)")
    add("\t\t\t)")
    add('\t\t\t(layer "B.Cu"')
    add('\t\t\t\t(type "copper")')
    add(f"\t\t\t\t(thickness {fmt(COPPER_THICKNESS_MM)})")
    add("\t\t\t)")
    add('\t\t\t(layer "B.Mask"')
    add('\t\t\t\t(type "Bottom Solder Mask")')
    add(f"\t\t\t\t(thickness {fmt(MASK_THICKNESS_MM)})")
    add("\t\t\t)")
    add('\t\t\t(layer "B.Paste"')
    add('\t\t\t\t(type "Bottom Solder Paste")')
    add("\t\t\t)")
    add('\t\t\t(layer "B.SilkS"')
    add('\t\t\t\t(type "Bottom Silk Screen")')
    add("\t\t\t)")
    add('\t\t\t(copper_finish "ENIG")')
    add("\t\t\t(dielectric_constraints no)")
    add("\t\t)")
    add("\t\t(pad_to_mask_clearance 0)")
    add("\t\t(allow_soldermask_bridges_in_footprints no)")
    add("\t\t(aux_axis_origin 0 0)")
    add("\t)")

    add('\t(net 0 "")')
    for net in sorted(board.nets):
        add(f'\t(net {net} "{board.nets[net]}")')

    for contact in board.contacts:
        add(contact_footprint(contact, board.nets).rstrip("\n"))
    add(connector_footprint(board.fingers, board.nets).rstrip("\n"))

    for i, hole in enumerate(board.holes, start=1):
        centre = mv.px_to_mm(hole.cx, hole.cy)
        if not hole.is_round:
            size = OVAL_HOLE_MM
        elif hole.diameter < 5.0:
            size = (SMALL_HOLE_MM, SMALL_HOLE_MM)
        else:
            size = (MOUNT_HOLE_MM, MOUNT_HOLE_MM)
        add(hole_footprint(f"H{i}", centre, size).rstrip("\n"))

    for segment in outline_segments():
        key = f"edge:{segment.kind}:{segment.start}:{segment.end}"
        if segment.kind == "line":
            add("\t(gr_line")
            add(f"\t\t(start {xy(segment.start)})")
            add(f"\t\t(end {xy(segment.end)})")
        else:
            add("\t(gr_arc")
            add(f"\t\t(start {xy(segment.start)})")
            add(f"\t\t(mid {xy(segment.mid)})")
            add(f"\t\t(end {xy(segment.end)})")
        add("\t\t(stroke")
        add("\t\t\t(width 0.05)")
        add('\t\t\t(type default)')
        add("\t\t)")
        add('\t\t(layer "Edge.Cuts")')
        add(f'\t\t(uuid "{stable_uuid(key)}")')
        add("\t)")

    for layer_name, polylines in board.tracks.items():
        for pi, poly in enumerate(polylines):
            points = [mv.px_to_mm(x, y) for x, y in poly.points]
            for si in range(len(points) - 1):
                add("\t(segment")
                add(f"\t\t(start {xy(points[si])})")
                add(f"\t\t(end {xy(points[si + 1])})")
                add(f"\t\t(width {fmt(TRACK_WIDTH_MM)})")
                add(f'\t\t(layer "{layer_name}")')
                add(f"\t\t(net {poly.net})")
                add(f'\t\t(uuid "{stable_uuid(f"seg:{layer_name}:{pi}:{si}")}")')
                add("\t)")

    for i, (via, net) in enumerate(board.vias):
        centre = mv.px_to_mm(via.cx, via.cy)
        add("\t(via")
        add(f"\t\t(at {xy(centre)})")
        add(f"\t\t(size {fmt(VIA_DIAMETER_MM)})")
        add(f"\t\t(drill {fmt(VIA_DRILL_MM)})")
        add('\t\t(layers "F.Cu" "B.Cu")')
        add(f"\t\t(net {net})")
        add(f'\t\t(uuid "{stable_uuid(f"via:{i}")}")')
        add("\t)")

    add(")")
    return "\n".join(lines) + "\n"


def build_project(name: str, nets: dict[int, str]) -> str:
    project = {
        "board": {
            "3dviewports": [],
            "design_settings": {
                "defaults": {
                    "board_outline_line_width": 0.05,
                    "copper_line_width": TRACK_WIDTH_MM,
                    "copper_text_size_h": 1.5,
                    "copper_text_size_v": 1.5,
                    "copper_text_thickness": 0.3,
                    "other_line_width": 0.1,
                    "silk_line_width": 0.1,
                    "silk_text_size_h": 1.0,
                    "silk_text_size_v": 1.0,
                    "silk_text_thickness": 0.15,
                },
                "diff_pair_dimensions": [],
                "drc_exclusions": [],
                "rules": {
                    "min_copper_edge_clearance": 0.3,
                    "min_hole_to_hole": 0.25,
                    "min_through_hole_diameter": 0.3,
                    "min_track_width": TRACK_WIDTH_MM,
                    "min_via_annular_width": 0.15,
                    "min_via_diameter": VIA_DIAMETER_MM,
                },
                "track_widths": [0.0, TRACK_WIDTH_MM],
                "via_dimensions": [
                    {"diameter": 0.0, "drill": 0.0},
                    {"diameter": VIA_DIAMETER_MM, "drill": VIA_DRILL_MM},
                ],
            },
        },
        "boards": [],
        "cvpcb": {"equivalence_files": []},
        "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": f"{name}.kicad_pro", "version": 1},
        "net_settings": {
            "classes": [
                {
                    "bus_width": 12.0,
                    "clearance": CLEARANCE_MM,
                    "diff_pair_gap": 0.25,
                    "diff_pair_via_gap": 0.25,
                    "diff_pair_width": 0.2,
                    "line_style": 0,
                    "microvia_diameter": 0.3,
                    "microvia_drill": 0.1,
                    "name": "Default",
                    "pcb_color": "rgba(0, 0, 0, 0.000)",
                    "schematic_color": "rgba(0, 0, 0, 0.000)",
                    "track_width": TRACK_WIDTH_MM,
                    "via_diameter": VIA_DIAMETER_MM,
                    "via_drill": VIA_DRILL_MM,
                    "wire_width": 6.0,
                }
            ],
            "meta": {"version": 3},
            "net_colors": None,
            "netclass_assignments": None,
            "netclass_patterns": [],
        },
        "pcbnew": {
            "last_paths": {
                "gencad": "", "idf": "", "netlist": "", "plot": "",
                "pos_files": "", "specctra_dsn": "", "step": "", "svg": "", "vrml": "",
            },
            "page_layout_descr_file": "",
        },
        "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
        "sheets": [["00000000-0000-0000-0000-000000000000", "Root"]],
        "text_variables": {},
    }
    return json.dumps(project, indent=2) + "\n"


def build_schematic() -> str:
    return (
        "(kicad_sch\n"
        "\t(version 20231120)\n"
        '\t(generator "eeschema")\n'
        '\t(generator_version "8.0")\n'
        '\t(uuid "00000000-0000-0000-0000-000000000000")\n'
        '\t(paper "A4")\n'
        "\t(lib_symbols)\n"
        "\t(sheet_instances\n"
        "\t\t(path \"/\"\n"
        "\t\t\t(page \"1\")\n"
        "\t\t)\n"
        "\t)\n"
        ")\n"
    )


# --------------------------------------------------------------------------
def report(board: Board) -> None:
    print(f"vias              : {len(board.vias)}")
    print(f"mounting holes    : {len(board.holes)}")
    round_d = sorted(h.diameter for h in board.holes if h.is_round)
    print(f"  round diameters : {round_d[0]:.3f} .. {round_d[-1]:.3f} mm")
    print(f"contacts          : {len(board.contacts)} "
          f"({sum(1 for c in board.contacts if c.reference.startswith('SW'))} keys)")
    print(f"connector fingers : {len(board.fingers)}")
    for layer, polys in board.tracks.items():
        print(f"{layer:18s}: {len(polys)} tracks / {sum(len(p.points) - 1 for p in polys)} segments")
    print(f"nets              : {len(board.nets)}")
    unnamed = [c.reference for c in board.contacts if c.name.startswith("KEY")]
    if unnamed:
        print(f"unnamed contacts  : {', '.join(unnamed)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--report", action="store_true", help="only print measurements")
    args = parser.parse_args()

    print("Vectorising membrane artwork ...")
    board = extract(args.root)
    report(board)
    if args.report:
        return 0

    out_dir = args.root / "hardware" / "kicad" / "open-mitsumi"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "open-mitsumi.kicad_pcb").write_text(build_pcb(board), encoding="utf-8")
    (out_dir / "open-mitsumi.kicad_pro").write_text(build_project("open-mitsumi", board.nets), encoding="utf-8")
    (out_dir / "open-mitsumi.kicad_sch").write_text(build_schematic(), encoding="utf-8")
    print(f"Wrote {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
