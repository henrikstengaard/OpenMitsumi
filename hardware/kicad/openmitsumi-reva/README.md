# openmitsumi-reva

The Rev.A electrical schematic: one replacement PCB for the Mitsumi keyboards
of the Amiga A500, A1200, A2000, A3000 and A4000.

The board is wired like the original membrane matrix. The parts you fit
decide which machine it works in:

| Model | Fit (`Variant` field) | What it does |
|---|---|---|
| A1200 | `ALL` + `A1200` | Matrix and tail only. The A1200 motherboard scans the keys, as with the original membrane. |
| A500 | `ALL` + `CTRL` + `A500` | ESP32-S3 controller speaking the Amiga keyboard protocol, 8-pin A500 cable, power and drive LEDs. |
| A2000 / A3000 / A4000 | `ALL` + `CTRL` + `BIGBOX` | ESP32-S3 controller, 4-pin keyboard cable. |

Every controller build also offers USB HID over USB-C. Parts marked DNP are
optional in every build.

The original controller's MOS 6570-036 / CSG 6571 is a mask-ROM part that is
no longer made. An ESP32-S3 takes its place, together with the 74LS123 /
74LS27 / 555 reset circuit around it: the reset timing, the Ctrl-Amiga-Amiga
reset and the caps lock LED all move into firmware.

## Sheets

| Sheet | Contents | Variant |
|---|---|---|
| `matrix` | 98 key contacts and the caps lock LED. Rows `Y0`-`Y14`, columns `X2`-`X7`, seven modifiers to `MOD_COM`, LED between `CAPS_LED_A` and `CAPS_LED_K`. No diodes. | `ALL` |
| `tail_a1200` | A1200 membrane tail, 2 x 17 pads at 2.54 mm | `A1200` |
| `matrix_if` | 330R series arrays between the matrix and the controller, TCA9555 I/O expander for the modifiers, caps LED driver, 0R links for the modifier common and LED supply | `CTRL` |
| `mcu` | ESP32-S3-WROOM-1-N8, USB-C with ESD protection and CC resistors, Schottky OR of USB and Amiga +5V, AP2112K 3.3 V LDO, reset / boot buttons, UART header | `CTRL` |
| `amiga_if` | KCLK / KDAT: 74LVC2G07 open-drain drivers and 74LVC2G17 Schmitt inputs, 5 V tolerant both ways. `/RESET` open-drain driver for the A500. | `CTRL`, `A500` |
| `connectors` | A500 8-pin cable and LEDs, big-box 4-pin cable, ferrite beads | `A500`, `BIGBOX`, `CTRL` |

### Keeping the A1200 build clean

On an A1200 the matrix belongs to the motherboard, so nothing on this board may
load it. Every matrix line reaches the controller through a series resistor
array. The modifier common (`MOD_COM`, tail pin 33) and the LED supply
(`CAPS_LED_A`, tail pin 12) reach `GND` and `+5V_SYS` through 0R links. All of
these are `CTRL` parts, so on an A1200 build the matrix nets touch only the key
contacts and the tail. The verifier checks this.

### The A1200 tail

`docs/A1200_keyboard_matrix.txt` derives the A1200 pinout from the membrane
artwork (`scripts/extract_a1200_matrix.py`). The A1200 matrix is the A500
matrix. Tail pins 4-34 carry the A500 31-pin tail order shifted by three,
and pins 1-3 are not connected. The pin numbering and the LED polarity still
need confirming on real hardware.

## GPIO budget

ESP32-S3-WROOM-1-**N8**: no octal PSRAM, so GPIO35-37 are free.

| Signal | GPIO | Direction |
|---|---|---|
| `Y0`-`Y12` (rows) | IO1, IO2, IO4-IO14 | open-drain out |
| `Y13`, `Y14` (rows) | IO3, IO46 | open-drain out |
| `X2`-`X7` (columns) | IO15, IO16, IO17, IO18, IO21, IO47 | in, pull-up |
| `KCLK_OUT` / `KCLK_IN` | IO48 / IO35 | out / in |
| `KDAT_OUT` / `KDAT_IN` | IO36 / IO37 | out / in |
| `I2C_SDA` / `I2C_SCL` / `IOX_INT` | IO38 / IO39 / IO40 | TCA9555 |
| USB D- / D+ | IO19 / IO20 | native USB |
| `BOOT` | IO0 | button |
| UART TX / RX | TXD0 / RXD0 | debug header |
| spare | IO41, IO42, IO45 | |

The TCA9555 carries the seven modifiers (P00-P06, internal pull-ups), the caps
LED driver (P10) and the A500 reset (P11).

Strapping pins IO3 and IO46 drive only matrix rows. Rows are open-drain with no
pull-up of their own, so they float through reset and cannot change a strap.
IO0 and IO45 carry nothing but the boot button and a spare.

Check the module pin numbers against the Espressif datasheet before layout.

## Open items before layout

* **Big-box cable pin order.** The 4-pin header's order (KCLK, KDAT, +5V,
  GND) is OpenMitsumi's own until the A2000 keyboard's header has been
  measured.
* **A1200 tail.** Confirm the pin numbering and the LED polarity on a real
  A1200 membrane or motherboard.
* **Shared outline.** The A1200 contacts land within 0.55 mm of the A500 ones
  after a pure translation, so one key field serves both. The outline, the
  mounting holes, the tail position and the A500 LED windows still have to be
  merged, and the A2000/A3000/A4000 cases checked.
* **KCLK / KDAT pull-ups.** The 4k7 pull-ups to the Amiga +5V are DNP. The
  Amiga provides its own; fit them only if a host turns out not to.

## Files

All `.kicad_sch` files and `openmitsumi-reva.kicad_pro` are generated: edit
`scripts/generate_open_mitsumi_sch.py`, not the schematic. The symbols are
embedded, so no library needs to be installed.

The schematic is drawn netlist style. Every pin ends in a net label (global
when the net crosses sheets) or a no-connect flag, and there are no wires.
That makes the netlist unambiguous and lets a script verify it.

```
python scripts/generate_open_mitsumi_sch.py    # rewrite the schematic
python scripts/verify_open_mitsumi_sch.py      # check it
python scripts/extract_a1200_matrix.py         # re-derive the A1200 tail from the artwork
```

The output is deterministic: UUIDs come from a fixed namespace, so re-running
produces identical files.

`scripts/verify_open_mitsumi_sch.py` reads the files back without using the
generator and rebuilds the netlist from pin positions and labels. It checks
that:

* the hierarchy resolves, every pin ends in exactly one label or a
  no-connect flag, and no label is left floating
* every key contact closes its A500 matrix pair, and the A1200 tail matches
  `A1200_TAIL_SIGNALS`
* with only `ALL` + `A1200` fitted, the matrix touches nothing but the
  contacts and the tail
* every row and column reaches the ESP32, and every modifier the TCA9555,
  through exactly one series resistor
* no ESP32 or TCA9555 pin sits on a 5 V or matrix net, and no GPIO carries
  two signals
* the cable pinouts and the KCLK / KDAT driver and receiver paths are as
  specified
* in each of the three builds, every fitted net has at least two fitted pins

KiCad's own ERC has not been run on this version. Open the project in KiCad 8
and run it before you start the layout.
