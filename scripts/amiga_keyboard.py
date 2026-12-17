#!/usr/bin/env python3
"""Amiga Mitsumi keyboard matrix data shared by the generators and verifiers.

Logical signal names follow ``docs/A500_keyboard_schematic_nocash.txt``:
rows ``Y0``-``Y14``, columns ``X2``-``X7``, the seven modifier lines
(``RSH RAL RAM CTL LSH LAL LAM``) that close to the common ``GND`` contact,
and the caps lock LED between ``VCC`` (anode) and ``LED`` (cathode).
"""

from __future__ import annotations

# A500 membrane tail, 31 fingers, numbered as in the nocash schematic.
A500_TAIL_SIGNALS = {
    "CON01": "X4", "CON02": "X5", "CON03": "X6", "CON04": "X7",
    "CON05": "X3", "CON06": "RSH", "CON07": "X2", "CON08": "RAL",
    "CON09": "VCC", "CON10": "RAM", "CON11": "CTL", "CON12": "LSH",
    "CON13": "LAL", "CON14": "LAM", "CON15": "Y14", "CON16": "Y13",
    "CON17": "Y12", "CON18": "Y11", "CON19": "Y10", "CON20": "Y9",
    "CON21": "Y8", "CON22": "Y7", "CON23": "Y6", "CON24": "Y5",
    "CON25": "Y4", "CON26": "Y3", "CON27": "Y2", "CON28": "Y1",
    "CON29": "Y0", "CON30": "GND", "CON31": "LED",
}

A500_KEY_NETS = {
    # Amiga 500 keyboard matrix from docs/A500_keyboard_schematic_nocash.txt.
    "KP_ASTERISK": {"X7", "Y14"}, "BLANK2": {"X6", "Y14"},
    "CAPSLOCK": {"X5", "Y14"}, "TAB": {"X4", "Y14"},
    "GRAVE": {"X3", "Y14"}, "ESC": {"X2", "Y14"},
    "KP_PLUS": {"X7", "Y13"}, "Z": {"X6", "Y13"},
    "A": {"X5", "Y13"}, "Q": {"X4", "Y13"},
    "1": {"X3", "Y13"}, "KP_LPAREN": {"X2", "Y13"},
    "KP9": {"X7", "Y12"}, "X": {"X6", "Y12"},
    "S": {"X5", "Y12"}, "W": {"X4", "Y12"},
    "2": {"X3", "Y12"}, "F1": {"X2", "Y12"},
    "KP6": {"X7", "Y11"}, "C": {"X6", "Y11"},
    "D": {"X5", "Y11"}, "E": {"X4", "Y11"},
    "3": {"X3", "Y11"}, "F2": {"X2", "Y11"},
    "KP3": {"X7", "Y10"}, "V": {"X6", "Y10"},
    "F": {"X5", "Y10"}, "R": {"X4", "Y10"},
    "4": {"X3", "Y10"}, "F3": {"X2", "Y10"},
    "KP_PERIOD": {"X7", "Y9"}, "B": {"X6", "Y9"},
    "G": {"X5", "Y9"}, "T": {"X4", "Y9"},
    "5": {"X3", "Y9"}, "F4": {"X2", "Y9"},
    "KP8": {"X7", "Y8"}, "N": {"X6", "Y8"},
    "H": {"X5", "Y8"}, "Y": {"X4", "Y8"},
    "6": {"X3", "Y8"}, "F5": {"X2", "Y8"},
    "KP5": {"X7", "Y7"}, "M": {"X6", "Y7"},
    "J": {"X5", "Y7"}, "U": {"X4", "Y7"},
    "7": {"X3", "Y7"}, "KP_RPAREN": {"X2", "Y7"},
    "KP2": {"X7", "Y6"}, "COMMA": {"X6", "Y6"},
    "K": {"X5", "Y6"}, "I": {"X4", "Y6"},
    "8": {"X3", "Y6"}, "F6": {"X2", "Y6"},
    "KP_ENTER": {"X7", "Y5"}, "PERIOD": {"X6", "Y5"},
    "L": {"X5", "Y5"}, "O": {"X4", "Y5"},
    "9": {"X3", "Y5"}, "KP_SLASH": {"X2", "Y5"},
    "KP7": {"X7", "Y4"}, "SLASH": {"X6", "Y4"},
    "SEMICOLON": {"X5", "Y4"}, "P": {"X4", "Y4"},
    "0": {"X3", "Y4"}, "F7": {"X2", "Y4"},
    "KP4": {"X7", "Y3"}, "QUOTE": {"X5", "Y3"},
    "LBRACKET": {"X4", "Y3"}, "MINUS": {"X3", "Y3"},
    "F8": {"X2", "Y3"},
    "KP1": {"X7", "Y2"}, "SPACE": {"X6", "Y2"},
    "BLANK1": {"X5", "Y2"}, "RBRACKET": {"X4", "Y2"},
    "EQUAL": {"X3", "Y2"}, "F9": {"X2", "Y2"},
    "KP0": {"X7", "Y1"}, "BACKSPACE": {"X6", "Y1"},
    "DEL": {"X5", "Y1"}, "RETURN_A": {"X4", "Y1"},
    "RETURN_B": {"X4", "Y1"}, "BACKSLASH": {"X3", "Y1"},
    "F10": {"X2", "Y1"},
    "KP_MINUS": {"X7", "Y0"}, "DOWN": {"X6", "Y0"},
    "RIGHT": {"X5", "Y0"}, "LEFT": {"X4", "Y0"},
    "UP": {"X3", "Y0"}, "HELP": {"X2", "Y0"},
    # Direct-to-ground modifier and LED contacts on the membrane tail.
    "RSHIFT": {"RSH", "GND"}, "RALT": {"RAL", "GND"},
    "RAMIGA": {"RAM", "GND"}, "LSHIFT_A": {"LSH", "GND"},
    "LSHIFT_B": {"LSH", "GND"}, "LALT": {"LAL", "GND"},
    "LAMIGA": {"LAM", "GND"}, "CTRL": {"CTL", "GND"},
    "CAPSLOCK_LED": {"VCC", "LED"},
}

# A1200 membrane tail: 2 x 17 pads on a 2.54 mm grid, derived from
# docs/a1200-keyboard-membrane/ by scripts/extract_a1200_matrix.py.
# Odd pins are the row at the tail edge, even pins the inner row, pin 1 is at
# the left end in the top (key side) view.  Pins 1-3 are small pads with no
# copper connection.  Pins 4-34 carry the A500 tail sequence shifted by three.
A1200_TAIL_UNUSED = (1, 2, 3)
A1200_TAIL_OFFSET = 3
A1200_TAIL_SIGNALS = {
    int(con[3:]) + A1200_TAIL_OFFSET: signal for con, signal in A500_TAIL_SIGNALS.items()
}

ROWS = tuple(f"Y{i}" for i in range(15))
COLUMNS = tuple(f"X{i}" for i in range(2, 8))
MODIFIERS = ("RSH", "RAL", "RAM", "CTL", "LSH", "LAL", "LAM")

# Contacts that exist on the A500 membrane only: a second contact under the
# Return and the left Shift keycaps, in parallel with the main contact.
A500_ONLY_CONTACTS = ("RETURN_A", "LSHIFT_A")
