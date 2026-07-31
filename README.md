# OpenMitsumi

The OpenMitsumi project goal is to create a completely open-source replacement controller PCB for Commodore Amiga Mitsumi keyboards while preserving full compatibility with the original membrane and mechanical construction.

> Project status: early mechanical measurement and verification.

## Goals

- Preserve the original Mitsumi keyboard mechanism and keycaps
- Support Amiga A500, A2000, A3000 and A4000 keyboard interfaces
- Provide USB HID through USB-C
- Use an ESP32-S3 with configurable key mapping, diagnostics and firmware update
- Store profiles, remapping, macros and settings in non-volatile memory
- Publish complete KiCad, firmware and manufacturing files as open source

## Current milestone

The current deliverable is the
[Mechanical Master Rev.0.1](docs/mechanical-master/README.md).

Rev.0.1 includes 31 measured holes, three connector reference points, ten
measured key centres and a printable 1:1 verification PDF.

## Mechanical Master

The main focus is to creating a Mechanical Master, which serves as the mechanical reference for the project by comparing it against an original Commodore Mitsumi membrane MITSUMI A-500(E)56 A619B.

## Repository layout

```text
assets/
docs/
  mechanical-master/
hardware/
  kicad/
  gerber/
firmware/
  esp-idf/
```

## Production warning

No Gerber files have been released. The current geometry is a measured draft
and must be physically verified before PCB production.

## Project

Keeping classic Amiga keyboards alive.
