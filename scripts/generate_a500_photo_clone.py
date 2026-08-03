#!/usr/bin/env python3
"""Generate an image-derived KiCad clone of the A500 replacement membrane.

The two source PNG files are orthographic PCB renders.  This script extracts
their board outline, contacts, connector fingers, top tracks, bottom jumpers,
vias, and holes.  Geometry hidden by the renders cannot be recovered.

Dependencies:
    pip install numpy opencv-python
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

import cv2
import numpy as np


BOARD_WIDTH_MM = 441.0
BOARD_HEIGHT_MM = 134.9
BOARD_THICKNESS_MM = 0.6
ORIGIN_MM = 10.0
F_TRACK_WIDTH_MM = 0.35
B_TRACK_WIDTH_MM = 2.40
VIA_SIZE_MM = 0.90
VIA_DRILL_MM = 0.35


@dataclass(frozen=True)
class Component:
    label: int
    x: int
    y: int
    width: int
    height: int
    area: int
    cx: float
    cy: float


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    source_dir = root / "docs" / "a500-replacement-membrane"
    default_output = (
        root
        / "hardware"
        / "kicad"
        / "a500-replacement-membrane-photo-clone"
        / "a500-replacement-membrane-photo-clone.kicad_pcb"
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--front",
        type=Path,
        default=source_dir / "a500-replacement-membrane-front.png",
    )
    parser.add_argument(
        "--back",
        type=Path,
        default=source_dir / "a500-replacement-membrane-back.png",
    )
    parser.add_argument("-o", "--output", type=Path, default=default_output)
    return parser.parse_args()


def load_image(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(path)
    return image


def components(mask: np.ndarray) -> list[Component]:
    count, _, stats, centroids = cv2.connectedComponentsWithStats(
        mask.astype(np.uint8), 8
    )
    result = []
    for label in range(1, count):
        x, y, width, height, area = (int(value) for value in stats[label])
        cx, cy = (float(value) for value in centroids[label])
        result.append(Component(label, x, y, width, height, area, cx, cy))
    return result


def transform(point: Sequence[float], image_shape: Sequence[int]) -> tuple[float, float]:
    height, width = image_shape[:2]
    x = ORIGIN_MM + float(point[0]) * BOARD_WIDTH_MM / (width - 1)
    y = ORIGIN_MM + float(point[1]) * BOARD_HEIGHT_MM / (height - 1)
    return x, y


def transform_relative(
    point: Sequence[float], origin: Sequence[float], image_shape: Sequence[int]
) -> tuple[float, float]:
    height, width = image_shape[:2]
    return (
        (float(point[0]) - float(origin[0])) * BOARD_WIDTH_MM / (width - 1),
        (float(point[1]) - float(origin[1])) * BOARD_HEIGHT_MM / (height - 1),
    )


def fmt(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def front_track_mask(image: np.ndarray) -> np.ndarray:
    blue, green, red = cv2.split(image)
    delta = green.astype(np.int16) - red.astype(np.int16)
    red_blue_delta = np.abs(red.astype(np.int16) - blue.astype(np.int16))
    raw = (
        (red >= 42)
        & (red <= 65)
        & (delta >= 44)
        & (delta <= 52)
        & (red_blue_delta <= 2)
    ).astype(np.uint8)

    count, labels, stats, _ = cv2.connectedComponentsWithStats(raw, 8)
    cleaned = np.zeros_like(raw)
    image_height, image_width = raw.shape
    for label in range(1, count):
        x, y, width, height, area = (int(value) for value in stats[label])
        if area < 6:
            continue
        if width > image_width * 0.8 or height > image_height * 0.8:
            continue
        # The only trace-coloured artwork is the small maker mark at top left.
        if x < 500 and y < 75 and width < 150 and height < 60:
            continue
        cleaned[labels == label] = 1
    return cleaned


def back_track_mask(image: np.ndarray) -> np.ndarray:
    raw = np.all(image == 255, axis=2).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(raw, 8)
    cleaned = np.zeros_like(raw)
    for label in range(1, count):
        if int(stats[label, cv2.CC_STAT_AREA]) >= 500:
            cleaned[labels == label] = 1
    return cleaned


def morphological_skeleton(mask: np.ndarray) -> np.ndarray:
    current = (mask.astype(np.uint8) * 255).copy()
    skeleton = np.zeros_like(current)
    element = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    while cv2.countNonZero(current):
        eroded = cv2.erode(current, element)
        opened = cv2.dilate(eroded, element)
        skeleton = cv2.bitwise_or(skeleton, cv2.subtract(current, opened))
        current = eroded
    return skeleton > 0


def pixel_neighbours(
    point: tuple[int, int], pixels: set[tuple[int, int]]
) -> list[tuple[int, int]]:
    x, y = point
    neighbours = []
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        candidate = (x + dx, y + dy)
        if candidate in pixels:
            neighbours.append(candidate)
    for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        candidate = (x + dx, y + dy)
        if candidate not in pixels:
            continue
        # Avoid diagonal shortcuts across a one-pixel orthogonal corner.
        if (x + dx, y) in pixels or (x, y + dy) in pixels:
            continue
        neighbours.append(candidate)
    return neighbours


def edge_key(
    first: tuple[int, int], second: tuple[int, int]
) -> tuple[tuple[int, int], tuple[int, int]]:
    return (first, second) if first <= second else (second, first)


def trace_path(
    start: tuple[int, int],
    neighbour: tuple[int, int],
    adjacency: dict[tuple[int, int], list[tuple[int, int]]],
    visited: set[tuple[tuple[int, int], tuple[int, int]]],
) -> list[tuple[int, int]]:
    path = [start, neighbour]
    visited.add(edge_key(start, neighbour))
    previous, current = start, neighbour
    while len(adjacency[current]) == 2:
        following = (
            adjacency[current][0]
            if adjacency[current][1] == previous
            else adjacency[current][1]
        )
        edge = edge_key(current, following)
        if edge in visited:
            break
        path.append(following)
        visited.add(edge)
        previous, current = current, following
    return path


def skeleton_polylines(mask: np.ndarray) -> list[list[tuple[float, float]]]:
    skeleton = morphological_skeleton(mask)
    ys, xs = np.nonzero(skeleton)
    pixels = {(int(x), int(y)) for x, y in zip(xs, ys)}
    adjacency = {point: pixel_neighbours(point, pixels) for point in pixels}
    visited: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    paths: list[list[tuple[int, int]]] = []

    for point, neighbours in adjacency.items():
        if len(neighbours) == 2:
            continue
        for neighbour in neighbours:
            if edge_key(point, neighbour) not in visited:
                paths.append(trace_path(point, neighbour, adjacency, visited))

    # Components that are pure loops have no non-degree-two starting node.
    for point, neighbours in adjacency.items():
        for neighbour in neighbours:
            if edge_key(point, neighbour) not in visited:
                paths.append(trace_path(point, neighbour, adjacency, visited))

    simplified = []
    for path in paths:
        if len(path) < 3:
            continue
        points = np.asarray(path, dtype=np.float32).reshape((-1, 1, 2))
        approximation = cv2.approxPolyDP(points, 0.65, False).reshape((-1, 2))
        if len(approximation) < 2:
            continue
        length = sum(
            math.dist(approximation[index - 1], approximation[index])
            for index in range(1, len(approximation))
        )
        if length < 1.5:
            continue
        simplified.append([(float(x), float(y)) for x, y in approximation])
    return simplified


def board_outline(image: np.ndarray) -> list[tuple[float, float]]:
    occupied = (np.max(image, axis=2) > 10).astype(np.uint8) * 255
    contours, _ = cv2.findContours(
        occupied, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    contour = max(contours, key=cv2.contourArea)
    approximation = cv2.approxPolyDP(contour, 3.0, True).reshape((-1, 2))
    return [(float(x), float(y)) for x, y in approximation]


def gold_masks(image: np.ndarray) -> tuple[np.ndarray, list[Component]]:
    blue, green, red = cv2.split(image)
    mask = (
        (red > 150)
        & (green > 100)
        & (green < 190)
        & (blue < 100)
    ).astype(np.uint8)
    return mask, components(mask)


def contact_components(gold_components: Iterable[Component]) -> list[Component]:
    result = [
        item
        for item in gold_components
        if 450 <= item.area <= 700
        and 26 <= item.width <= 36
        and 26 <= item.height <= 36
    ]
    if len(result) != 198:
        raise ValueError(f"Expected 198 contact pads, found {len(result)}")
    return result


def connector_components(gold_components: Iterable[Component]) -> list[Component]:
    result = sorted(
        (
            item
            for item in gold_components
            if item.x > 2000
            and item.y < 250
            and 100 <= item.area <= 200
            and 4 <= item.width <= 6
            and 27 <= item.height <= 31
        ),
        key=lambda item: item.cx,
    )
    if len(result) != 31:
        raise ValueError(f"Expected 31 connector fingers, found {len(result)}")
    return result


def pair_contacts(items: Sequence[Component]) -> list[tuple[Component, Component]]:
    distances = sorted(
        (
            math.hypot(first.cx - second.cx, first.cy - second.cy),
            first_index,
            second_index,
        )
        for first_index, first in enumerate(items)
        for second_index, second in enumerate(items[first_index + 1 :], first_index + 1)
    )
    used: set[int] = set()
    pairs = []
    for distance, first_index, second_index in distances:
        if distance > 70:
            break
        if first_index in used or second_index in used:
            continue
        used.update((first_index, second_index))
        pairs.append((items[first_index], items[second_index]))

    # The Amiga's tall return key has contacts about 20 mm apart.
    unmatched = [index for index in range(len(items)) if index not in used]
    if len(unmatched) == 2:
        pairs.append((items[unmatched[0]], items[unmatched[1]]))
    if len(pairs) != 99:
        raise ValueError(f"Expected 99 contact pairs, found {len(pairs)}")
    return pairs


def hole_components(image: np.ndarray) -> list[Component]:
    black = np.all(image < 5, axis=2).astype(np.uint8)
    result = [
        item
        for item in components(black)
        if 200 <= item.area <= 3000 and item.width >= 15 and item.height >= 15
    ]
    if len(result) != 31:
        raise ValueError(f"Expected 31 mechanical holes, found {len(result)}")
    return sorted(result, key=lambda item: (item.cy, item.cx))


def via_centres(
    front: np.ndarray, front_mask: np.ndarray, back_mask: np.ndarray
) -> list[tuple[float, float]]:
    black = np.all(front < 10, axis=2).astype(np.uint8)
    near_front = cv2.dilate(front_mask, np.ones((9, 9), np.uint8)) > 0
    near_back = cv2.dilate(back_mask, np.ones((25, 25), np.uint8)) > 0
    candidates = []
    for item in components(black):
        if not (1 <= item.area <= 120 and item.width <= 12 and item.height <= 12):
            continue
        # The connector tongue contains a regular raster hatch in the render,
        # not drilled vias. Its bounds follow the extracted tongue outline.
        if 2050 <= item.cx <= 2370 and 175 <= item.cy <= 250:
            continue
        x = min(max(int(round(item.cx)), 0), black.shape[1] - 1)
        y = min(max(int(round(item.cy)), 0), black.shape[0] - 1)
        if near_front[y, x] or near_back[y, x]:
            candidates.append((item.cx, item.cy))

    # Collapse antialias fragments belonging to one drill mark.
    merged: list[tuple[float, float]] = []
    for candidate in sorted(candidates, key=lambda point: (point[1], point[0])):
        if all(math.dist(candidate, existing) > 5 for existing in merged):
            merged.append(candidate)
    return merged


def emit_header() -> list[str]:
    return [
        '(kicad_pcb (version 20240108) (generator "OpenMitsumi image extractor")',
        "  (general",
        f"    (thickness {fmt(BOARD_THICKNESS_MM)})",
        "  )",
        '  (paper "A2")',
        "  (layers",
        '    (0 "F.Cu" signal)',
        '    (31 "B.Cu" signal)',
        '    (36 "B.SilkS" user "b.silkscreen")',
        '    (37 "F.SilkS" user "f.silkscreen")',
        '    (38 "B.Mask" user)',
        '    (39 "F.Mask" user)',
        '    (40 "Dwgs.User" user "user.drawings")',
        '    (41 "Cmts.User" user "user.comments")',
        '    (42 "Eco1.User" user "user.eco1")',
        '    (43 "Eco2.User" user "user.eco2")',
        '    (44 "Edge.Cuts" user)',
        '    (45 "Margin" user)',
        '    (46 "B.CrtYd" user "b.courtyard")',
        '    (47 "F.CrtYd" user "f.courtyard")',
        '    (48 "B.Fab" user)',
        '    (49 "F.Fab" user)',
        "  )",
        "  (setup",
        "    (pad_to_mask_clearance 0)",
        "  )",
    ]


def emit_outline(
    lines: list[str], outline: Sequence[Sequence[float]], image_shape: Sequence[int]
) -> None:
    transformed = [transform(point, image_shape) for point in outline]
    for index, first in enumerate(transformed):
        second = transformed[(index + 1) % len(transformed)]
        lines.append(
            "  (gr_line"
            f" (start {fmt(first[0])} {fmt(first[1])})"
            f" (end {fmt(second[0])} {fmt(second[1])})"
            ' (stroke (width 0.15) (type solid)) (layer "Edge.Cuts"))'
        )


def emit_track_paths(
    lines: list[str],
    paths: Iterable[Sequence[Sequence[float]]],
    image_shape: Sequence[int],
    layer: str,
    width: float,
    expose_mask: bool = False,
) -> int:
    count = 0
    mask_layer = "B.Mask" if layer == "B.Cu" else "F.Mask"
    for path in paths:
        transformed = [transform(point, image_shape) for point in path]
        for start, end in zip(transformed, transformed[1:]):
            if math.dist(start, end) < 0.08:
                continue
            lines.append(
                "  (segment"
                f" (start {fmt(start[0])} {fmt(start[1])})"
                f" (end {fmt(end[0])} {fmt(end[1])})"
                f" (width {fmt(width)}) (layer \"{layer}\") (net 0))"
            )
            if expose_mask:
                lines.append(
                    "  (gr_line"
                    f" (start {fmt(start[0])} {fmt(start[1])})"
                    f" (end {fmt(end[0])} {fmt(end[1])})"
                    f" (stroke (width {fmt(width)}) (type solid))"
                    f' (layer "{mask_layer}"))'
                )
            count += 1
    return count


def emit_contacts(
    lines: list[str],
    pairs: Sequence[tuple[Component, Component]],
    image_shape: Sequence[int],
) -> None:
    height, width = image_shape[:2]
    scale = (BOARD_WIDTH_MM / (width - 1) + BOARD_HEIGHT_MM / (height - 1)) / 2
    led_pixel = (
        27.0 * (width - 1) / BOARD_WIDTH_MM,
        (BOARD_HEIGHT_MM - 62.5) * (height - 1) / BOARD_HEIGHT_MM,
    )
    ordered = sorted(
        pairs,
        key=lambda pair: (
            (pair[0].cy + pair[1].cy) / 2,
            (pair[0].cx + pair[1].cx) / 2,
        ),
    )
    led_pair = min(
        ordered,
        key=lambda pair: math.dist(
            ((pair[0].cx + pair[1].cx) / 2, (pair[0].cy + pair[1].cy) / 2),
            led_pixel,
        ),
    )
    key_number = 1
    for pair in ordered:
        centre = (
            (pair[0].cx + pair[1].cx) / 2,
            (pair[0].cy + pair[1].cy) / 2,
        )
        board_centre = transform(centre, image_shape)
        reference = "LED1" if pair == led_pair else f"K{key_number:03d}"
        if pair != led_pair:
            key_number += 1
        lines.extend(
            [
                '  (footprint "OpenMitsumi:A500_Contact_Pair"',
                '    (layer "F.Cu")',
                f"    (at {fmt(board_centre[0])} {fmt(board_centre[1])})",
                "    (attr board_only exclude_from_pos_files exclude_from_bom)",
                f'    (fp_text reference "{reference}" (at 0 -4) (layer "F.SilkS") hide',
                "      (effects (font (size 1 1) (thickness 0.15)))",
                "    )",
                '    (fp_text value "A500 contact" (at 0 4) (layer "F.Fab") hide',
                "      (effects (font (size 1 1) (thickness 0.15)))",
                "    )",
            ]
        )
        for pad_number, item in enumerate(pair, 1):
            relative = transform_relative((item.cx, item.cy), centre, image_shape)
            side = (item.width + item.height) / 2 * scale / math.sqrt(2)
            lines.append(
                f'    (pad "{pad_number}" smd rect'
                f" (at {fmt(relative[0])} {fmt(relative[1])} 45)"
                f" (size {fmt(side)} {fmt(side)})"
                ' (layers "F.Cu" "F.Mask"))'
            )
        lines.append("  )")


def emit_connector(
    lines: list[str], fingers: Sequence[Component], image_shape: Sequence[int]
) -> None:
    centre = (
        sum(item.cx for item in fingers) / len(fingers),
        sum(item.cy for item in fingers) / len(fingers),
    )
    board_centre = transform(centre, image_shape)
    height, width = image_shape[:2]
    x_scale = BOARD_WIDTH_MM / (width - 1)
    y_scale = BOARD_HEIGHT_MM / (height - 1)
    pad_width = float(np.median([item.width for item in fingers])) * x_scale
    pad_height = float(np.median([item.height for item in fingers])) * y_scale
    lines.extend(
        [
            '  (footprint "OpenMitsumi:A500_31_pin_tail"',
            '    (layer "F.Cu")',
            f"    (at {fmt(board_centre[0])} {fmt(board_centre[1])})",
            "    (attr board_only exclude_from_pos_files exclude_from_bom)",
            '    (fp_text reference "J1" (at 0 -4) (layer "F.SilkS") hide',
            "      (effects (font (size 1 1) (thickness 0.15)))",
            "    )",
            '    (fp_text value "A500 keyboard connector" (at 0 4) (layer "F.Fab") hide',
            "      (effects (font (size 1 1) (thickness 0.15)))",
            "    )",
        ]
    )
    for number, item in enumerate(fingers, 1):
        relative = transform_relative((item.cx, item.cy), centre, image_shape)
        lines.append(
            f'    (pad "{number}" connect rect'
            f" (at {fmt(relative[0])} {fmt(relative[1])})"
            f" (size {fmt(pad_width)} {fmt(pad_height)})"
            ' (layers "F.Cu" "F.Mask"))'
        )
    lines.append("  )")


def emit_holes(
    lines: list[str], holes: Sequence[Component], image_shape: Sequence[int]
) -> None:
    for number, item in enumerate(holes, 1):
        centre = transform((item.cx, item.cy), image_shape)
        reference = f"H{number:02d}"
        lines.extend(
            [
                '  (footprint "OpenMitsumi:A500_Mechanical_Hole"',
                '    (layer "F.Cu")',
                f"    (at {fmt(centre[0])} {fmt(centre[1])})",
                "    (attr board_only exclude_from_pos_files exclude_from_bom)",
                f'    (fp_text reference "{reference}" (at 0 -4) (layer "F.SilkS") hide',
                "      (effects (font (size 1 1) (thickness 0.15)))",
                "    )",
                '    (fp_text value "Mechanical hole" (at 0 4) (layer "F.Fab") hide',
                "      (effects (font (size 1 1) (thickness 0.15)))",
                "    )",
            ]
        )
        if item.width < 30 and item.height < 30:
            lines.append(
                '    (pad "1" thru_hole circle (at 0 0) (size 5 5)'
                ' (drill 3) (layers "*.Cu" "*.Mask"))'
            )
        elif max(item.width, item.height) / min(item.width, item.height) > 1.15:
            rotation = 90 if item.height > item.width else 0
            lines.append(
                f'    (pad "" np_thru_hole oval (at 0 0 {rotation}) (size 8 6)'
                ' (drill oval 8 6) (layers "*.Cu" "*.Mask"))'
            )
        else:
            lines.append(
                '    (pad "" np_thru_hole circle (at 0 0) (size 6 6)'
                ' (drill 6) (layers "*.Cu" "*.Mask"))'
            )
        lines.append("  )")


def emit_vias(
    lines: list[str], centres: Iterable[Sequence[float]], image_shape: Sequence[int]
) -> None:
    for centre in centres:
        x, y = transform(centre, image_shape)
        lines.append(
            f"  (via (at {fmt(x)} {fmt(y)}) (size {fmt(VIA_SIZE_MM)})"
            f" (drill {fmt(VIA_DRILL_MM)}) (layers \"F.Cu\" \"B.Cu\") (net 0))"
        )


def emit_documentation(lines: list[str]) -> None:
    lines.extend(
        [
            '  (gr_text "IMAGE-DERIVED REFERENCE - VERIFY BEFORE FABRICATION"',
            f"    (at {fmt(ORIGIN_MM + 220.5)} {fmt(ORIGIN_MM + 130.5)})",
            '    (layer "Cmts.User")',
            "    (effects (font (size 2 2) (thickness 0.3)))",
            "  )",
        ]
    )


def validate_kicad_text(
    text: str,
    expected_front_segments: int,
    expected_back_segments: int,
    expected_vias: int,
) -> None:
    depth = 0
    minimum_depth = 0
    quoted = False
    escaped = False
    for character in text:
        if quoted:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                quoted = False
        elif character == '"':
            quoted = True
        elif character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            minimum_depth = min(minimum_depth, depth)
    if quoted or depth != 0 or minimum_depth != 0:
        raise ValueError(
            "Generated KiCad S-expression is unbalanced: "
            f"depth={depth}, minimum={minimum_depth}, quoted={quoted}"
        )

    counts = {
        "footprints": text.count("\n  (footprint "),
        "front segments": text.count('(layer "F.Cu") (net 0))'),
        "back segments": text.count('(layer "B.Cu") (net 0))'),
        "vias": text.count("\n  (via "),
        "edge lines": text.count('(layer "Edge.Cuts"))'),
        "back mask lines": text.count('(layer "B.Mask"))'),
    }
    expected = {
        "footprints": 131,
        "front segments": expected_front_segments,
        "back segments": expected_back_segments,
        "vias": expected_vias,
        "edge lines": 20,
        "back mask lines": expected_back_segments,
    }
    if counts != expected:
        raise ValueError(f"Generated object counts differ: {counts} != {expected}")


def generate(front_path: Path, back_path: Path, output: Path) -> None:
    front = load_image(front_path)
    back = load_image(back_path)
    if front.shape != back.shape:
        raise ValueError(f"Image dimensions differ: {front.shape} != {back.shape}")

    front_mask = front_track_mask(front)
    back_mask = back_track_mask(back)
    front_paths = skeleton_polylines(front_mask)
    back_paths = skeleton_polylines(back_mask)
    _, gold_items = gold_masks(front)
    contacts = contact_components(gold_items)
    fingers = connector_components(gold_items)
    pairs = pair_contacts(contacts)
    holes = hole_components(front)
    vias = via_centres(front, front_mask, back_mask)

    lines = emit_header()
    emit_outline(lines, board_outline(front), front.shape)
    emit_contacts(lines, pairs, front.shape)
    emit_connector(lines, fingers, front.shape)
    emit_holes(lines, holes, front.shape)
    front_segment_count = emit_track_paths(
        lines, front_paths, front.shape, "F.Cu", F_TRACK_WIDTH_MM
    )
    back_segment_count = emit_track_paths(
        lines,
        back_paths,
        front.shape,
        "B.Cu",
        B_TRACK_WIDTH_MM,
        expose_mask=True,
    )
    emit_vias(lines, vias, front.shape)
    emit_documentation(lines)
    lines.append(")")

    text = "\n".join(lines) + "\n"
    validate_kicad_text(text, front_segment_count, back_segment_count, len(vias))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {output}")
    print(f"  board: {BOARD_WIDTH_MM} x {BOARD_HEIGHT_MM} x {BOARD_THICKNESS_MM} mm")
    print(f"  contacts: {len(contacts)} ({len(pairs)} pairs)")
    print(f"  connector fingers: {len(fingers)}")
    print(f"  holes: {len(holes)}")
    print(f"  front track segments: {front_segment_count}")
    print(f"  back track segments: {back_segment_count}")
    print(f"  vias: {len(vias)}")
    print("  structural validation: passed")


def main() -> None:
    args = parse_args()
    generate(args.front, args.back, args.output)


if __name__ == "__main__":
    main()
