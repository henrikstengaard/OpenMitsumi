#!/usr/bin/env python3
"""Sanity check the generated ``open-mitsumi`` KiCad board.

Parses ``open-mitsumi.kicad_pcb`` back in and verifies the things that matter
for a membrane clone:

    * S-expression nesting is balanced and every net reference is declared
    * board envelope is 441.0 x 134.9 mm and every feature sits inside it
    * one uniform track width, one uniform contact pad size
    * the two pads of a key are on different nets, connector pins are unique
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
    for e in children(pcb, "gr_line") + children(pcb, "gr_arc"):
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
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, scale, max(1, int(size_px / 6)))
    pad = 4
    tile = np.zeros((th + 2 * pad, tw + 2 * pad, 3), np.uint8)
    cv2.putText(tile, text, (pad, th + pad - 1), cv2.FONT_HERSHEY_DUPLEX, scale, colour,
                max(1, int(size_px / 6)), cv2.LINE_AA)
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


def render_preview(pcb_path: Path, segments, vias, footprints, edges, scale: float = 6.0):
    try:
        import cv2
    except ImportError:
        print("  (opencv not available, skipping preview render)")
        return
    w, h = int(441.0 * scale) + 40, int(134.9 * scale) + 40
    img = np.full((h, w, 3), 12, np.uint8)

    def pt(p):
        return int(round(p[0] * scale)) + 20, int(round(p[1] * scale)) + 20

    colours = {"F.Cu": (60, 60, 200), "B.Cu": (60, 170, 60)}
    for s in segments:
        cv2.line(img, pt(s["start"]), pt(s["end"]), colours[s["layer"]],
                 max(1, int(round(s["width"] * scale))), cv2.LINE_AA)
    for f in footprints:
        for p in f["pads"]:
            if p["type"] == "np_thru_hole":
                cv2.ellipse(img, pt(p["at"]),
                            (int(p["size"][0] * scale / 2), int(p["size"][1] * scale / 2)),
                            0, 0, 360, (20, 20, 20), -1, cv2.LINE_AA)
                cv2.ellipse(img, pt(p["at"]),
                            (int(p["size"][0] * scale / 2), int(p["size"][1] * scale / 2)),
                            0, 0, 360, (120, 120, 120), 1, cv2.LINE_AA)
            else:
                box = cv2.boxPoints(((p["at"][0] * scale + 20, p["at"][1] * scale + 20),
                                     (p["size"][0] * scale, p["size"][1] * scale),
                                     -p["angle"]))
                cv2.fillPoly(img, [np.int32(box)], (60, 170, 220), cv2.LINE_AA)
    for v in vias:
        cv2.circle(img, pt(v["at"]), max(1, int(v["size"] * scale / 2)), (170, 170, 190), -1, cv2.LINE_AA)
        cv2.circle(img, pt(v["at"]), max(1, int(v["drill"] * scale / 2)), (20, 20, 20), -1, cv2.LINE_AA)
    for f in footprints:
        for t in f["texts"]:
            if t["layer"] != "F.SilkS":
                continue
            draw_rotated_text(img, t["text"], pt(t["at"]), t["angle"],
                              t["size"] * scale, (245, 245, 245))
    for e in edges:
        if e["kind"] == "gr_line":
            cv2.line(img, pt(e["start"]), pt(e["end"]), (255, 255, 255), 2, cv2.LINE_AA)
        else:
            prev = e["start"]
            for k in range(1, 13):
                t = k / 12
                a, b, c = e["start"], e["mid"], e["end"]
                p = ((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * b[0] + t ** 2 * c[0],
                     (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * b[1] + t ** 2 * c[1])
                cv2.line(img, pt(prev), pt(p), (255, 255, 255), 2, cv2.LINE_AA)
                prev = p
    out = pcb_path.with_name("open-mitsumi-preview.png")
    cv2.imwrite(str(out), img)
    print(f"  preview written to {out}")


# --------------------------------------------------------------------------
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
        render_preview(pcb_path, segments, vias, footprints, edges)

    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) FAILED")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
