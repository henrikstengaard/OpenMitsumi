#!/usr/bin/env python3
"""Generate the OpenMitsumi Rev.A electrical schematic (KiCad 8).

One board for five machines.  The key matrix is wired exactly like the A500
and A1200 membranes; what is fitted decides the model:

    A1200            matrix + tail connector only, scanned by the A1200
    A500             matrix + ESP32-S3 controller + A500 8-pin cable
    A2000/3000/4000  matrix + ESP32-S3 controller + 4-pin big-box cable

Every component carries a ``Variant`` field:

    ALL      always (the matrix contacts are copper)
    A1200    the A1200 tail connector
    CTRL     the controller section, fitted for every model except the A1200
    A500     A500 cable and LEDs
    BIGBOX   A2000/A3000/A4000 cable

The schematic is written netlist style: every pin ends in a net label (global
when the net spans sheets, local otherwise) or a no-connect flag, and there
are no wires.  Symbols are embedded, so no library has to be installed, and
UUIDs come from a fixed namespace, so re-running gives identical files.

    python scripts/generate_open_mitsumi_sch.py
    python scripts/verify_open_mitsumi_sch.py
"""

from __future__ import annotations

import argparse
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from amiga_keyboard import (A1200_TAIL_SIGNALS, A1200_TAIL_UNUSED, A500_KEY_NETS, A500_ONLY_CONTACTS, COLUMNS,
                            MODIFIERS, ROWS)

PROJECT = "openmitsumi-reva"
UUID_NAMESPACE = uuid.UUID("3d6b0a52-6f0e-5b8f-9a51-0e2f6c7d8a90")
PITCH = 2.54
FONT = "(effects (font (size 1.27 1.27)))"
FONT_HIDE = "(effects (font (size 1.27 1.27)) hide)"
VARIANTS = ("ALL", "A1200", "CTRL", "A500", "BIGBOX")

# Matrix signal names in the schematic.  The membrane's modifier common and
# LED supply get their own nets, because on an A1200 they belong to the
# motherboard and must not be tied to this board's supplies.
MATRIX_NET = {s: s for s in ROWS + COLUMNS + MODIFIERS}
MATRIX_NET.update({"GND": "MOD_COM", "VCC": "CAPS_LED_A", "LED": "CAPS_LED_K"})

# --------------------------------------------------------------------------
# ESP32-S3-WROOM-1 (N8, no octal PSRAM, so GPIO35-37 are free).
# Module pin -> pad name, from the ESP32-S3-WROOM-1 datasheet pin layout.
# --------------------------------------------------------------------------
WROOM_PINS = {
    1: "GND", 2: "3V3", 3: "EN", 4: "IO4", 5: "IO5", 6: "IO6", 7: "IO7", 8: "IO15",
    9: "IO16", 10: "IO17", 11: "IO18", 12: "IO8", 13: "IO19", 14: "IO20", 15: "IO3",
    16: "IO46", 17: "IO9", 18: "IO10", 19: "IO11", 20: "IO12", 21: "IO13", 22: "IO14",
    23: "IO21", 24: "IO47", 25: "IO48", 26: "IO45", 27: "IO0", 28: "IO35", 29: "IO36",
    30: "IO37", 31: "IO38", 32: "IO39", 33: "IO40", 34: "IO41", 35: "IO42", 36: "RXD0",
    37: "TXD0", 38: "IO2", 39: "IO1", 40: "GND", 41: "GND",
}
STRAPPING = {"IO0", "IO3", "IO45", "IO46"}

# GPIO budget: pad -> (net, direction).  Strapping pins are only used as
# matrix row drivers: rows are open-drain outputs with no pull-up of their
# own, so they float during reset and cannot change the strap.
GPIO = {
    "IO1": ("Y0_MCU", "out"), "IO2": ("Y1_MCU", "out"), "IO4": ("Y2_MCU", "out"),
    "IO5": ("Y3_MCU", "out"), "IO6": ("Y4_MCU", "out"), "IO7": ("Y5_MCU", "out"),
    "IO8": ("Y6_MCU", "out"), "IO9": ("Y7_MCU", "out"), "IO10": ("Y8_MCU", "out"),
    "IO11": ("Y9_MCU", "out"), "IO12": ("Y10_MCU", "out"), "IO13": ("Y11_MCU", "out"),
    "IO14": ("Y12_MCU", "out"), "IO3": ("Y13_MCU", "out"), "IO46": ("Y14_MCU", "out"),
    "IO15": ("X2_MCU", "in"), "IO16": ("X3_MCU", "in"), "IO17": ("X4_MCU", "in"),
    "IO18": ("X5_MCU", "in"), "IO21": ("X6_MCU", "in"), "IO47": ("X7_MCU", "in"),
    "IO48": ("KCLK_OUT", "out"), "IO35": ("KCLK_IN", "in"),
    "IO36": ("KDAT_OUT", "out"), "IO37": ("KDAT_IN", "in"),
    "IO38": ("I2C_SDA", "io"), "IO39": ("I2C_SCL", "out"), "IO40": ("IOX_INT", "in"),
    "IO19": ("USB_DN", "io"), "IO20": ("USB_DP", "io"),
    "IO0": ("BOOT", "in"), "TXD0": ("UART_TX", "out"), "RXD0": ("UART_RX", "in"),
}

# TCA9555 port expander: modifiers in, caps LED and reset out.
TCA_PORT = {
    "P00": "RSH_IO", "P01": "RAL_IO", "P02": "RAM_IO", "P03": "CTL_IO",
    "P04": "LSH_IO", "P05": "LAL_IO", "P06": "LAM_IO",
    "P10": "CAPS_DRV", "P11": "RESET_DRV",
}

# Cable headers.  The A500 order is the original controller's 8-pin cable;
# the big-box order is OpenMitsumi's own until the A2000 header is measured.
A500_CABLE = {1: "KCLK_C", 2: "KDAT_C", 3: "RESET_C", 4: "+5V_C", 5: None, 6: "GND", 7: "PWR_LED", 8: "DRV_LED"}
BIGBOX_CABLE = {1: "KCLK_C", 2: "KDAT_C", 3: "+5V_C", 4: "GND"}


# --------------------------------------------------------------------------
def uid(*key: object) -> str:
    return str(uuid.uuid5(UUID_NAMESPACE, "/".join(map(str, key))))


def fmt(v: float) -> str:
    text = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def snap(v: float) -> float:
    return round(v / 1.27) * 1.27


def quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


# --------------------------------------------------------------------------
# Symbols
# --------------------------------------------------------------------------
@dataclass
class Pin:
    number: str
    name: str
    x: float          # connection point, symbol coordinates (Y up)
    y: float
    side: str         # "L" or "R"


@dataclass
class Symbol:
    name: str
    prefix: str
    pins: list[Pin]
    graphics: list[str]
    ref_at: tuple[float, float]
    value_at: tuple[float, float]
    show_pin_names: bool = True
    description: str = ""

    def lib(self) -> str:
        out = [f'\t\t(symbol {quote("OpenMitsumi:" + self.name)}']
        if not self.show_pin_names:
            out.append("\t\t\t(pin_numbers hide)")
            out.append("\t\t\t(pin_names (offset 0) hide)")
        else:
            out.append("\t\t\t(pin_names (offset 0.762))")
        out += ["\t\t\t(exclude_from_sim no)", "\t\t\t(in_bom yes)", "\t\t\t(on_board yes)"]
        props = [("Reference", self.prefix, self.ref_at, FONT), ("Value", self.name, self.value_at, FONT),
                 ("Footprint", "", (0, 0), FONT_HIDE), ("Datasheet", "", (0, 0), FONT_HIDE),
                 ("Description", self.description, (0, 0), FONT_HIDE)]
        for key, value, (x, y), eff in props:
            out.append(f"\t\t\t(property {quote(key)} {quote(value)} (at {fmt(x)} {fmt(y)} 0) {eff})")
        out.append(f'\t\t\t(symbol {quote(self.name + "_0_1")}')
        out += ["\t\t\t\t" + g for g in self.graphics]
        out.append("\t\t\t)")
        out.append(f'\t\t\t(symbol {quote(self.name + "_1_1")}')
        for p in self.pins:
            angle = 0 if p.side == "L" else 180
            out.append(f"\t\t\t\t(pin passive line (at {fmt(p.x)} {fmt(p.y)} {angle}) (length {fmt(self.pin_length)}) "
                       f"(name {quote(p.name)} {FONT}) (number {quote(p.number)} {FONT}))")
        out.append("\t\t\t)")
        out.append("\t\t)")
        return "\n".join(out)

    pin_length: float = PITCH


def rect(x0, y0, x1, y1, fill="background") -> str:
    return (f"(rectangle (start {fmt(x0)} {fmt(y0)}) (end {fmt(x1)} {fmt(y1)}) "
            f"(stroke (width 0.254) (type default)) (fill (type {fill})))")


def poly(points, fill="none") -> str:
    pts = " ".join(f"(xy {fmt(x)} {fmt(y)})" for x, y in points)
    return f"(polyline (pts {pts}) (stroke (width 0.254) (type default)) (fill (type {fill})))"


def circle(x, y, r) -> str:
    return f"(circle (center {fmt(x)} {fmt(y)}) (radius {fmt(r)}) (stroke (width 0.254) (type default)) (fill (type none)))"


def two_pin(name: str, prefix: str, kind: str, pin_names=("~", "~"), numbers=("1", "2"),
            description: str = "") -> Symbol:
    """Horizontal two terminal part: first pin on the left, second on the right."""
    reach = 3 * 1.27
    graphics = {
        "R": [rect(-2.54, 1.016, 2.54, -1.016, "none")],
        "FB": [rect(-2.54, 1.016, 2.54, -1.016, "outline")],
        "C": [poly([(-0.508, 1.778), (-0.508, -1.778)]), poly([(0.508, 1.778), (0.508, -1.778)]),
              poly([(-2.54, 0), (-0.508, 0)]), poly([(0.508, 0), (2.54, 0)])],
        "D": [poly([(-1.27, 1.27), (-1.27, -1.27), (1.27, 0), (-1.27, 1.27)]), poly([(1.27, 1.27), (1.27, -1.27)]),
              poly([(-2.54, 0), (2.54, 0)])],
        "LED": [poly([(-1.27, 1.27), (-1.27, -1.27), (1.27, 0), (-1.27, 1.27)], "outline"),
                poly([(1.27, 1.27), (1.27, -1.27)]), poly([(-2.54, 0), (2.54, 0)]),
                poly([(0, 1.778), (1.016, 2.794)]), poly([(0.762, 1.778), (1.778, 2.794)])],
        "SW": [circle(-1.778, 0, 0.508), circle(1.778, 0, 0.508), poly([(-1.27, 0.508), (1.524, 1.524)])],
        "JP": [poly([(-2.54, 0), (-0.762, 0)]), poly([(0.762, 0), (2.54, 0)]),
               poly([(-0.762, 0.762), (0.762, 0.762)]), circle(-1.016, 0, 0.254), circle(1.016, 0, 0.254)],
    }[kind]
    pins = [Pin(numbers[0], pin_names[0], -reach, 0, "L"), Pin(numbers[1], pin_names[1], reach, 0, "R")]
    sym = Symbol(name, prefix, pins, graphics, (0, 2.54), (0, -2.54), show_pin_names=False,
                 description=description)
    sym.pin_length = 1.27
    return sym


def box(name: str, prefix: str, left: list, right: list, half_width: float, description: str = "") -> Symbol:
    """IC style box.  ``left`` / ``right`` are lists of (number, name) or None for a gap."""
    rows = max(len(left), len(right))
    reach = half_width + PITCH
    pins = []
    for side, entries, x in (("L", left, -reach), ("R", right, reach)):
        for i, entry in enumerate(entries):
            if entry is not None:
                pins.append(Pin(str(entry[0]), entry[1], x, -i * PITCH, side))
    graphics = [rect(-half_width, PITCH, half_width, -rows * PITCH)]
    return Symbol(name, prefix, pins, graphics, (-half_width, PITCH + 1.27), (-half_width, -rows * PITCH - 1.27),
                  description=description)


def build_symbols() -> dict[str, Symbol]:
    s: dict[str, Symbol] = {}
    s["R"] = two_pin("R", "R", "R", description="Resistor")
    s["C"] = two_pin("C", "C", "C", description="Capacitor")
    s["FB"] = two_pin("FerriteBead", "FB", "FB", description="Ferrite bead")
    s["D"] = two_pin("D_Schottky", "D", "D", ("A", "K"), ("2", "1"), "Schottky diode, anode left")
    s["LED"] = two_pin("LED", "D", "LED", ("A", "K"), ("2", "1"), "LED, anode left")
    s["SW"] = two_pin("MembraneContact", "SW", "SW", description="Membrane key contact pair")
    s["LEDC"] = two_pin("MembraneLED", "D", "LED", ("A", "K"), ("2", "1"),
                        "Caps lock LED on the membrane LED contacts, anode left")
    s["BTN"] = two_pin("SW_Push", "SW", "SW", description="Push button")
    s["JP"] = two_pin("Jumper_0R", "JP", "JP", description="0 ohm link, fitted per variant")

    left = [(39, "IO1"), (38, "IO2"), (4, "IO4"), (5, "IO5"), (6, "IO6"), (7, "IO7"), (12, "IO8"), (17, "IO9"),
            (18, "IO10"), (19, "IO11"), (20, "IO12"), (21, "IO13"), (22, "IO14"), (15, "IO3"), (16, "IO46"),
            None, (2, "3V3"), (3, "EN"), (27, "IO0"), None, (1, "GND"), (40, "GND"), (41, "GND")]
    right = [(8, "IO15"), (9, "IO16"), (10, "IO17"), (11, "IO18"), (23, "IO21"), (24, "IO47"), None,
             (25, "IO48"), (28, "IO35"), (29, "IO36"), (30, "IO37"), None, (31, "IO38"), (32, "IO39"),
             (33, "IO40"), None, (13, "IO19"), (14, "IO20"), (37, "TXD0"), (36, "RXD0"), None,
             (34, "IO41"), (35, "IO42"), (26, "IO45")]
    s["WROOM"] = box("ESP32-S3-WROOM-1", "U", left, right, 12.7, "ESP32-S3 module, 8 MB flash, PCB antenna")
    s["TCA9555"] = box("TCA9555", "U",
                       [(23, "SDA"), (22, "SCL"), (1, "~{INT}"), None, (21, "A0"), (2, "A1"), (3, "A2"), None,
                        (24, "VCC"), (12, "GND")],
                       [(4, "P00"), (5, "P01"), (6, "P02"), (7, "P03"), (8, "P04"), (9, "P05"), (10, "P06"),
                        (11, "P07"), (13, "P10"), (14, "P11"), (15, "P12"), (16, "P13"), (17, "P14"), (18, "P15"),
                        (19, "P16"), (20, "P17")], 7.62, "16-bit I2C I/O expander, 5 V tolerant")
    s["2G07"] = box("74LVC2G07", "U", [(1, "1A"), (3, "2A"), None, (5, "VCC"), (2, "GND")],
                    [(6, "1Y"), (4, "2Y")], 5.08, "Dual open-drain buffer, 5 V tolerant outputs")
    s["2G17"] = box("74LVC2G17", "U", [(1, "1A"), (3, "2A"), None, (5, "VCC"), (2, "GND")],
                    [(6, "1Y"), (4, "2Y")], 5.08, "Dual Schmitt trigger buffer, 5 V tolerant inputs")
    s["1G07"] = box("74LVC1G07", "U", [(2, "A"), (1, "NC"), None, (5, "VCC"), (3, "GND")],
                    [(4, "Y")], 5.08, "Open-drain buffer, 5 V tolerant output")
    s["LDO"] = box("AP2112K-3.3", "U", [(1, "VIN"), (3, "EN"), (2, "GND")], [(5, "VOUT"), (4, "NC")], 5.08,
                   "600 mA 3.3 V LDO")
    s["ESD"] = box("USBLC6-2SC6", "U", [(1, "IO1"), (3, "IO2"), (5, "VBUS")], [(6, "IO1"), (4, "IO2"), (2, "GND")],
                   5.08, "USB ESD protection")
    s["NPN"] = box("MMBT3904", "Q", [(1, "B")], [(3, "C"), (2, "E")], 2.54, "NPN transistor")
    s["RN"] = box("R_Pack04", "RN", [(1, "R1.1"), (2, "R2.1"), (3, "R3.1"), (4, "R4.1")],
                  [(8, "R1.2"), (7, "R2.2"), (6, "R3.2"), (5, "R4.2")], 2.54, "4 x resistor array, convex")
    s["USBC"] = box("USB_C_Receptacle_USB2.0", "J",
                    [("A4", "VBUS"), ("A9", "VBUS"), ("B4", "VBUS"), ("B9", "VBUS"), None, ("A5", "CC1"),
                     ("B5", "CC2"), None, ("A8", "SBU1"), ("B8", "SBU2")],
                    [("A6", "D+"), ("B6", "D+"), ("A7", "D-"), ("B7", "D-"), None, ("A1", "GND"), ("A12", "GND"),
                     ("B1", "GND"), ("B12", "GND"), ("S1", "SHIELD")], 7.62, "USB 2.0 Type-C receptacle")
    s["TAIL"] = box("A1200_Tail_2x17", "J", [(2 * i + 1, f"{2 * i + 1}") for i in range(17)],
                    [(2 * i + 2, f"{2 * i + 2}") for i in range(17)], 5.08,
                    "A1200 membrane tail, 2 x 17 pads, 2.54 mm")
    s["H8"] = box("Conn_01x08", "J", [(i, f"{i}") for i in range(1, 9)], [], 2.54, "1 x 8 header")
    s["H4"] = box("Conn_01x04", "J", [(i, f"{i}") for i in range(1, 5)], [], 2.54, "1 x 4 header")
    s["H3"] = box("Conn_01x03", "J", [(i, f"{i}") for i in range(1, 4)], [], 2.54, "1 x 3 header")
    return s


# --------------------------------------------------------------------------
# Parts and sheets
# --------------------------------------------------------------------------
@dataclass
class Part:
    symbol: Symbol
    ref: str
    value: str
    footprint: str
    variant: str
    nets: dict[str, str | None]       # pin number -> net (None = no connect)
    x: float = 0.0
    y: float = 0.0
    dnp: bool = False
    mpn: str = ""
    note: str = ""

    def pin_xy(self, pin: Pin) -> tuple[float, float]:
        return snap(self.x + pin.x), snap(self.y - pin.y)


@dataclass
class Sheet:
    name: str
    title: str
    paper: str = "A3"
    parts: list[Part] = field(default_factory=list)
    notes: list[tuple[float, float, str]] = field(default_factory=list)

    @property
    def file(self) -> str:
        return f"{self.name}.kicad_sch"


class Design:
    def __init__(self):
        self.sym = build_symbols()
        self.sheets: list[Sheet] = []
        self.counters: dict[str, int] = defaultdict(int)

    def ref(self, prefix: str) -> str:
        self.counters[prefix] += 1
        return f"{prefix}{self.counters[prefix]}"

    def part(self, sheet: Sheet, key: str, value: str, footprint: str, variant: str, nets, x=0.0, y=0.0,
             ref: str | None = None, **kw) -> Part:
        symbol = self.sym[key]
        if isinstance(nets, (list, tuple)):
            nets = {p.number: n for p, n in zip(symbol.pins, nets)}
        missing = {p.number for p in symbol.pins} - set(nets)
        if missing:
            raise ValueError(f"{key} {value}: pins without a net or NC: {sorted(missing)}")
        part = Part(symbol, ref or self.ref(symbol.prefix), value, footprint, variant, dict(nets), x, y, **kw)
        sheet.parts.append(part)
        return part


R0603 = "Resistor_SMD:R_0603_1608Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
FB0603 = "Inductor_SMD:L_0603_1608Metric"
SOD123 = "Diode_SMD:D_SOD-123F"
LED0603 = "LED_SMD:LED_0603_1608Metric"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
SOT23_5 = "Package_TO_SOT_SMD:SOT-23-5"
SOT23_6 = "Package_TO_SOT_SMD:SOT-23-6"
BUTTON = "Button_Switch_SMD:SW_SPST_TL3342"


def column(design: Design, sheet: Sheet, x: float, y: float, specs: list[tuple], dy: float = 7.62) -> float:
    """Place a list of two pin parts top to bottom.  spec = (key, value, footprint, variant, nets, kw)."""
    for spec in specs:
        key, value, fp, variant, nets, *rest = spec
        design.part(sheet, key, value, fp, variant, nets, x, y, **(rest[0] if rest else {}))
        y += dy
    return y


def build_design() -> Design:
    d = Design()

    # ---------------------------------------------------------------- matrix
    matrix = Sheet("matrix", "Key matrix (membrane contacts)")
    d.sheets.append(matrix)
    keys = [k for k in A500_KEY_NETS if k != "CAPSLOCK_LED"]
    for i, key in enumerate(keys):
        nets = sorted(A500_KEY_NETS[key], key=lambda s: (s not in ROWS + MODIFIERS, s))
        row_or_mod = next(s for s in nets if s in ROWS or s in MODIFIERS)
        other = next(s for s in nets if s != row_or_mod)
        note = "A500 only: second contact in parallel with the main one" if key in A500_ONLY_CONTACTS else ""
        d.part(matrix, "SW", key, "OpenMitsumi:MembraneContact_Key", "ALL",
               [MATRIX_NET[row_or_mod], MATRIX_NET[other]],
               x=40.64 + (i % 8) * 45.72, y=45.72 + (i // 8) * 17.78, note=note)
    d.part(matrix, "LEDC", "CAPS LOCK", "OpenMitsumi:MembraneContact_LED", "ALL",
           {"2": "CAPS_LED_A", "1": "CAPS_LED_K"}, x=40.64 + (len(keys) % 8) * 45.72,
           y=45.72 + (len(keys) // 8) * 17.78)
    matrix.notes.append((20.32, 22.86,
                         "Key matrix, wired like the A500 and A1200 membranes (docs/A500_keyboard_schematic_nocash.txt,\n"
                         "docs/A1200_keyboard_matrix.txt).  Rows Y0-Y14, columns X2-X7, seven modifiers to MOD_COM,\n"
                         "caps lock LED between CAPS_LED_A and CAPS_LED_K.  No diodes.  Always fitted: these are copper."))

    # ------------------------------------------------------------ A1200 tail
    tail = Sheet("tail_a1200", "A1200 membrane tail", paper="A4")
    d.sheets.append(tail)
    tail_nets = {str(p): None for p in A1200_TAIL_UNUSED}
    tail_nets.update({str(p): MATRIX_NET[s] for p, s in A1200_TAIL_SIGNALS.items()})
    d.part(tail, "TAIL", "A1200 tail", "OpenMitsumi:A1200_Tail_2x17_P2.54mm", "A1200", tail_nets, x=144.78, y=50.8)
    tail.notes.append((20.32, 22.86,
                       "A1200: the motherboard scans the matrix through this tail; nothing else is fitted.\n"
                       "Pins 4-34 carry the A500 tail order shifted by 3; pins 1-3 are not connected.\n"
                       "Pin numbering and the LED polarity (12 anode, 34 cathode) still need a check on real hardware."))

    # ------------------------------------------------------------ matrix_if
    mif = Sheet("matrix_if", "Matrix interface (controller builds)")
    d.sheets.append(mif)
    lines = [(s, f"{s}_MCU") for s in ROWS + COLUMNS] + [(m, f"{m}_IO") for m in MODIFIERS]
    for n in range(0, len(lines), 4):
        group = lines[n:n + 4] + [None] * (4 - len(lines[n:n + 4]))
        nets = {}
        for i, entry in enumerate(group):
            nets[str(i + 1)] = entry[0] if entry else None
            nets[str(8 - i)] = entry[1] if entry else None
        idx = n // 4
        d.part(mif, "RN", "4x330", "Resistor_SMD:R_Array_Convex_4x0603", "CTRL", nets,
               x=50.8 + (idx // 4) * 76.2, y=50.8 + (idx % 4) * 20.32, mpn="CAT16-331J4LF")
    d.part(mif, "TCA9555", "TCA9555", "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm", "CTRL",
           {"23": "I2C_SDA", "22": "I2C_SCL", "1": "IOX_INT", "21": "GND", "2": "GND", "3": "GND",
            "24": "+3V3", "12": "GND",
            **{p.number: TCA_PORT.get(p.name) for p in d.sym["TCA9555"].pins if p.name.startswith("P")}},
           x=241.3, y=50.8, mpn="TCA9555PWR")
    d.part(mif, "NPN", "MMBT3904", SOT23, "CTRL", {"1": "CAPS_Q_B", "3": "CAPS_Q_C", "2": "GND"},
           x=241.3, y=139.7, mpn="MMBT3904")
    column(d, mif, 330.2, 45.72, [
        ("R", "4k7", R0603, "CTRL", ["+3V3", "I2C_SDA"]),
        ("R", "4k7", R0603, "CTRL", ["+3V3", "I2C_SCL"]),
        ("R", "10k", R0603, "CTRL", ["+3V3", "IOX_INT"]),
        ("C", "100n", C0603, "CTRL", ["+3V3", "GND"]),
        ("R", "1k", R0603, "CTRL", ["CAPS_DRV", "CAPS_Q_B"]),
        ("R", "150", R0603, "CTRL", ["CAPS_LED_K", "CAPS_Q_C"]),
        ("JP", "0R", R0603, "CTRL", ["CAPS_LED_A", "+5V_SYS"]),
        ("JP", "0R", R0603, "CTRL", ["MOD_COM", "GND"]),
    ], dy=10.16)
    mif.notes.append((20.32, 22.86,
                      "Controller builds only.  Every matrix line reaches the controller through a series resistor,\n"
                      "and the modifier common and LED supply through 0R links: leave this sheet unfitted on an A1200\n"
                      "and the matrix sees nothing but the A1200 motherboard.  Rows are open-drain outputs, columns use\n"
                      "the ESP32 pull-ups, modifiers the TCA9555 pull-ups.  Caps LED: 150R as on the A500 controller."))

    # ------------------------------------------------------------------ mcu
    mcu = Sheet("mcu", "ESP32-S3, USB-C and power")
    d.sheets.append(mcu)
    wroom_nets = {}
    for p in d.sym["WROOM"].pins:
        if p.name == "GND":
            wroom_nets[p.number] = "GND"
        elif p.name == "3V3":
            wroom_nets[p.number] = "+3V3"
        elif p.name == "EN":
            wroom_nets[p.number] = "EN"
        else:
            wroom_nets[p.number] = GPIO[p.name][0] if p.name in GPIO else None
    d.part(mcu, "WROOM", "ESP32-S3-WROOM-1-N8", "RF_Module:ESP32-S3-WROOM-1", "CTRL", wroom_nets,
           x=203.2, y=50.8, mpn="ESP32-S3-WROOM-1-N8")
    d.part(mcu, "USBC", "USB-C", "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal", "CTRL",
           {"A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS", "A5": "USB_CC1", "B5": "USB_CC2",
            "A8": None, "B8": None, "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DN", "B7": "USB_DN",
            "A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "S1": "GND"},
           x=50.8, y=165.1, mpn="USB4105-GF-A")
    d.part(mcu, "ESD", "USBLC6-2SC6", SOT23_6, "CTRL",
           {"1": "USB_DP", "6": "USB_DP", "3": "USB_DN", "4": "USB_DN", "5": "VBUS", "2": "GND"},
           x=139.7, y=165.1, mpn="USBLC6-2SC6")
    d.part(mcu, "LDO", "AP2112K-3.3", SOT23_5, "CTRL",
           {"1": "+5V_SYS", "3": "+5V_SYS", "2": "GND", "5": "+3V3", "4": None},
           x=63.5, y=50.8, mpn="AP2112K-3.3TRG1")
    d.part(mcu, "H3", "UART", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", "CTRL",
           {"1": "GND", "2": "UART_TX", "3": "UART_RX"}, x=304.8, y=165.1)
    column(d, mcu, 38.1, 88.9, [
        ("D", "B5819W", SOD123, "CTRL", ["VBUS", "+5V_SYS"], {"mpn": "B5819W"}),
        ("D", "B5819W", SOD123, "CTRL", ["+5V_AMIGA", "+5V_SYS"], {"mpn": "B5819W"}),
        ("C", "10u", C0805, "CTRL", ["+5V_SYS", "GND"]),
        ("C", "10u", C0805, "CTRL", ["+3V3", "GND"]),
        ("C", "100n", C0603, "CTRL", ["+3V3", "GND"]),
        ("C", "10u", C0805, "CTRL", ["+3V3", "GND"]),
    ])
    column(d, mcu, 304.8, 88.9, [
        ("R", "10k", R0603, "CTRL", ["+3V3", "EN"]),
        ("C", "1u", C0603, "CTRL", ["EN", "GND"]),
        ("BTN", "RESET", BUTTON, "CTRL", ["EN", "GND"]),
        ("R", "10k", R0603, "CTRL", ["+3V3", "BOOT"]),
        ("BTN", "BOOT", BUTTON, "CTRL", ["BOOT", "GND"]),
        ("R", "5k1", R0603, "CTRL", ["USB_CC1", "GND"]),
        ("R", "5k1", R0603, "CTRL", ["USB_CC2", "GND"]),
    ])
    budget = "\n".join(f"  {pad:5s} {net:9s} {direction}" for pad, (net, direction) in
                       sorted(GPIO.items(), key=lambda t: (t[1][0][0], t[0])))
    mcu.notes.append((20.32, 22.86,
                      "ESP32-S3-WROOM-1-N8.  Powered from USB VBUS or the Amiga +5V through Schottky diodes (no back-feed),\n"
                      "3.3 V from an AP2112K.  USB is the ESP32-S3's own USB-Serial/JTAG + TinyUSB HID on IO19/IO20.\n"
                      "Spare GPIO: IO41, IO42, IO45.  Verify the module pinout against the Espressif datasheet before layout."))
    mcu.notes.append((355.6, 45.72, "GPIO budget\n" + budget))

    # -------------------------------------------------------------- amiga_if
    aif = Sheet("amiga_if", "Amiga keyboard interface (controller builds)")
    d.sheets.append(aif)
    d.part(aif, "2G07", "74LVC2G07", SOT23_6, "CTRL",
           {"1": "KCLK_OUT", "3": "KDAT_OUT", "5": "+3V3", "2": "GND", "6": "KCLK", "4": "KDAT"},
           x=101.6, y=50.8, mpn="74LVC2G07DBVR")
    d.part(aif, "2G17", "74LVC2G17", SOT23_6, "CTRL",
           {"1": "KCLK", "3": "KDAT", "5": "+3V3", "2": "GND", "6": "KCLK_IN", "4": "KDAT_IN"},
           x=101.6, y=88.9, mpn="74LVC2G17DBVR")
    d.part(aif, "1G07", "74LVC1G07", SOT23_5, "A500",
           {"2": "RESET_DRV", "1": None, "5": "+3V3", "3": "GND", "4": "AMIGA_RESET"},
           x=101.6, y=127.0, mpn="74LVC1G07DBVR")
    column(d, aif, 228.6, 45.72, [
        ("R", "10k", R0603, "CTRL", ["+3V3", "KCLK_OUT"]),
        ("R", "10k", R0603, "CTRL", ["+3V3", "KDAT_OUT"]),
        ("C", "1n", C0603, "CTRL", ["KCLK", "GND"]),
        ("C", "1n", C0603, "CTRL", ["KDAT", "GND"]),
        ("R", "4k7", R0603, "CTRL", ["+5V_AMIGA", "KCLK"], {"dnp": True, "note": "fit only if the host has no pull-up"}),
        ("R", "4k7", R0603, "CTRL", ["+5V_AMIGA", "KDAT"], {"dnp": True, "note": "fit only if the host has no pull-up"}),
        ("C", "100n", C0603, "CTRL", ["+3V3", "GND"]),
        ("C", "100n", C0603, "CTRL", ["+3V3", "GND"]),
        ("C", "100n", C0603, "A500", ["+3V3", "GND"]),
    ])
    aif.notes.append((20.32, 22.86,
                      "KCLK and KDAT are open-collector 5 V lines pulled up by the Amiga.  The ESP32 (3.3 V, not 5 V tolerant)\n"
                      "pulls them low through 74LVC2G07 open-drain buffers and reads them through 74LVC2G17 Schmitt buffers,\n"
                      "both with 5 V tolerant I/O.  KCLK_OUT/KDAT_OUT idle high, so the lines are released during reset.\n"
                      "AMIGA_RESET (A500 only) is open-drain too; the big-box machines reset when KCLK is held low."))

    # ------------------------------------------------------------ connectors
    con = Sheet("connectors", "Cables and A500 LEDs")
    d.sheets.append(con)
    d.part(con, "H8", "A500 keyboard cable", "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical", "A500",
           {str(k): v for k, v in A500_CABLE.items()}, x=63.5, y=50.8)
    d.part(con, "H4", "A2000/A3000/A4000 cable", "Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical", "BIGBOX",
           {str(k): v for k, v in BIGBOX_CABLE.items()}, x=63.5, y=88.9)
    column(d, con, 177.8, 45.72, [
        ("FB", "600R@100MHz", FB0603, "CTRL", ["KCLK_C", "KCLK"]),
        ("FB", "600R@100MHz", FB0603, "CTRL", ["KDAT_C", "KDAT"]),
        ("FB", "600R@100MHz", FB0603, "CTRL", ["+5V_C", "+5V_AMIGA"]),
        ("FB", "600R@100MHz", FB0603, "A500", ["RESET_C", "AMIGA_RESET"]),
    ])
    column(d, con, 279.4, 45.72, [
        ("R", "22", R0603, "A500", ["PWR_LED", "PWR_LED_R"]),
        ("LED", "red", LED0603, "A500", ["PWR_LED_R", "PWR_LED_M"]),
        ("LED", "red", LED0603, "A500", ["PWR_LED_M", "GND"]),
        ("R", "22", R0603, "A500", ["DRV_LED", "DRV_LED_R"]),
        ("LED", "green", LED0603, "A500", ["DRV_LED_R", "DRV_LED_M"]),
        ("LED", "green", LED0603, "A500", ["DRV_LED_M", "GND"]),
    ])
    con.notes.append((20.32, 22.86,
                      "A500: 8-pin cable to the mainboard as on the original controller (KCLK, KDAT, /RESET, +5V, n/c, GND,\n"
                      "power LED, drive LED).  The two LED pairs light the A500 case's power and drive windows.\n"
                      "A2000/A3000/A4000: 4-pin cable, KCLK, KDAT, +5V, GND.  Its pin order is provisional until the\n"
                      "A2000 keyboard's header has been measured (docs/A1200_keyboard_matrix.txt, A2000 section)."))
    return d


# --------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------
def header(file_uuid: str, paper: str, title: str, page_comment: str) -> list[str]:
    return [
        "(kicad_sch",
        "\t(version 20231120)",
        '\t(generator "eeschema")',
        '\t(generator_version "8.0")',
        f'\t(uuid "{file_uuid}")',
        f'\t(paper "{paper}")',
        "\t(title_block",
        f"\t\t(title {quote(title)})",
        '\t\t(rev "A")',
        '\t\t(company "OpenMitsumi")',
        f"\t\t(comment 1 {quote(page_comment)})",
        '\t\t(comment 2 "Generated by scripts/generate_open_mitsumi_sch.py - do not edit by hand")',
        "\t)",
    ]


def label_lines(sheet: Sheet, part: Part, pin: Pin, net: str, is_global: bool) -> str:
    x, y = part.pin_xy(pin)
    angle = 180 if pin.side == "L" else 0
    key = uid(sheet.name, part.ref, pin.number, "label")
    if is_global:
        justify = "right" if angle == 180 else "left"
        return (f"\t(global_label {quote(net)}\n\t\t(shape passive)\n\t\t(at {fmt(x)} {fmt(y)} {angle})\n"
                f"\t\t(fields_autoplaced yes)\n\t\t(effects (font (size 1.27 1.27)) (justify {justify}))\n"
                f'\t\t(uuid "{key}")\n'
                f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {fmt(x)} {fmt(y)} 0) {FONT_HIDE})\n\t)')
    justify = "right bottom" if angle == 180 else "left bottom"
    return (f"\t(label {quote(net)} (at {fmt(x)} {fmt(y)} {angle}) (fields_autoplaced yes) "
            f'(effects (font (size 1.27 1.27)) (justify {justify})) (uuid "{key}"))')


def symbol_instance(sheet: Sheet, part: Part, root_uuid: str, sheet_uuid: str) -> str:
    sym = part.symbol
    x, y = snap(part.x), snap(part.y)
    rx, ry = sym.ref_at
    vx, vy = sym.value_at
    props = [
        ("Reference", part.ref, (x + rx, y - ry), FONT),
        ("Value", part.value, (x + vx, y - vy), FONT),
        ("Footprint", part.footprint, (x, y), FONT_HIDE),
        ("Datasheet", "", (x, y), FONT_HIDE),
        ("Description", sym.description, (x, y), FONT_HIDE),
        ("Variant", part.variant, (x, y), FONT_HIDE),
    ]
    if part.mpn:
        props.append(("MPN", part.mpn, (x, y), FONT_HIDE))
    if part.note:
        props.append(("Note", part.note, (x, y), FONT_HIDE))
    out = [
        "\t(symbol",
        f'\t\t(lib_id {quote("OpenMitsumi:" + sym.name)})',
        f"\t\t(at {fmt(x)} {fmt(y)} 0)",
        "\t\t(unit 1)",
        "\t\t(exclude_from_sim no)",
        f"\t\t(in_bom {'yes' if not part.dnp else 'no'})",
        "\t\t(on_board yes)",
        f"\t\t(dnp {'yes' if part.dnp else 'no'})",
        f'\t\t(uuid "{uid(sheet.name, part.ref)}")',
    ]
    for key, value, (px, py), eff in props:
        out.append(f"\t\t(property {quote(key)} {quote(value)} (at {fmt(px)} {fmt(py)} 0) {eff})")
    for p in sym.pins:
        out.append(f'\t\t(pin {quote(p.number)} (uuid "{uid(sheet.name, part.ref, "pin", p.number)}"))')
    out.append(f'\t\t(instances (project "{PROJECT}" (path "/{root_uuid}/{sheet_uuid}" '
               f'(reference {quote(part.ref)}) (unit 1))))')
    out.append("\t)")
    return "\n".join(out)


def text_note(sheet: Sheet, x: float, y: float, text: str, index: int) -> str:
    return (f"\t(text {quote(text)} (exclude_from_sim no) (at {fmt(snap(x))} {fmt(snap(y))} 0) "
            f'(effects (font (size 1.27 1.27)) (justify left top)) (uuid "{uid(sheet.name, "note", index)}"))')


def write_sheet(sheet: Sheet, page: int, root_uuid: str, global_nets: set[str]) -> str:
    sheet_uuid = uid("sheet", sheet.name)
    out = header(uid("file", sheet.name), sheet.paper, f"OpenMitsumi Rev.A - {sheet.title}",
                 f"Sheet {sheet.name}, page {page}")
    used = []
    for part in sheet.parts:
        if part.symbol.name not in used:
            used.append(part.symbol.name)
    syms = {p.symbol.name: p.symbol for p in sheet.parts}
    out.append("\t(lib_symbols")
    out += [syms[name].lib() for name in sorted(used)]
    out.append("\t)")
    for i, (x, y, text) in enumerate(sheet.notes):
        out.append(text_note(sheet, x, y, text, i))
    for part in sheet.parts:
        out.append(symbol_instance(sheet, part, root_uuid, sheet_uuid))
    for part in sheet.parts:
        for pin in part.symbol.pins:
            net = part.nets[pin.number]
            if net is None:
                x, y = part.pin_xy(pin)
                out.append(f'\t(no_connect (at {fmt(x)} {fmt(y)}) (uuid "{uid(sheet.name, part.ref, pin.number, "nc")}"))')
            else:
                out.append(label_lines(sheet, part, pin, net, net in global_nets))
    out.append(")")
    return "\n".join(out) + "\n"


VARIANT_TABLE = (
    "OpenMitsumi Rev.A: one replacement PCB for the Amiga A500, A1200, A2000, A3000 and A4000 Mitsumi keyboards.\n"
    "\n"
    "Fit the parts whose Variant field is listed for the model:\n"
    "  A1200              ALL + A1200            matrix and tail only, scanned by the A1200 motherboard\n"
    "  A500               ALL + CTRL + A500      ESP32-S3 controller, A500 8-pin cable, power/drive LEDs\n"
    "  A2000/A3000/A4000  ALL + CTRL + BIGBOX    ESP32-S3 controller, 4-pin cable\n"
    "\n"
    "Every controller build also offers USB HID over USB-C.  Parts marked DNP are optional in every build.\n"
    "This schematic is generated by scripts/generate_open_mitsumi_sch.py and checked by\n"
    "scripts/verify_open_mitsumi_sch.py; edit the generator, not these files."
)


def write_root(design: Design, root_uuid: str) -> str:
    out = header(root_uuid, "A4", "OpenMitsumi Rev.A - Amiga keyboard controller", "Root sheet")
    out.append("\t(lib_symbols)")
    out.append(f"\t(text {quote(VARIANT_TABLE)} (exclude_from_sim no) (at 15.24 20.32 0) "
               f'(effects (font (size 1.27 1.27)) (justify left top)) (uuid "{uid("root", "note")}"))')
    for i, sheet in enumerate(design.sheets):
        x, y = 15.24 + (i % 3) * 91.44, 101.6 + (i // 3) * 40.64
        w, h = 76.2, 25.4
        out += [
            "\t(sheet",
            f"\t\t(at {fmt(x)} {fmt(y)})",
            f"\t\t(size {fmt(w)} {fmt(h)})",
            "\t\t(fields_autoplaced yes)",
            "\t\t(stroke (width 0.1524) (type solid))",
            "\t\t(fill (color 0 0 0 0.0000))",
            f'\t\t(uuid "{uid("sheet", sheet.name)}")',
            f'\t\t(property "Sheetname" {quote(sheet.name)} (at {fmt(x)} {fmt(y - 0.7112)} 0) '
            "(effects (font (size 1.27 1.27)) (justify left bottom)))",
            f'\t\t(property "Sheetfile" {quote(sheet.file)} (at {fmt(x)} {fmt(y + h + 0.5876)} 0) '
            "(effects (font (size 1.27 1.27)) (justify left top)))",
            f'\t\t(instances (project "{PROJECT}" (path "/{root_uuid}" (page "{i + 2}"))))',
            "\t)",
        ]
    out += ["\t(sheet_instances", '\t\t(path "/" (page "1"))', "\t)", ")"]
    return "\n".join(out) + "\n"


def write_project(design: Design, root_uuid: str) -> str:
    import json
    sheets = [[root_uuid, "Root"]] + [[uid("sheet", s.name), s.name] for s in design.sheets]
    project = {
        "meta": {"filename": f"{PROJECT}.kicad_pro", "version": 1},
        "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
        "sheets": sheets,
        "text_variables": {},
        "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "boards": [],
    }
    return json.dumps(project, indent=2) + "\n"


def check_design(design: Design) -> None:
    """Fail early on mistakes the verifier would also catch."""
    refs = [p.ref for s in design.sheets for p in s.parts]
    dup = sorted({r for r in refs if refs.count(r) > 1})
    if dup:
        raise SystemExit(f"duplicate references: {dup}")
    nets = [n for n, _ in GPIO.values()]
    if len(nets) != len(set(nets)):
        raise SystemExit("a net is assigned to two GPIO")
    bad = [pad for pad, (_, direction) in GPIO.items() if pad in STRAPPING and direction == "in" and pad != "IO0"]
    if bad:
        raise SystemExit(f"strapping pins used as inputs: {bad}")
    unknown = set(GPIO) - set(WROOM_PINS.values())
    if unknown:
        raise SystemExit(f"GPIO not on the module: {sorted(unknown)}")
    for s in design.sheets:
        for p in s.parts:
            if p.variant not in VARIANTS:
                raise SystemExit(f"{p.ref}: unknown variant {p.variant}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()

    design = build_design()
    check_design(design)
    sheets_of: dict[str, set[str]] = defaultdict(set)
    for s in design.sheets:
        for p in s.parts:
            for net in p.nets.values():
                if net:
                    sheets_of[net].add(s.name)
    global_nets = {n for n, where in sheets_of.items() if len(where) > 1}

    out_dir = args.root / "hardware" / "kicad" / PROJECT
    out_dir.mkdir(parents=True, exist_ok=True)
    root_uuid = uid("file", "root")
    files = {f"{PROJECT}.kicad_sch": write_root(design, root_uuid),
             f"{PROJECT}.kicad_pro": write_project(design, root_uuid)}
    for page, sheet in enumerate(design.sheets, start=2):
        files[sheet.file] = write_sheet(sheet, page, root_uuid, global_nets)
    for name, text in files.items():
        (out_dir / name).write_text(text, encoding="utf-8", newline="\n")

    parts = sum(len(s.parts) for s in design.sheets)
    print(f"Wrote {out_dir} ({len(design.sheets)} sheets, {parts} symbols, {len(sheets_of)} nets)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
