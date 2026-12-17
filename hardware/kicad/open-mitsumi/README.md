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

`open-mitsumi-preview.png` is drawn on exactly the same pixel grid as the
source artwork - 3125 x 956 px covering the same 441.0 x 134.9 mm - so the two
can be flicked between, subtracted, or printed on top of each other. The
outline currently overlays the artwork to an IoU of 0.9965.

That grid is exactly 180 dpi, and the preview is tagged as such: **print it at
100 % and it comes out 1:1** against a real membrane. Beware that the source
PNGs are tagged 72 dpi (a GIMP default that does not match their geometry), so
printing *those* at 100 % gives a 2.5x oversized sheet - print them at 40 %, or
override the resolution to 180 dpi.

Top copper is red, bottom copper green, contacts and fingers gold, and bottom
copper is drawn underneath the top layer as it appears in a real top view.

## Control print

`open-mitsumi-preview.pdf` is a vector, true 1:1 control print:

* **page 1** - the whole board on one 461 x 167 mm sheet, for a plotter or a
  large-format printer
* **pages 2-3** - A4 landscape tiles, 240 mm of board each with 39 mm of
  overlap, so a normal printer can do it in two sheets that are taped together

Every page carries a 10 mm grid aligned to the board origin, and each tile
carries a red `CALIBRATION 100.0 x 20.0 mm` box - measure it after printing to
confirm the driver did not rescale. This is the same layout the mechanical
master control PDFs use.

Because it is vector, the printed geometry *is* the board geometry rather than
a resampled image; it stays crisp at any zoom and the file is smaller than the
PNG. Spot checks land within 0.0001 mm of the nominal board coordinates.

## Physical overlay verification

The 1:1 PDF has been printed and verified against an original A500 membrane by
placing the membrane directly over the control print. The following generated
KiCad features align with the original membrane:

* all key positions
* all mounting holes
* all vias
* all edge-connector contacts

This confirms the physical placement represented by the KiCad project. It does
not by itself approve the board for fabrication; electrical behaviour,
materials and the manufacturing output still require production validation.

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
they are matched to the extracted contact pairs by position. The extra contacts
beside Return and left Shift are labelled `RETURN_A` and `LSHIFT_A`; the main
contacts are labelled `RETURN_B` and `LSHIFT_B`.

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
  1.2536 mm), and the array is centred on the tail rather than on its measured
  centroid. The artwork sits 0.13 mm off centre, which leaves visibly
  different margins at the two ends; centred it is 0.650 mm at both.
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
python scripts/verify_open_mitsumi_pcb.py              # check it
python scripts/verify_open_mitsumi_pcb.py --preview    # also redraw the PNG and PDF
```

Requires `numpy`, `opencv-python` and `pillow`; the PDF additionally needs
`reportlab` and is skipped with a note if it is missing. Output is
deterministic: UUIDs come from a fixed namespace and the PDF is written in
reportlab's invariant mode, so re-running produces identical files.

## What the verifier checks

`scripts/verify_open_mitsumi_pcb.py` parses the board back in and asserts,
among other things:

* the stack-up adds up to 0.6 mm of FR-4 with exactly two copper layers
* the outline is exactly 441.0 x 134.9 mm and all copper is inside it
* one track width, one via size, one contact size, one finger pitch, and equal
  margins from the tail edge to the first and last finger
* every key carries exactly one 45 degree silkscreen legend, and no legend
  overlaps exposed copper or another legend
* no track fragment is buried inside a via land
* no track starts and ends on the same pad or via, and no two tracks connect
  the same pair of terminals - both catch the doubled-up tracks that a forked
  skeleton can produce where a trace meets a pad
* every connector finger is on its own net and no key shorts its two contacts
* every key's two connector nets match the matrix in
  `docs/A500_keyboard_schematic_nocash.txt`
* minimum copper gap between different nets (currently 0.264 mm)
* the *geometric* netlist: it re-derives connectivity from the copper shapes
  and requires that it matches the declared nets exactly - no island bridges
  two nets, and no net is split into several islands
* the preview matches the artwork's pixel grid, is tagged 180 dpi, and its
  outline overlays the artwork
* the PDF page sizes: a 1:1 overview page plus A4 tiles that between them
  cover the full board width

## Status and caveats

This is a reference reconstruction derived from images. Its feature placement
has been physically verified against an original A500 membrane, but it is
**not** a fabrication-approved OpenMitsumi design.

* Dimensions inherit the accuracy of the source rendering, roughly +/- 0.15 mm.
  The successful membrane overlay validates placement at control-print
  resolution; cross-check critical manufacturing dimensions before ordering.
* `open-mitsumi.kicad_sch` is an empty placeholder so the project opens. The
  board carries its own netlist (nets `CON01`-`CON31`, one per tail finger);
  do not run "Update PCB from Schematic". The electrical design of the
  replacement board, with logical net names, lives in
  [`../openmitsumi-reva/`](../openmitsumi-reva/README.md).
* The footprints are defined inline in the board file, so no library needs to
  be installed.
