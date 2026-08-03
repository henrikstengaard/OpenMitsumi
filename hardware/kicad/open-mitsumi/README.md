# Open Mitsumi KiCad project

This directory contains an image-derived KiCad reconstruction generated from:

- `docs/a500-replacement-membrane/a500-replacement-membrane-front.png`
- `docs/a500-replacement-membrane/a500-replacement-membrane-back.png`

Regenerate it from the repository root with:

```powershell
python .\scripts\generate_a500_photo_clone.py
```

The generator uses the published board dimensions and stack-up:

- Board size: 441.0 x 134.9 mm
- Board thickness: 0.6 mm
- Copper layers: 2
- Connector: 31 fingers at approximately 1.27 mm pitch
- Image scale: approximately 0.141 mm per pixel

The KiCad board includes:

- image-derived `Edge.Cuts`
- 198 front contact pads grouped into 99 contact pairs
- 31 connector fingers
- 30 non-plated mechanical holes and one plated alignment hole
- narrow front-copper matrix traces
- 60 exposed back-copper jumper shapes
- image-visible via drill marks

## Verification Status

This is a reconstruction from raster renders, not the original CAD or Gerber
data. Copper covered by text, mask, or other artwork cannot be recovered with
certainty. The generated PCB is therefore a mechanical and routing reference,
not a fabrication-approved replacement. Verify every connector-to-contact
continuity, hole diameter, clearance, and board fit against an original
membrane before ordering hardware.

The generated board deliberately carries no schematic-derived nets. Copper is
emitted as editable KiCad segments on net 0, and contacts are editable pads.
