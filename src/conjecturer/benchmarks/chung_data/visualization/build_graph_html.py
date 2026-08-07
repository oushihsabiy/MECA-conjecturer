#!/usr/bin/env python3
"""Embed the oracle graph in the standalone visualization HTML."""

from __future__ import annotations

import json
import pathlib

PACKAGE_ROOT = pathlib.Path(__file__).resolve().parents[1]
TEMPLATE_PATH = pathlib.Path(__file__).with_name("mechanism_graph.template.html")
GRAPH_PATH = PACKAGE_ROOT / "oracle" / "lineage_graph.json"
OUTPUT_PATH = PACKAGE_ROOT / "mechanism_graph.html"
TOKEN = "__GRAPH_DATA__"


def main() -> int:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    if template.count(TOKEN) != 1:
        raise ValueError(f"Expected exactly one {TOKEN} placeholder")
    graph = json.loads(GRAPH_PATH.read_text(encoding="utf-8"))
    payload = json.dumps(graph, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    OUTPUT_PATH.write_text(template.replace(TOKEN, payload), encoding="utf-8")
    print(OUTPUT_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
