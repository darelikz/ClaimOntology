#!/usr/bin/env python3
"""SHACL 入库门禁演示：干净数据通过，脏数据被拦。"""
import os
from rdflib import Graph
from pyshacl import validate

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ONTO_DIR = os.path.join(BASE, "ontology")


def load(names):
    g = Graph()
    for n in names:
        g.parse(os.path.join(ONTO_DIR, n), format="turtle")
    return g


def report(title, data, shapes):
    conforms, result_graph, result_text = validate(
        data, shacl_graph=shapes, inference="none", abort_on_first=False
    )
    print(f"\n=== {title} ===")
    print(f"conforms: {conforms}")
    if not conforms:
        lines = [ln for ln in result_text.splitlines() if "Message:" in ln]
        print(f"违规条数: {len(lines)}")
        for ln in lines[:12]:
            print("  " + ln.strip())
    return conforms


def main():
    shapes = load(["shapes.ttl"])
    clean = load(["tbox.ttl", "abox.ttl"])
    dirty = load(["tbox.ttl", "abox.ttl", "abox_dirty.ttl"])

    ok = report("干净 ABOX（应通过）", clean, shapes)
    bad = report("注入脏数据（应被拦截）", dirty, shapes)

    print("\n结论：门禁通过 =", ok, "；脏数据被拦 =", not bad)
    assert ok and not bad, "门禁行为不符合预期"


if __name__ == "__main__":
    main()
