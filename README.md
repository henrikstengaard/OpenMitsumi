# OpenMitsumi

The OpenMitsumi project goal is to create a completely open-source replacement controller PCB for Commodore Amiga Mitsumi keyboards while preserving full compatibility with the original membrane and mechanical construction.

> Project status: mechanical measurement and physical membrane-overlay verification.

## Goals

- Preserve the original Mitsumi keyboard mechanism and keycaps
- Support Amiga A500, A1200, A2000, A3000 and A4000 keyboards with one PCB:
  - A1200: key matrix and tail connector only, scanned by the A1200 motherboard
  - A500, A2000, A3000, A4000: an on-board ESP32-S3 replaces the original
    6570 keyboard controller and its reset logic
- Provide USB HID through USB-C
- Use an ESP32-S3 with configurable key mapping, diagnostics and firmware update
- Store profiles, remapping, macros and settings in non-volatile memory
- Publish complete KiCad, firmware and manufacturing files as open source

## Current milestone

The current deliverable is the
[Mechanical Master Rev.0.1](docs/mechanical-master/README.md).

Rev.0.1 includes 31 measured holes, three connector reference points, ten
measured key centres and a printable 1:1 verification PDF.

## Rev.A schematic

[`hardware/kicad/openmitsumi-reva/`](hardware/kicad/openmitsumi-reva/README.md)
holds the generated and verified Rev.A electrical schematic: the shared key
matrix, the A1200 tail, the ESP32-S3 controller with USB-C, the open-drain
KCLK/KDAT interface, and the A500 and big-box cables. A `Variant` field on
every part selects the build for each model.

The A1200 membrane matrix turned out to be the A500 matrix, and the A1200
tail is the A500 tail order shifted by three pins
(see [`docs/A1200_keyboard_matrix.txt`](docs/A1200_keyboard_matrix.txt)).

## Mechanical Master

The main focus is to creating a Mechanical Master, which serves as the mechanical reference for the project by comparing it against an original Commodore Mitsumi membrane MITSUMI A-500(E)56 A619B.

## Membrane reconstruction

[`hardware/kicad/open-mitsumi/`](hardware/kicad/open-mitsumi/README.md) is a
two layer, 441.0 x 134.9 mm, 0.6 mm FR-4 KiCad clone of the A500 keyboard
membrane, generated from the cleaned artwork in `docs/a500-keyboard-membrane/`.
It is a reference reconstruction, not a fabrication-approved design.

The generated 1:1 PDF has been printed and checked by placing an original A500
membrane over it. All key positions, mounting holes, vias and edge-connector
contacts align with their locations in the KiCad project.

## Repository layout

```text
assets/
docs/
  a500-keyboard-membrane/
  mechanical-master/
hardware/
  kicad/
    open-mitsumi/
    openmitsumi-reva/
  gerber/
firmware/
  esp-idf/
scripts/
```

## Production warning

No Gerber files have been released. Physical placement has been verified
against an original A500 membrane, but electrical and fabrication validation
is still required before PCB production.

## Project

Keeping classic Amiga keyboards alive.
