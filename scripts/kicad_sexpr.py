#!/usr/bin/env python3
"""Minimal KiCad S-expression reader shared by the verification scripts."""

from __future__ import annotations

import re


def parse_sexpr(text: str):
    tokens = re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+', text)
    stack: list[list] = [[]]
    for token in tokens:
        if token == "(":
            stack.append([])
        elif token == ")":
            node = stack.pop()
            if not stack:
                raise ValueError("unbalanced closing parenthesis")
            stack[-1].append(node)
        elif token.startswith('"'):
            stack[-1].append(token[1:-1].replace('\\"', '"'))
        else:
            stack[-1].append(token)
    if len(stack) != 1:
        raise ValueError("unbalanced opening parenthesis")
    return stack[0][0]


def children(node, tag):
    return [c for c in node if isinstance(c, list) and c and c[0] == tag]


def child(node, tag):
    found = children(node, tag)
    return found[0] if found else None


def numbers(node, start=1):
    return [float(v) for v in node[start:] if isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v)]
