#!/usr/bin/env python3
"""Derive the A1200 membrane matrix from the cleaned renderings.

Reads ``docs/a1200-keyboard-membrane/a1200 membrane pcb top.png`` and
``... bottom.png`` (same colour coding as the A500 renderings, the bottom view
drawn as seen from the back), works out which tail pad every key contact is
wired to, names every key by overlaying the contacts on the A500 board in
``hardware/kicad/open-mitsumi/``, and checks the result against
``A1200_TAIL_SIGNALS`` in ``amiga_keyboard.py``.

    python scripts/extract_a1200_matrix.py            # check, print the pin table
    python scripts/extract_a1200_matrix.py --keys     # also list every key

Exit status is non-zero if the artwork disagrees with the table.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from amiga_keyboard import A1200_TAIL_SIGNALS, A1200_TAIL_UNUSED, A500_KEY_NETS, A500_ONLY_CONTACTS
from kicad_sexpr import child, children, numbers, parse_sexpr

BOARD_RGB = np.array([25.0, 74.0, 25.0])
COPPER_RGB = np.array([51.0, 100.0, 51.0])
COPPER_RESIDUAL = 6.0
MM_PER_PX = 441.0 / 3125          # same renderer scale as the A500 artwork
TAIL_MAX_Y_PX = 60                # the tail pads sit at the very top
VIA_MAX_AREA_PX = 100
MATCH_TOLERANCE_MM = 1.0


def load(path: Path, mirror: bool):
    rgba = np.array(Image.open(path).convert("RGBA"))
    if mirror:
        rgba = rgba[:, ::-1].copy()
    rgb = rgba[..., :3].astype(np.float64)
    opaque = rgba[..., 3] >= 128
    pad = opaque & (rgb[..., 0] > rgb[..., 1])
    axis = COPPER_RGB - BOARD_RGB
    delta = rgb - BOARD_RGB
    t = (delta @ axis) / (axis @ axis)
    residual = np.linalg.norm(delta - t[..., None] * axis, axis=-1)
    copper = opaque & ~pad & (t >= 0.5) & (residual <= COPPER_RESIDUAL)
    contours, _ = cv2.findContours(opaque.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    silhouette = np.zeros(opaque.shape, np.uint8)
    cv2.drawContours(silhouette, [max(contours, key=cv2.contourArea)], -1, 1, -1)
    return opaque, pad, copper, silhouette.astype(bool)


class UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, a: int) -> int:
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = self.parent[a]
        return a

    def union(self, a: int, b: int) -> None:
        self.parent[self.find(a)] = self.find(b)


def extract(root: Path):
    doc = root / "docs" / "a1200-keyboard-membrane"
    f_opaque, f_pad, f_cu, f_sil = load(doc / "a1200 membrane pcb top.png", mirror=False)
    _, b_pad, b_cu, b_sil = load(doc / "a1200 membrane pcb bottom.png", mirror=True)
    iou = (f_sil & b_sil).sum() / (f_sil | b_sil).sum()

    nf, lf = cv2.connectedComponents((f_pad | f_cu).astype(np.uint8), connectivity=8)
    nb, lb = cv2.connectedComponents((b_pad | b_cu).astype(np.uint8), connectivity=8)
    uf = UnionFind(nf + nb)

    holes = ((~f_opaque) & f_sil).astype(np.uint8)
    nh, lh, stats, _ = cv2.connectedComponentsWithStats(holes, 8)
    kernel = np.ones((5, 5), np.uint8)
    vias = dangling = 0
    for i in range(1, nh):
        if stats[i][4] > VIA_MAX_AREA_PX:
            continue
        ring = cv2.dilate((lh == i).astype(np.uint8), kernel).astype(bool)
        ids = [int(x) for x in np.unique(lf[ring]) if x] + [nf + int(x) for x in np.unique(lb[ring]) if x]
        vias += 1
        if len(ids) < 2:
            dangling += 1
        for x in ids[1:]:
            uf.union(ids[0], x)

    npad, lp, pstats, centroids = cv2.connectedComponentsWithStats(f_pad.astype(np.uint8), 8)
    pads = []
    for i in range(1, npad):
        label = int(np.bincount(lf[lp == i].ravel()).argmax())
        pads.append({"c": tuple(centroids[i]), "area": int(pstats[i][4]), "net": uf.find(label)})
    return iou, vias, dangling, pads


def number_tail(tail: list[dict]) -> dict[int, dict]:
    """Odd pins along the tail edge, even pins on the inner row, pin 1 left."""
    edge_y = min(p["c"][1] for p in tail)
    outer = sorted((p for p in tail if p["c"][1] - edge_y < 9), key=lambda p: p["c"][0])
    inner = sorted((p for p in tail if p["c"][1] - edge_y >= 9), key=lambda p: p["c"][0])
    pins = {2 * i + 1: p for i, p in enumerate(outer)}
    pins.update({2 * i + 2: p for i, p in enumerate(inner)})
    return pins


def pair_contacts(pads: list[dict]) -> list[tuple[dict, dict]]:
    pairs = []
    for i, a in enumerate(pads):
        j = min((j for j in range(len(pads)) if j != i), key=lambda j: math.dist(a["c"], pads[j]["c"]))
        k = min((k for k in range(len(pads)) if k != j), key=lambda k: math.dist(pads[j]["c"], pads[k]["c"]))
        if k == i and i < j:
            pairs.append((a, pads[j]))
    return pairs


def a500_key_centres(root: Path) -> dict[str, tuple[float, float]]:
    pcb = parse_sexpr((root / "hardware" / "kicad" / "open-mitsumi" / "open-mitsumi.kicad_pcb").read_text(encoding="utf-8"))
    centres = {}
    for fp in children(pcb, "footprint"):
        if fp[1].startswith("OpenMitsumi:MembraneContact_"):
            value = next(p[2] for p in children(fp, "property") if p[1] == "Value")
            centres[value] = tuple(numbers(child(fp, "at"))[:2])
    return centres


def register(points: np.ndarray, targets: np.ndarray) -> tuple[float, float]:
    """Translation that lays the A1200 key centres onto the A500 ones."""
    best = (-1, 0.0, 0.0)
    for dx in np.arange(-40.0, 40.0, 1.0):
        for dy in np.arange(-40.0, 40.0, 1.0):
            d = np.sqrt((((points + [dx, dy])[:, None] - targets[None]) ** 2).sum(-1)).min(1)
            score = int((d < 3.0).sum())
            if score > best[0]:
                best = (score, dx, dy)
    shift = np.array(best[1:])
    for _ in range(10):
        d = np.sqrt((((points + shift)[:, None] - targets[None]) ** 2).sum(-1))
        shift = shift + (targets[d.argmin(1)] - (points + shift)).mean(0)
    return float(shift[0]), float(shift[1])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--keys", action="store_true", help="list every key and its tail pins")
    args = parser.parse_args()

    failures: list[str] = []

    def check(ok: bool, message: str) -> None:
        print(f"  [{'ok  ' if ok else 'FAIL'}] {message}")
        if not ok:
            failures.append(message)

    iou, vias, dangling, pads = extract(args.root)
    tail = [p for p in pads if p["c"][1] < TAIL_MAX_Y_PX]
    contacts = [p for p in pads if p["c"][1] >= TAIL_MAX_Y_PX]
    pins = number_tail(tail)
    pairs = pair_contacts(contacts)
    centres = a500_key_centres(args.root)
    key_names = list(centres)
    key_xy = np.array([centres[n] for n in key_names])
    mid = np.array([[(a["c"][0] + b["c"][0]) / 2 * MM_PER_PX, (a["c"][1] + b["c"][1]) / 2 * MM_PER_PX] for a, b in pairs])
    shift = register(mid, key_xy)
    dist = np.sqrt((((mid + shift)[:, None] - key_xy[None]) ** 2).sum(-1))
    names = [key_names[i] for i in dist.argmin(1)]
    errors = list(dist.min(1))

    print("artwork")
    check(iou > 0.999, f"front and mirrored back silhouettes agree (IoU {iou:.5f})")
    check(dangling == 0, f"all {vias} vias land on copper on both sides")
    check(len(pins) == 34, f"34 tail pads ({len(pins)} found)")
    check(len(pairs) * 2 == len(contacts), f"{len(contacts)} contact pads pair up into {len(pairs)} contacts")

    print("key names (overlay on the A500 board)")
    check(max(errors) < MATCH_TOLERANCE_MM,
          f"every contact is within {MATCH_TOLERANCE_MM} mm of an A500 key "
          f"(worst {max(errors):.2f} mm, shift {shift[0]:+.2f} / {shift[1]:+.2f} mm)")
    check(len(set(names)) == len(names), "no two contacts map to the same A500 key")
    missing = sorted(set(A500_KEY_NETS) - set(names))
    check(missing == sorted(A500_ONLY_CONTACTS), f"A500 contacts absent on the A1200: {', '.join(missing)}")

    # The two contacts of a key are often swapped between the A500 and the
    # A1200 artwork, so signals are named per copper net, not per pad: a net
    # is the one signal that all keys wired to it share in the A500 matrix.
    candidates: dict[int, list[set[str]]] = defaultdict(list)
    for (a, b), name in zip(pairs, names):
        for pad in (a, b):
            candidates[pad["net"]].append(set(A500_KEY_NETS[name]))
    common = {net: set.intersection(*sets) for net, sets in candidates.items()}
    signal = {net: next(iter(s)) for net, s in common.items() if len(s) == 1}
    # A net with one key is ambiguous on its own: it is whichever of the key's
    # two signals the partner contact's net does not carry (GND for a
    # modifier, the X7 column for KP8).
    for (a, b), name in zip(pairs, names):
        for pad, partner in ((a, b), (b, a)):
            if pad["net"] not in signal and partner["net"] in signal:
                rest = set(A500_KEY_NETS[name]) - {signal[partner["net"]]}
                if len(rest) == 1:
                    signal[pad["net"]] = next(iter(rest))
    unresolved = {net for net in candidates if net not in signal}
    led = next(((a, b) for (a, b), name in zip(pairs, names) if name == "CAPSLOCK_LED"), None)
    check(led is not None and unresolved == {led[0]["net"], led[1]["net"]},
          "every net is named except the two LED contacts")
    by_pin = {n: p["net"] for n, p in pins.items()}
    pin_of = {net: n for n, net in by_pin.items()}

    print("tail pinout")
    derived = {pin: signal.get(net) for pin, net in by_pin.items()}
    for pin in A1200_TAIL_UNUSED:
        check(by_pin[pin] not in candidates, f"pin {pin} carries no key")
    led_pins = {n for n, sig in A1200_TAIL_SIGNALS.items() if sig in ("VCC", "LED")}
    check(led is not None and {pin_of.get(led[0]["net"]), pin_of.get(led[1]["net"])} == led_pins,
          f"the LED contacts are pins {' and '.join(map(str, sorted(led_pins)))} "
          "(polarity is not visible in the artwork: the table follows the A500 tail order)")
    mismatched = [pin for pin, sig in A1200_TAIL_SIGNALS.items()
                  if pin not in led_pins and derived.get(pin) != sig]
    check(not mismatched, "the other pins 4-34 match A1200_TAIL_SIGNALS, the A500 tail order shifted by 3"
          + (f" (differ: {', '.join(f'{p}={derived.get(p)}' for p in mismatched)})" if mismatched else ""))
    for pin in led_pins:
        derived[pin] = A1200_TAIL_SIGNALS[pin] + " (LED pair, by tail order)"

    # Copper islands that carry keys but never reach the tail are breaks in
    # the rendering; name them so they are not silently lost.
    orphans = {net: sig for net, sig in signal.items() if net not in by_pin.values()}
    for net, sig in orphans.items():
        keys = sorted(name for (a, b), name in zip(pairs, names) if net in (a["net"], b["net"]))
        print(f"  [note] {sig}: {len(keys)} keys on a copper island not drawn to the tail ({', '.join(keys)})")

    print()
    print("pin  signal")
    for pin in sorted(pins):
        print(f"{pin:3d}  {derived.get(pin) or 'n/c'}")
    if args.keys:
        print()
        for (a, b), name, err in sorted(zip(pairs, names, errors), key=lambda t: t[1]):
            nets = sorted(filter(None, (signal.get(a["net"]), signal.get(b["net"]))))
            print(f"{name:12s} {' '.join(nets):10s} {err:.2f} mm")

    print()
    print("all checks passed" if not failures else f"{len(failures)} check(s) FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
