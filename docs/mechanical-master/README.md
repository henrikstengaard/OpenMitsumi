# Mechanical Master

## Mechanical Master Spreadsheet

A dedicated Excel workbook was created.

Coordinate system:

- DAT-001 = (0,0)
- X increases to the right
- Y increases upwards
- Units: millimetres

Reference groups include:

- DAT (datum points)
- OUT (outline points)
- HOL (mounting holes)
- CON (connector)
- KEY (key centres)
- KOS (keep-out areas)
- LED
- CHK (control measurements)

The workbook also includes:

- documentation
- measurement instructions
- revision tracking
- Measurement Work

The Mechanical Master gradually evolved through several revisions.

Measured items now include:

- all 31 mounting holes
- connector geometry
- connector reference points
- almost every key centre
- datum points
- LED position

Coordinates were refined over several iterations.

## Mechanical Master Revisions

Several revisions of the Mechanical Master were produced.

These included:

- updated spreadsheets
- CSV exports
- PDF control drawings
- DXF exports

- The PDFs were intended for:

- 1:1 printing
- visual inspection
- dimensional verification
- comparison against the original membrane
- PDF Development

Several generations of control PDFs were created.

Features included:

- 10 mm grid
- calibration rectangle
- datum points
- connector references
- hole positions
- key centres
- reference IDs
- audit tables

## Current Mechanical Master

The latest Mechanical Master currently contains:

| Type | Count |
|---|---|
| DAT |	4 |
| CON | 3 |
| OUT | 1 |
| HOL | 31 |
| KEY | 98 |
| LED | 1 |
| Total | 138 |

Status distribution:

- 1 Fixed
- 118 Measured
- 19 Verified

Only rows marked:

- Fixed
- Measured
- Verified

are included in generated outputs.

Rows marked Not measured are intentionally excluded.

## DXF Export

DXF files were generated for use in KiCad.

The DXF currently contains:

point references
circles
hole locations
labels
reference layers

However, it is considered a reference DXF, not a production-ready PCB outline.

The outer rectangle currently represents only a reference envelope and should not yet be imported directly as the final Edge.Cuts.

## Future Direction

The project has now reached a point where a simple DXF is no longer considered the ideal mechanical reference.

Instead, the next milestone is planned to be a complete:

Mechanical Master.kicad_pcb

This KiCad project is intended to become the official mechanical reference for OpenMitsumi.

It is planned to include:

accurate Edge.Cuts outline
all mounting holes as proper NPTH holes
complete connector geometry
all key centres
datum points
documentation layers
reference IDs
locked mechanical objects
user layers for alignment and verification

Future PCB revisions will be built directly on top of this mechanical master.

## Automation

A Python-based workflow has been developed to automatically generate project artifacts from the Mechanical Master Excel workbook.

The generator is intended to:

- read the Mechanical Master Excel file
- include all points marked:
  - Fixed
  - Measured
  - Verified
- generate:
  - control PDFs
  - CSV exports
  - DXF files
  - audit reports

The objective is that all mechanical documentation can be regenerated automatically whenever the spreadsheet is updated.

## Printing

Print at 100% / actual size. Disable fit-to-page and scaling. Confirm the
100.0 x 20.0 mm calibration rectangle before comparing the print to a membrane.