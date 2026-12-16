#!/usr/bin/env python3
"""HermiT 形式化推理演示（两条正统验证路径）。

难点说明：owlready2 不会把属性链/传递闭包的推理结果写回 Python 实例属性，
且 HermiT CLI 的 --checkEntailment 实现有 bug（对不相干结论也返回 true）。
因此采用 OWL 标准反证法：
  - 想证明 K ⊨ α，就把 ¬α 加入 K，若 K∪{¬α} 不一致，则 α 被蕴含。
  - 负属性断言用 owl:NegativePropertyAssertion 表达。

两条路径：
1) 反证法验证属性链 synonymOf ∘ excludedBy ⊑ excludedBy（含对照组）
2) consistency check 验证 disjoint 类让「一个声明既正确又错误」被检出
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from rdflib import BNode, Graph, OWL, RDF, URIRef

BASE = Path(__file__).resolve().parent.parent
ONTO_DIR = BASE / "ontology"
EX = "https://claimguard.local/ontology#"


def _hermit_dir() -> Path:
    """Locate HermiT bundled with owlready2 (cross-platform, no hardcoded path)."""
    try:
        import owlready2
        candidate = Path(owlready2.__file__).resolve().parent / "hermit"
        if (candidate / "HermiT.jar").is_file():
            return candidate
    except ImportError:
        pass
    override = os.getenv("HERMIT_DIR")
    if override:
        return Path(override)
    raise RuntimeError("未找到 HermiT.jar：请安装 owlready2，或设置 HERMIT_DIR")


def _hermit_classpath() -> str:
    directory = _hermit_dir()
    return os.pathsep.join([str(directory), str(directory / "HermiT.jar")])


def load_graph(names):
    g = Graph()
    for n in names:
        g.parse(str(ONTO_DIR / n), format="turtle")
    return g


def hermit_inconsistent(path):
    if not shutil.which("java"):
        raise RuntimeError("未检测到 Java：HermiT 需要 JRE 11+")
    r = subprocess.run(
        ["java", "-cp", _hermit_classpath(), "org.semanticweb.HermiT.cli.CommandLine",
         "-k", "-q", f"file://{path}"],
        capture_output=True, text=True, timeout=120,
    )
    out = r.stdout + r.stderr
    return ("Inconsistent ontology" in out or "InconsistentOntologyException" in out), out


def entailed_by_refutation(base_graph, subject, predicate, obj, tmp):
    """K ⊨ α ⟺ K ∪ {¬α} 不一致。"""
    g = Graph()
    for s, p, o in base_graph:
        g.add((s, p, o))
    neg = BNode()
    g.add((neg, RDF.type, OWL.NegativePropertyAssertion))
    g.add((neg, OWL.sourceIndividual, URIRef(EX + subject)))
    g.add((neg, OWL.assertionProperty, URIRef(EX + predicate)))
    g.add((neg, OWL.targetIndividual, URIRef(EX + obj)))
    path = tmp / f"refute_{subject}.rdf"
    g.serialize(destination=str(path), format="xml")
    inconsistent, _ = hermit_inconsistent(path)
    return inconsistent


def main():
    clean = load_graph(["tbox.ttl", "abox.ttl"])
    print(f"[1] 推理前显式三元组: {len(clean)}")

    tmp = Path(tempfile.mkdtemp())
    print("\n[2] 反证法验证属性链：synonymOf ∘ excludedBy ⊑ excludedBy")
    cases = [
        ("E_XIYANGSHEN", "西洋参片", True),
        ("E_RENSENG", "人参", True),
        ("E_HUQISHEN", "花旗参", True),
        ("E_SURGERY", "手术费（对照组）", False),
        ("E_BED", "床位费（对照组）", False),
    ]
    for local, label, expected in cases:
        got = entailed_by_refutation(clean, local, "excludedBy", "X_TONIC", tmp)
        flag = "OK" if got == expected else "FAIL"
        print(f"    [{flag}] {label:14s} 命中滋补药品除外: {got}")

    print("\n[3] disjoint 一致性检查：一个声明不能既正确又错误")
    clean_path = tmp / "clean.rdf"
    clean.serialize(destination=str(clean_path), format="xml")
    clean_bad, _ = hermit_inconsistent(clean_path)
    print(f"    干净 ABOX 不一致: {clean_bad}  ← 应为 False")

    dirty = load_graph(["tbox.ttl", "abox.ttl", "abox_dirty.ttl"])
    dirty_path = tmp / "dirty.rdf"
    dirty.serialize(destination=str(dirty_path), format="xml")
    dirty_bad, _ = hermit_inconsistent(dirty_path)
    print(f"    注入冲突结论后不一致: {dirty_bad}  ← 应为 True")

    print("\n结论：可判定推理（属性链/互斥/分类）交给 HermiT；"
          "时态 argmax 与聚合交给 SPARQL 查询层；金额复算交给 claimcheck。")


if __name__ == "__main__":
    main()
