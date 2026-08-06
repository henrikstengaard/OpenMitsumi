# open-mitsumi

A two layer KiCad board that clones the original Amiga 500 keyboard membrane.

Every feature is generated from the two cleaned renderings in
`docs/a500-keyboard-membrane/` - nothing in the board file is drawn by hand.

| | |
|---|---|
| Outline | 441.0 x 134.9 mm |
| Layers | 2 (F.Cu, B.Cu) |
| Material | FR-4 |
| Thickness | 0.6 mm |
| Finish | ENIG (the contacts are bare, exposed copper otherwise) |
| Track width | 0.30 mm, uniform |
| Vias | 125, 0.4 mm drill / 0.8 mm pad |
| Key contacts | 98 pairs, 3.9 x 2.6 mm, uniform, rotated 45 deg |
| LED contacts | 1 pair (caps lock), same size |
| Key legends | F.SilkS, at each key centre, rotated 45 deg to fit the gap between the contacts |
| Tail connector | 31 gold fingers, 0.7 x 4.1 mm, 1.25 mm pitch |
| Mounting holes | 31 NPTH: 28 x 6.6 mm, 1 x 3.5 mm, 2 x 8.35 x 6.4 mm oval |
| Nets | 31, one per tail connector pin |

![preview](open-mitsumi-preview.png)

## How the artwork maps onto the board

`a500-keyboard-membrane-front.png` and `-back.png` are 3125 x 956 px and cover
the complete outline, so one pixel is 0.1411 mm. The back rendering is drawn as
seen *from the back* and is mirrored on import; the two silhouettes then agree
to within 0.3 % of their area.

| Colour | Meaning |
|---|---|
| dark green | bare board |
| light green | copper track |
| yellow | exposed contact / connector finger |
| transparent, small | via |
| transparent, large | mounting hole |
| transparent, outside | beyond the board outline |

Copper is separated from bare board by projecting each pixel onto the
board-to-copper colour axis and requiring a small perpendicular residual. A
plain brightness threshold also picks up the one pixel colour fringe the
renderer left along the connector fingers, which would short all 31 pins
together.

Key names come from
`docs/mechanical-master/OpenMitsumi_Mechanical_Master_Measurements_Rev0.7.xlsx`;
they are matched to the extracted contact pairs by position. Two contact pairs
have no name in the mechanical master and are left as `KEY65` and `KEY72`.

## Key legends

Each key and the caps lock LED carries its name in white silkscreen on
`F.SilkS`, centred on the key.

The two contacts of a key sit on one diagonal, so the free corridor runs along
the other one - the legend is rotated 45 degrees into that corridor, clockwise
for 98 of them and anti-clockwise for the one key (caps lock) whose contacts
are built the other way round.

Legends are 1.2 mm nominal and are shrunk in 0.05 mm steps until they clear
all exposed contact copper by 0.25 mm and stop overlapping their neighbours.
Only the caps lock LED needs it, at 0.9 mm.

## Vias

Both renderings draw a via as a land about 5 px (0.7 mm) across. Thinning a
land like that produces a *ring* - a small closed squiggle of track around
every via, most visible on the back side. The land is therefore cut out of the
copper before thinning, and each incoming track is anchored to the exact via
centre instead. The round 0.8 mm via pad covers that area anyway.

The effect on the back side, which is nothing but via-to-via jumpers:
171 segments before, 77 after, with the median jumper now 10.3 mm of straight
track instead of a chain of sub-millimetre fragments.

## Deliberate differences from the artwork

The source is a drawing, not a fabrication master, so a few things are
normalised to make the board crisp and manufacturable:

* All tracks get one width (0.30 mm). The artwork varies between roughly
  0.14 mm and 0.42 mm, and is thinner on the back than on the front.
* All key and LED contacts get one size (3.9 x 2.6 mm, measured
  3.859 +/- 0.049 x 2.583 +/- 0.051 mm) and snap to a 45 degree rotation.
* Connector fingers get one size and an exact 1.25 mm pitch (measured
  1.2536 mm).
* Mounting holes get one diameter per class (measured 6.575 +/- 0.011 mm for
  the 28 large ones).
* Track centre lines are snapped to 0, 45 and 90 degrees where the fitted
  direction is within 14 degrees of it; 97 % of all segments come out exactly
  octilinear, and the remaining 1 % of copper length deviates by under a
  degree.
* The via lands are removed and replaced by round KiCad vias (see above).
* The outer corners are filleted R2.0, the step fillet R1.5, the tail base
  R1.0 and the tail tip R0.5. The artwork has sharp inside corners at the tail
  base, which no fabricator can route.
* The outer edges are pinned to exactly 0 / 441.0 / 0 / 134.9 mm; the render
  has a one pixel (0.14 mm) transparent border.
* Copper islands that reach neither a pad nor a via are dropped - they are
  render fringe along the outline and the larger holes, not real conductors.
* The key legends are an addition; the original membrane has no silkscreen.

## Regenerating

```
python scripts/generate_open_mitsumi_pcb.py            # rewrite the board
python scripts/generate_open_mitsumi_pcb.py --report   # measurements only
python scripts/verify_open_mitsumi_pcb.py --preview    # check it, redraw the preview
```

Requires `numpy`, `opencv-python` and `pillow`. Output is deterministic: UUIDs
are derived from a fixed namespace, so re-running produces an identical file.

## What the verifier checks

`scripts/verify_open_mitsumi_pcb.py` parses the board back in and asserts,
among other things:

* the stack-up adds up to 0.6 mm of FR-4 with exactly two copper layers
* the outline is exactly 441.0 x 134.9 mm and all copper is inside it
* one track width, one via size, one contact size, one finger pitch
* every key carries exactly one 45 degree silkscreen legend, and no legend
  overlaps exposed copper or another legend
* no track fragment is buried inside a via land
* every connector finger is on its own net and no key shorts its two contacts
* minimum copper gap between different nets (currently 0.264 mm)
* the *geometric* netlist: it re-derives connectivity from the copper shapes
  and requires that it matches the declared nets exactly - no island bridges
  two nets, and no net is split into several islands

## Status and caveats

This is a reference reconstruction derived from images. It is **not** a
fabrication-approved OpenMitsumi design.

* Dimensions inherit the accuracy of the source rendering, roughly +/- 0.15 mm.
  Cross-check against the mechanical master before ordering.
* `open-mitsumi.kicad_sch` is an empty placeholder so the project opens. The
  board carries its own netlist; do not run "Update PCB from Schematic".
* The footprints are defined inline in the board file, so no library needs to
  be installed.
