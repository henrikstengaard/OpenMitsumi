#!/usr/bin/env python3
"""Check the generated OpenMitsumi Rev.A schematic.

Parses ``hardware/kicad/openmitsumi-reva/*.kicad_sch`` back in, rebuilds the
netlist from the files alone (pin positions from the embedded symbols, net
names from the labels sitting on the pin ends), and checks:

    * the hierarchy resolves: every sheet file exists, instance paths match
    * every pin ends in exactly one label or a no-connect flag, no label or
      flag is left floating, no two pins share a point, there are no wires
    * every net has at least two pins, every symbol has a reference,
      footprint and a known Variant
    * the key matrix: every contact closes the row/column pair of the A500
      matrix, and the A1200 tail carries A1200_TAIL_SIGNALS
    * with only ALL + A1200 fitted, the matrix touches nothing but the
      contacts and the tail; everything else on a matrix net is controller-only
    * every row and column reaches the ESP32 through exactly one series
      resistor, every modifier the TCA9555
    * no ESP32 or TCA9555 pin is on a 5 V or matrix net, and no GPIO carries
      two signals
    * the cable pinouts and the KCLK / KDAT paths
    * in each build (A1200, A500, big-box) every fitted net has two fitted pins
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

from amiga_keyboard import A1200_TAIL_SIGNALS, A1200_TAIL_UNUSED, A500_KEY_NETS, COLUMNS, MODIFIERS, ROWS
from kicad_sexpr import child, children, numbers, parse_sexpr

PROJECT = "openmitsumi-reva"
VARIANTS = {"ALL", "A1200", "CTRL", "A500", "BIGBOX"}
BUILDS = {
    "A1200": {"ALL", "A1200"},
    "A500": {"ALL", "CTRL", "A500"},
    "A2000/A3000/A4000": {"ALL", "CTRL", "BIGBOX"},
}
# Nets that may legitimately end in a single fitted pin in a build.
BUILD_STUBS = {"A2000/A3000/A4000": {"RESET_DRV"}}

MATRIX_NET = {s: s for s in ROWS + COLUMNS + MODIFIERS}
MATRIX_NET.update({"GND": "MOD_COM", "VCC": "CAPS_LED_A", "LED": "CAPS_LED_K"})
MATRIX_NETS = set(MATRIX_NET.values())
FIVE_VOLT = {"+5V_SYS", "+5V_AMIGA", "+5V_C", "VBUS", "KCLK", "KDAT", "KCLK_C", "KDAT_C",
             "AMIGA_RESET", "RESET_C", "PWR_LED", "DRV_LED"} | MATRIX_NETS
A500_CABLE = {"1": "KCLK_C", "2": "KDAT_C", "3": "RESET_C", "4": "+5V_C", "5": None, "6": "GND",
              "7": "PWR_LED", "8": "DRV_LED"}
BIGBOX_CABLE = {"1": "KCLK_C", "2": "KDAT_C", "3": "+5V_C", "4": "GND"}

FAILURES: list[str] = []


def check(ok: bool, message: str) -> None:
    print(f"  [{'ok  ' if ok else 'FAIL'}] {message}")
    if not ok:
        FAILURES.append(message)


def key(x: float, y: float) -> tuple[int, int]:
    return round(x * 1000), round(y * 1000)


def prop(node, name: str) -> str | None:
    for p in children(node, "property"):
        if p[1] == name:
            return p[2]
    return None


class Part:
    def __init__(self, ref, sheet, value, variant, footprint, dnp, lib):
        self.ref, self.sheet, self.value, self.variant = ref, sheet, value, variant
        self.footprint, self.dnp, self.lib = footprint, dnp, lib
        self.pins: dict[str, str | None] = {}
        self.pin_names: dict[str, str] = {}

    def nets(self) -> set[str]:
        return {n for n in self.pins.values() if n}


def load(out_dir: Path):
    root_file = out_dir / f"{PROJECT}.kicad_sch"
    root = parse_sexpr(root_file.read_text(encoding="utf-8"))
    root_uuid = child(root, "uuid")[1]
    sheets = []
    for s in children(root, "sheet"):
        sheets.append((prop(s, "Sheetname"), prop(s, "Sheetfile"), child(s, "uuid")[1]))
    return root_uuid, sheets


def read_sheet(path: Path, name: str, expect_path: str, parts: dict, problems: list[str]):
    """Return {point: pin} and the labels of one sheet; fill ``parts``."""
    sch = parse_sexpr(path.read_text(encoding="utf-8"))
    lib = {}
    for sym in children(child(sch, "lib_symbols"), "symbol"):
        pins = {}
        for unit in children(sym, "symbol"):
            for pin in children(unit, "pin"):
                at = numbers(child(pin, "at"))
                pins[child(pin, "number")[1]] = (at[0], at[1], child(pin, "name")[1])
        lib[sym[1]] = pins
    if children(sch, "wire") or children(sch, "bus"):
        problems.append(f"{name}: contains wires; the generator writes labels only")

    points: dict[tuple[int, int], list[tuple[str, str]]] = defaultdict(list)
    for sym in children(sch, "symbol"):
        lib_id = child(sym, "lib_id")[1]
        at = numbers(child(sym, "at"))
        if len(at) > 2 and at[2] != 0 or child(sym, "mirror"):
            problems.append(f"{name}: {prop(sym, 'Reference')} is rotated or mirrored")
        inst = child(child(child(sym, "instances"), "project"), "path")
        ref = child(inst, "reference")[1]
        if inst[1] != expect_path:
            problems.append(f"{name}: {ref} instance path {inst[1]} != {expect_path}")
        if ref in parts:
            problems.append(f"duplicate reference {ref}")
        dnp = child(sym, "dnp")
        part = Part(ref, name, prop(sym, "Value"), prop(sym, "Variant"), prop(sym, "Footprint"),
                    bool(dnp) and dnp[1] == "yes", lib_id)
        parts[ref] = part
        if lib_id not in lib:
            problems.append(f"{name}: {ref} uses {lib_id}, which is not embedded")
            continue
        for number, (px, py, pname) in lib[lib_id].items():
            part.pins[number] = None
            part.pin_names[number] = pname
            points[key(at[0] + px, at[1] - py)].append((ref, number))

    labels: dict[tuple[int, int], list[tuple[str, str]]] = defaultdict(list)
    for kind in ("label", "global_label", "hierarchical_label"):
        for node in children(sch, kind):
            at = numbers(child(node, "at"))
            labels[key(at[0], at[1])].append((kind, node[1]))
    ncs = {key(*numbers(child(n, "at"))[:2]) for n in children(sch, "no_connect")}
    return points, labels, ncs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    out_dir = args.root / "hardware" / "kicad" / PROJECT

    print("hierarchy")
    root_uuid, sheets = load(out_dir)
    check(len(sheets) == 6, f"root sheet holds 6 sub-sheets ({len(sheets)})")
    missing = [f for _, f, _ in sheets if not (out_dir / f).is_file()]
    check(not missing, "every sheet file exists" + (f" (missing {missing})" if missing else ""))

    parts: dict[str, Part] = {}
    problems: list[str] = []
    global_names: set[str] = set()
    local_names: dict[str, set[str]] = defaultdict(set)
    pin_count = nc_count = 0
    for name, file, sheet_uuid in sheets:
        points, labels, ncs = read_sheet(out_dir / file, name, f"/{root_uuid}/{sheet_uuid}", parts, problems)
        for point, pins in points.items():
            if len(pins) > 1:
                problems.append(f"{name}: pins {pins} share a point")
            here = labels.get(point, [])
            for ref, number in pins:
                pin_count += 1
                if point in ncs and not here:
                    nc_count += 1
                elif len(here) == 1 and point not in ncs:
                    kind, text = here[0]
                    if kind == "global_label":
                        global_names.add(text)
                        parts[ref].pins[number] = text
                    else:
                        local_names[name].add(text)
                        parts[ref].pins[number] = f"{name}/{text}"
                else:
                    problems.append(f"{name}: {ref} pin {number} has {len(here)} labels"
                                    f"{' and a no-connect' if point in ncs else ''}")
        for point in set(labels) | ncs:
            if point not in points:
                problems.append(f"{name}: label or no-connect at {point} is on no pin")
    clashes = {f"{s}/{n}" for s, names in local_names.items() for n in names if n in global_names}
    check(not problems, f"every one of {pin_count} pins ends in one label or a no-connect ({nc_count} n/c)"
          + ("".join(f"\n         {p}" for p in problems[:12])))
    check(not clashes, "no local label shares a name with a global one" + (f" ({sorted(clashes)})" if clashes else ""))

    # Strip the sheet prefix from local nets for the checks below; the clash
    # check above guarantees that the plain names are unambiguous.
    for p in parts.values():
        p.pins = {n: (v.split("/", 1)[1] if v and "/" in v and v.split("/", 1)[0] in local_names else v)
                  for n, v in p.pins.items()}
    net_pins: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for p in parts.values():
        for number, net in p.pins.items():
            if net:
                net_pins[net].append((p.ref, number))

    print("symbols")
    single = sorted(n for n, pins in net_pins.items() if len(pins) < 2)
    check(not single, f"every one of {len(net_pins)} nets has at least two pins" + (f" ({single})" if single else ""))
    bad_variant = sorted(p.ref for p in parts.values() if p.variant not in VARIANTS)
    check(not bad_variant, f"every one of {len(parts)} symbols has a known Variant" + (f" ({bad_variant})" if bad_variant else ""))
    no_fp = sorted(p.ref for p in parts.values() if not p.footprint)
    check(not no_fp, "every symbol has a footprint" + (f" ({no_fp})" if no_fp else ""))
    unannotated = sorted(p.ref for p in parts.values() if p.ref.endswith("?"))
    check(not unannotated, "every symbol is annotated")

    print("key matrix")
    contacts = {p.value: p for p in parts.values() if p.lib == "OpenMitsumi:MembraneContact"}
    led = [p for p in parts.values() if p.lib == "OpenMitsumi:MembraneLED"]
    expected = {k for k in A500_KEY_NETS if k != "CAPSLOCK_LED"}
    check(set(contacts) == expected, f"{len(contacts)} key contacts, one per A500 key contact")
    wrong = sorted(k for k, p in contacts.items()
                   if k in A500_KEY_NETS and p.nets() != {MATRIX_NET[s] for s in A500_KEY_NETS[k]})
    check(not wrong, "every contact closes its A500 matrix pair" + (f" ({wrong})" if wrong else ""))
    check(len(led) == 1 and led[0].pins.get("2") == "CAPS_LED_A" and led[0].pins.get("1") == "CAPS_LED_K",
          "caps lock LED: anode CAPS_LED_A, cathode CAPS_LED_K")

    tails = [p for p in parts.values() if p.lib == "OpenMitsumi:A1200_Tail_2x17"]
    check(len(tails) == 1, "one A1200 tail connector")
    if tails:
        t = tails[0]
        bad = [n for n, s in A1200_TAIL_SIGNALS.items() if t.pins.get(str(n)) != MATRIX_NET[s]]
        bad += [n for n in A1200_TAIL_UNUSED if t.pins.get(str(n)) is not None]
        check(not bad, "tail pins match A1200_TAIL_SIGNALS, pins 1-3 not connected" + (f" ({bad})" if bad else ""))

    print("A1200 isolation")
    matrix_parts = {p.ref for p in contacts.values()} | {p.ref for p in led} | {p.ref for p in tails}
    leaks, uncovered = [], []
    for net in sorted(MATRIX_NETS):
        for ref, number in net_pins.get(net, []):
            p = parts[ref]
            if ref in matrix_parts:
                continue
            if p.variant in BUILDS["A1200"]:
                leaks.append(f"{net}:{ref}")
            if p.variant not in ("CTRL", "A500", "BIGBOX"):
                uncovered.append(f"{net}:{ref}")
    check(not leaks, "with ALL + A1200 fitted the matrix nets reach only contacts and the tail"
          + (f" ({leaks})" if leaks else ""))
    check(not uncovered, "every other part on a matrix net is controller-only")

    print("controller")
    esp = [p for p in parts.values() if p.value.startswith("ESP32-S3")]
    tca = [p for p in parts.values() if p.value == "TCA9555"]
    check(len(esp) == 1 and len(tca) == 1, "one ESP32-S3 module and one TCA9555")
    if esp and tca:
        esp_nets, tca_nets = esp[0].nets(), tca[0].nets()
        unreached = []
        for signal in ROWS + COLUMNS + MODIFIERS:
            target = tca_nets if signal in MODIFIERS else esp_nets
            hops = []
            for ref, number in net_pins.get(signal, []):
                p = parts[ref]
                if p.lib != "OpenMitsumi:R_Pack04":
                    continue
                partner = str(9 - int(number))       # convex array: 1-8, 2-7, 3-6, 4-5
                hops.append(p.pins.get(partner))
            if len(hops) != 1 or hops[0] not in target:
                unreached.append(signal)
        check(not unreached, "every row and column reaches the ESP32, every modifier the TCA9555, "
              "through exactly one series resistor" + (f" ({unreached})" if unreached else ""))
        hot = sorted((esp_nets | tca_nets) & FIVE_VOLT)
        check(not hot, "no ESP32 or TCA9555 pin is on a 5 V or matrix net" + (f" ({hot})" if hot else ""))
        signal_pins = defaultdict(list)
        for number, net in esp[0].pins.items():
            if net and net not in ("GND", "+3V3"):
                signal_pins[net].append(number)
        shared = {n: ps for n, ps in signal_pins.items() if len(ps) > 1}
        check(not shared, f"{len(signal_pins)} ESP32 signals, each on one pin" + (f" ({shared})" if shared else ""))

    print("Amiga interface")
    def on(net, lib, pin_name=None):
        return [r for r, n in net_pins.get(net, [])
                if parts[r].lib == lib and (pin_name is None or parts[r].pin_names[n] == pin_name)]
    for line in ("KCLK", "KDAT"):
        out_pin = "1Y" if line == "KCLK" else "2Y"
        in_pin = "1A" if line == "KCLK" else "2A"
        fb = [r for r in on(line, "OpenMitsumi:FerriteBead") if f"{line}_C" in parts[r].nets()]
        ok = (len(on(line, "OpenMitsumi:74LVC2G07", out_pin)) == 1 and len(on(line, "OpenMitsumi:74LVC2G17", in_pin)) == 1
              and len(fb) == 1)
        check(ok, f"{line}: open-drain driver, Schmitt input and a ferrite bead to the cable")
    check(len(on("AMIGA_RESET", "OpenMitsumi:74LVC1G07", "Y")) == 1, "/RESET is driven open-drain")

    print("cables")
    for value, table in (("A500 keyboard cable", A500_CABLE), ("A2000/A3000/A4000 cable", BIGBOX_CABLE)):
        found = [p for p in parts.values() if p.value == value]
        check(len(found) == 1 and found[0].pins == table, f"{value} pinout")

    print("builds")
    for build, fitted in BUILDS.items():
        counts = defaultdict(int)
        for p in parts.values():
            if p.variant in fitted and not p.dnp:
                for net in p.nets():
                    counts[net] += sum(1 for n in p.pins.values() if n == net)
        stubs = sorted(n for n, c in counts.items() if c < 2 and n not in BUILD_STUBS.get(build, set()))
        n_parts = sum(1 for p in parts.values() if p.variant in fitted and not p.dnp)
        check(not stubs, f"{build}: {n_parts} parts, every fitted net has two fitted pins"
              + (f" ({stubs})" if stubs else ""))

    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) FAILED")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
