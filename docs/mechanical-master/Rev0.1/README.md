# OpenMitsumi Mechanical Master

## Revision 0.1

Status: **Measured draft - not released for PCB production**

This revision records measurements from a physical Mitsumi A619B membrane and
provides a 1:1 verification PDF.

## Coordinate system

- Origin: `DAT-001`, lower-left point of the finished membrane outline
- Positive X: right
- Positive Y: up
- Unit: millimetres

## Master dimensions

| Specification | Value | Status |
|---|---:|---|
| MS-001 overall width | 441.0 mm | Measured |
| MS-002 overall height | 135.0 mm | Measured to 1 mm resolution |
| MS-003 original material thickness | 0.4-0.6 mm | User measurement |
| MS-004 measured holes | 31 | Recorded |
| MS-005 measured key centres | 10 | Recorded |
| MS-006 connector reference points | 3 | Recorded |

## Files

- `OpenMitsumi_Mechanical_Master_Rev0.1_1to1.pdf`
- `OpenMitsumi_Mechanical_Master_Rev0.1_points.csv`
- `OpenMitsumi_Mechanical_Master_Measurements_Rev0.1.xlsx`

## Printing

Print at 100% / actual size. Disable fit-to-page and scaling. Confirm the
100.0 x 20.0 mm calibration rectangle before comparing the print to a membrane.

## Limitations

The reference image originates from a mapping project marked as unsuitable for
direct PCB production. Only the explicitly measured points in the CSV/XLSX
should be treated as OpenMitsumi Rev.0.1 measurement data.

The complete outline, radii, contact geometry and mechanical keep-outs have not
yet been fully measured. Gerber files must not be generated from Rev.0.1.
