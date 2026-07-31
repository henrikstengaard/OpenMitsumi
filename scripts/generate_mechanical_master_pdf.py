#!/usr/bin/env python3
"""Generate an OpenMitsumi Mechanical Master control PDF from the Excel master.

The script reads the sheet named ``Punktliste`` directly from an .xlsx file and
includes every row whose status is one of:

    Fastlagt, Målt, Verificeret

Rows must also contain numeric X and Y coordinates.

Output:
  * One full-size 1:1 overview page
  * Two tiled A4 landscape pages with overlap and a 100 x 20 mm calibration box
  * Audit-table pages listing every included point

Dependencies:
    pip install reportlab

Example:
    python generate_mechanical_master_pdf.py \
        OpenMitsumi_Mechanical_Master_Measurements_Rev0.3.xlsx \
        -o OpenMitsumi_Mechanical_Master_Rev0.3_Control.pdf
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

try:
    from reportlab.lib import colors
    from reportlab.lib.colors import HexColor
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "ReportLab mangler. Installer det med: pip install reportlab"
    ) from exc


SHEET_NAME = "Punktliste"
INCLUDED_STATUSES = {"Fastlagt", "Målt", "Verificeret"}

TYPE_COLORS = {
    "DAT": HexColor("#7C3AED"),
    "CON": HexColor("#2563EB"),
    "OUT": HexColor("#0891B2"),
    "HOL": HexColor("#DC2626"),
    "KEY": HexColor("#16A34A"),
    "KOS": HexColor("#D97706"),
    "LED": HexColor("#CA8A04"),
}

STATUS_LINE_WIDTH_MM = {
    "Fastlagt": 0.35,
    "Målt": 0.25,
    "Verificeret": 0.55,
}

STATUS_DASH_MM = {
    "Fastlagt": None,
    "Målt": (3.0, 1.0),
    "Verificeret": None,
}

EXPECTED_COLUMNS = [
    "Reference-ID",
    "Type",
    "Navn / beskrivelse",
    "X [mm]",
    "Y [mm]",
    "Diameter [mm]",
    "Bredde [mm]",
    "Højde [mm]",
    "Rotation [°]",
    "Status",
    "Målemetode",
    "Usikkerhed ± [mm]",
    "Noter",
]

XML_NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
REL_ID_ATTR = (
    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Lav en OpenMitsumi Mechanical Master kontrol-PDF fra Excel."
    )
    parser.add_argument("excel", type=Path, help="Kildefil (.xlsx)")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output-PDF. Standard: samme navn med _Control.pdf",
    )
    parser.add_argument(
        "--sheet",
        default=SHEET_NAME,
        help=f"Arknavn. Standard: {SHEET_NAME}",
    )
    parser.add_argument(
        "--board-width",
        type=float,
        default=None,
        help="Tvungen referencebredde i mm. Standard: udledes fra DAT-punkter/data.",
    )
    parser.add_argument(
        "--board-height",
        type=float,
        default=None,
        help="Tvungen referencehøjde i mm. Standard: udledes fra DAT-punkter/data.",
    )
    parser.add_argument(
        "--no-labels",
        action="store_true",
        help="Skjul Reference-ID ved punkterne på tegningerne.",
    )
    return parser.parse_args()


def column_index(cell_reference: str) -> int:
    match = re.match(r"([A-Z]+)", cell_reference)
    if not match:
        raise ValueError(f"Ugyldig celleadresse: {cell_reference}")
    result = 0
    for char in match.group(1):
        result = result * 26 + ord(char) - ord("A") + 1
    return result - 1


def numeric_or_text(value: str | None) -> Any:
    if value is None:
        return None
    try:
        number = float(value)
    except ValueError:
        return value
    return int(number) if number.is_integer() else number


def read_xlsx_sheet(path: Path, sheet_name: str) -> list[dict[str, Any]]:
    """Read one XLSX sheet using only Python's standard library."""
    if not path.exists():
        raise FileNotFoundError(path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError("Kildeformatet skal være .xlsx")

    with zipfile.ZipFile(path) as archive:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            for item in root.findall("main:si", XML_NS):
                shared_strings.append(
                    "".join(node.text or "" for node in item.iterfind(".//main:t", XML_NS))
                )

        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        relationship_map = {
            rel.attrib["Id"]: rel.attrib["Target"] for rel in relationships
        }

        target: str | None = None
        sheets = workbook.find("main:sheets", XML_NS)
        if sheets is None:
            raise ValueError("Excel-filen indeholder ingen ark")
        for sheet in sheets:
            if sheet.attrib.get("name") == sheet_name:
                target = relationship_map[sheet.attrib[REL_ID_ATTR]]
                break
        if target is None:
            available = [sheet.attrib.get("name", "") for sheet in sheets]
            raise ValueError(
                f"Arket '{sheet_name}' blev ikke fundet. Tilgængelige ark: {available}"
            )

        sheet_path = "xl/" + target.lstrip("/")
        sheet_root = ET.fromstring(archive.read(sheet_path))

        raw_rows: list[list[Any]] = []
        for row in sheet_root.findall(".//main:sheetData/main:row", XML_NS):
            cells: dict[int, Any] = {}
            for cell in row.findall("main:c", XML_NS):
                index = column_index(cell.attrib["r"])
                cell_type = cell.attrib.get("t")
                value_node = cell.find("main:v", XML_NS)
                inline_node = cell.find("main:is", XML_NS)

                if cell_type == "s" and value_node is not None:
                    value = shared_strings[int(value_node.text or "0")]
                elif cell_type == "inlineStr" and inline_node is not None:
                    value = "".join(
                        node.text or ""
                        for node in inline_node.iterfind(".//main:t", XML_NS)
                    )
                elif value_node is not None:
                    value = numeric_or_text(value_node.text)
                else:
                    value = None
                cells[index] = value

            if cells:
                width = max(cells) + 1
                raw_rows.append([cells.get(index) for index in range(width)])

    if not raw_rows:
        raise ValueError(f"Arket '{sheet_name}' er tomt")

    headers = [str(value).strip() if value is not None else "" for value in raw_rows[0]]
    missing = [column for column in EXPECTED_COLUMNS if column not in headers]
    if missing:
        raise ValueError(f"Følgende nødvendige kolonner mangler: {', '.join(missing)}")

    records: list[dict[str, Any]] = []
    for row in raw_rows[1:]:
        padded = row + [None] * (len(headers) - len(row))
        record = dict(zip(headers, padded))
        if record.get("Reference-ID"):
            records.append(record)
    return records


def as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def filter_points(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    included = []
    for record in records:
        if str(record.get("Status") or "").strip() not in INCLUDED_STATUSES:
            continue
        if as_float(record.get("X [mm]")) is None or as_float(record.get("Y [mm]")) is None:
            continue
        included.append(record)
    return included


def derive_dimensions(
    points: list[dict[str, Any]], forced_width: float | None, forced_height: float | None
) -> tuple[float, float]:
    xs = [as_float(point.get("X [mm]")) for point in points]
    ys = [as_float(point.get("Y [mm]")) for point in points]
    valid_xs = [value for value in xs if value is not None]
    valid_ys = [value for value in ys if value is not None]
    if not valid_xs or not valid_ys:
        raise ValueError("Ingen gyldige koordinater fundet")

    # DAT points normally define the reference envelope. Fall back to data maxima.
    dat_xs = [
        as_float(point.get("X [mm]"))
        for point in points
        if point.get("Type") == "DAT"
    ]
    dat_ys = [
        as_float(point.get("Y [mm]"))
        for point in points
        if point.get("Type") == "DAT"
    ]
    valid_dat_xs = [value for value in dat_xs if value is not None]
    valid_dat_ys = [value for value in dat_ys if value is not None]

    width = forced_width or max(valid_dat_xs or valid_xs)
    height = forced_height or max(valid_dat_ys or valid_ys)
    return float(width), float(height)


def configure_pen(pdf: canvas.Canvas, point: dict[str, Any]) -> None:
    point_type = str(point.get("Type") or "")
    status = str(point.get("Status") or "")
    colour = TYPE_COLORS.get(point_type, colors.black)
    pdf.setStrokeColor(colour)
    pdf.setFillColor(colour)
    pdf.setLineWidth(STATUS_LINE_WIDTH_MM.get(status, 0.25) * mm)
    dash = STATUS_DASH_MM.get(status)
    if dash:
        pdf.setDash(*(value * mm for value in dash))
    else:
        pdf.setDash()


def draw_cross(pdf: canvas.Canvas, x: float, y: float, size: float = 1.7) -> None:
    pdf.line((x - size) * mm, y * mm, (x + size) * mm, y * mm)
    pdf.line(x * mm, (y - size) * mm, x * mm, (y + size) * mm)


def draw_point(
    pdf: canvas.Canvas,
    point: dict[str, Any],
    origin_x: float,
    origin_y: float,
    start_x: float = 0.0,
    view_width: float | None = None,
    labels: bool = True,
) -> None:
    x = as_float(point.get("X [mm]"))
    y = as_float(point.get("Y [mm]"))
    if x is None or y is None:
        return
    if view_width is not None and not (start_x <= x <= start_x + view_width):
        return

    page_x = origin_x + x - start_x
    page_y = origin_y + y
    point_type = str(point.get("Type") or "")
    reference = str(point.get("Reference-ID") or "")
    diameter = as_float(point.get("Diameter [mm]"))
    width = as_float(point.get("Bredde [mm]"))
    height = as_float(point.get("Højde [mm]"))

    configure_pen(pdf, point)

    if point_type == "HOL":
        if width and height:
            pdf.ellipse(
                (page_x - width / 2) * mm,
                (page_y - height / 2) * mm,
                (page_x + width / 2) * mm,
                (page_y + height / 2) * mm,
                stroke=1,
                fill=0,
            )
        else:
            pdf.circle(page_x * mm, page_y * mm, ((diameter or 6.0) / 2) * mm)
        draw_cross(pdf, page_x, page_y, 1.5)
    elif point_type == "KEY":
        pdf.circle(page_x * mm, page_y * mm, 1.8 * mm, stroke=1, fill=0)
        draw_cross(pdf, page_x, page_y, 2.4)
    elif point_type == "OUT":
        if width and height:
            pdf.rect(
                (page_x - width / 2) * mm,
                (page_y - height / 2) * mm,
                width * mm,
                height * mm,
                stroke=1,
                fill=0,
            )
        else:
            pdf.circle(page_x * mm, page_y * mm, 1.2 * mm, stroke=1, fill=1)
    elif point_type == "LED":
        pdf.circle(page_x * mm, page_y * mm, 2.0 * mm, stroke=1, fill=0)
        draw_cross(pdf, page_x, page_y, 2.5)
    else:
        pdf.circle(page_x * mm, page_y * mm, 1.5 * mm, stroke=1, fill=1)

    if labels:
        pdf.setDash()
        pdf.setFillColor(colors.black)
        pdf.setFont("Helvetica", 4.2)
        pdf.drawString((page_x + 2.3) * mm, (page_y + 1.6) * mm, reference)


def draw_grid(
    pdf: canvas.Canvas,
    origin_x: float,
    origin_y: float,
    width: float,
    height: float,
    global_start_x: float = 0.0,
) -> None:
    pdf.setStrokeColor(HexColor("#D1D5DB"))
    pdf.setLineWidth(0.08 * mm)
    first_grid_x = math.ceil(global_start_x / 10.0) * 10.0
    last_grid_x = math.floor((global_start_x + width) / 10.0) * 10.0
    grid_x = first_grid_x
    while grid_x <= last_grid_x + 1e-6:
        page_x = origin_x + grid_x - global_start_x
        pdf.line(page_x * mm, origin_y * mm, page_x * mm, (origin_y + height) * mm)
        grid_x += 10.0
    grid_y = 0.0
    while grid_y <= height + 1e-6:
        pdf.line(
            origin_x * mm,
            (origin_y + grid_y) * mm,
            (origin_x + width) * mm,
            (origin_y + grid_y) * mm,
        )
        grid_y += 10.0


def draw_title(pdf: canvas.Canvas, title: str, page_width: float, page_height: float) -> None:
    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(10 * mm, (page_height - 7) * mm, title)
    pdf.setFont("Helvetica", 6.5)
    pdf.drawRightString((page_width - 10) * mm, (page_height - 7) * mm, "Print 100% / actual size")


def generate_pdf(
    output: Path,
    source_name: str,
    points: list[dict[str, Any]],
    board_width: float,
    board_height: float,
    labels: bool,
) -> None:
    type_counts = Counter(str(point.get("Type") or "") for point in points)
    status_counts = Counter(str(point.get("Status") or "") for point in points)

    overview_width = board_width + 20.0
    overview_height = board_height + 32.0
    pdf = canvas.Canvas(str(output), pagesize=(overview_width * mm, overview_height * mm))
    pdf.setTitle("OpenMitsumi Mechanical Master control PDF")
    pdf.setAuthor("OpenMitsumi Mechanical Master PDF generator")

    # Full-size overview page.
    draw_title(
        pdf,
        "OpenMitsumi Mechanical Master - all measured and verified points",
        overview_width,
        overview_height,
    )
    origin_x, origin_y = 10.0, 10.0
    draw_grid(pdf, origin_x, origin_y, board_width, board_height)
    pdf.setStrokeColor(colors.black)
    pdf.setLineWidth(0.25 * mm)
    pdf.rect(origin_x * mm, origin_y * mm, board_width * mm, board_height * mm)
    for point in points:
        draw_point(pdf, point, origin_x, origin_y, labels=labels)

    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica", 6)
    type_summary = " | ".join(f"{key}: {value}" for key, value in sorted(type_counts.items()))
    status_summary = " | ".join(
        f"{key}: {value}" for key, value in sorted(status_counts.items())
    )
    pdf.drawString(10 * mm, 4.4 * mm, f"Types: {type_summary}")
    pdf.drawString(10 * mm, 1.8 * mm, f"Statuses: {status_summary} | Source: {source_name}")
    pdf.showPage()

    # A4 landscape tiles. Choose two tiles when possible; increase count for wider boards.
    a4_width, a4_height = 297.0, 210.0
    tile_view_width = min(240.0, board_width)
    overlap = 39.0 if board_width > tile_view_width else 0.0
    step = tile_view_width - overlap if tile_view_width > overlap else tile_view_width
    tile_starts = []
    start = 0.0
    while True:
        tile_starts.append(start)
        if start + tile_view_width >= board_width - 1e-6:
            break
        start = min(start + step, board_width - tile_view_width)
        if tile_starts and abs(start - tile_starts[-1]) < 1e-6:
            break

    for index, start_x in enumerate(tile_starts, 1):
        pdf.setPageSize((a4_width * mm, a4_height * mm))
        draw_title(
            pdf,
            f"OpenMitsumi Mechanical Master - A4 tile {index}/{len(tile_starts)}",
            a4_width,
            a4_height,
        )
        tile_origin_x, tile_origin_y = 10.0, 32.0
        draw_grid(
            pdf,
            tile_origin_x,
            tile_origin_y,
            tile_view_width,
            board_height,
            global_start_x=start_x,
        )
        pdf.setStrokeColor(colors.black)
        pdf.setLineWidth(0.25 * mm)
        pdf.rect(
            tile_origin_x * mm,
            tile_origin_y * mm,
            tile_view_width * mm,
            board_height * mm,
        )
        for point in points:
            draw_point(
                pdf,
                point,
                tile_origin_x,
                tile_origin_y,
                start_x=start_x,
                view_width=tile_view_width,
                labels=labels,
            )

        pdf.setStrokeColor(colors.red)
        pdf.setFillColor(colors.red)
        pdf.setLineWidth(0.3 * mm)
        pdf.rect(10 * mm, 5 * mm, 100 * mm, 20 * mm)
        pdf.setFont("Helvetica-Bold", 7)
        pdf.drawCentredString(60 * mm, 13 * mm, "CALIBRATION 100.0 x 20.0 mm")
        pdf.setFillColor(colors.black)
        pdf.setFont("Helvetica", 6.5)
        pdf.drawString(
            118 * mm,
            15 * mm,
            f"Global X: {start_x:.1f} to {start_x + tile_view_width:.1f} mm",
        )
        pdf.drawString(118 * mm, 10 * mm, f"Tile overlap: {overlap:.1f} mm")
        pdf.showPage()

    # Audit table pages.
    audit_rows = sorted(
        points,
        key=lambda item: (str(item.get("Type") or ""), str(item.get("Reference-ID") or "")),
    )
    columns_x = [10, 35, 53, 118, 139, 160, 181, 203, 230]
    table_headers = ["ID", "Type", "Name", "X", "Y", "D", "W", "H", "Status"]
    rows_per_page = 29
    total_pages = math.ceil(len(audit_rows) / rows_per_page)

    for page_number, page_start in enumerate(
        range(0, len(audit_rows), rows_per_page), 1
    ):
        pdf.setPageSize((a4_width * mm, a4_height * mm))
        pdf.setFillColor(colors.black)
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(
            10 * mm,
            199 * mm,
            f"Included-point audit - page {page_number}/{total_pages}",
        )
        pdf.setFont("Helvetica", 6.5)
        pdf.drawString(
            10 * mm,
            194 * mm,
            f"Total: {len(points)}. Filter: Fastlagt + Målt + Verificeret with X/Y coordinates.",
        )
        y = 187.0
        pdf.setFont("Helvetica-Bold", 6)
        for column_x, header in zip(columns_x, table_headers):
            pdf.drawString(column_x * mm, y * mm, header)
        pdf.line(10 * mm, (y - 1.5) * mm, 287 * mm, (y - 1.5) * mm)
        y -= 5.0
        pdf.setFont("Helvetica", 5.5)

        for point in audit_rows[page_start : page_start + rows_per_page]:
            values = [
                point.get("Reference-ID") or "",
                point.get("Type") or "",
                point.get("Navn / beskrivelse") or "",
                point.get("X [mm]") or "",
                point.get("Y [mm]") or "",
                point.get("Diameter [mm]") or "",
                point.get("Bredde [mm]") or "",
                point.get("Højde [mm]") or "",
                point.get("Status") or "",
            ]
            for column_x, value in zip(columns_x, values):
                pdf.drawString(column_x * mm, y * mm, str(value)[:30])
            pdf.setStrokeColor(HexColor("#E5E7EB"))
            pdf.line(10 * mm, (y - 1.2) * mm, 287 * mm, (y - 1.2) * mm)
            y -= 5.7
        pdf.showPage()

    pdf.save()


def main() -> int:
    args = parse_args()
    output = args.output or args.excel.with_name(args.excel.stem + "_Control.pdf")
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        records = read_xlsx_sheet(args.excel, args.sheet)
        points = filter_points(records)
        if not points:
            raise ValueError(
                "Ingen punkter med status Fastlagt, Målt eller Verificeret og gyldige X/Y blev fundet."
            )
        board_width, board_height = derive_dimensions(
            points, args.board_width, args.board_height
        )
        generate_pdf(
            output=output,
            source_name=args.excel.name,
            points=points,
            board_width=board_width,
            board_height=board_height,
            labels=not args.no_labels,
        )
    except (FileNotFoundError, ValueError, zipfile.BadZipFile, KeyError) as exc:
        print(f"Fejl: {exc}", file=sys.stderr)
        return 1

    type_counts = Counter(str(point.get("Type") or "") for point in points)
    status_counts = Counter(str(point.get("Status") or "") for point in points)
    print(f"PDF skrevet: {output}")
    print(f"Punkter inkluderet: {len(points)}")
    print("Efter type: " + ", ".join(f"{key}={value}" for key, value in sorted(type_counts.items())))
    print("Efter status: " + ", ".join(f"{key}={value}" for key, value in sorted(status_counts.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
