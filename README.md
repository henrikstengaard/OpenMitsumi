# OpenMitsumi

Open-source replacement electronics and firmware for Commodore Amiga Mitsumi
keyboards.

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
[Mechanical Master Rev.0.1](docs/mechanical-master/Rev0.1/README.md).

Rev.0.1 includes 31 measured holes, three connector reference points, ten
measured key centres and a printable 1:1 verification PDF.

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
