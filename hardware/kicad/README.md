# KiCad

The mechanical master is still being refined.

## `openmitsumi-reva/`

The Rev.A electrical schematic of the replacement board: one key matrix for
the A500, A1200, A2000, A3000 and A4000, with the parts fitted per model
selected by a `Variant` field. It is generated and verified by scripts - see
[`openmitsumi-reva/README.md`](openmitsumi-reva/README.md).

## `open-mitsumi/`

A two layer KiCad board that clones the cleaned Amiga 500 keyboard membrane
artwork in `docs/a500-keyboard-membrane/`. It is generated, not hand drawn -
see [`open-mitsumi/README.md`](open-mitsumi/README.md) for how to regenerate
and verify it.

A printed 1:1 preview has been overlaid with an original A500 membrane. The
key positions, mounting holes, vias and edge connector physically align with
the generated KiCad board.

It is a reference reconstruction derived from images, not a
fabrication-approved OpenMitsumi design.
