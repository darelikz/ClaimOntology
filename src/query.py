#!/usr/bin/env python3
"""时态版本选择 + PROV-O 事实级溯源。

v* = argmax{ recorded(v) ≤ t_k ∧ valid_from(v) ≤ t_i < valid_to(v) }
 —— 这是带聚合的一阶谓词，超出 OWL 2 DL 可判定范围，
 因此放 SPARQL 查询层，而不是塞进推理机。这就是工程取舍。
"""
import os
from rdflib import Graph

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ONTO_DIR = os.path.join(BASE, "ontology")


def load(names):
    g = Graph()
    for n in names:
        g.parse(os.path.join(ONTO_DIR, n), format="turtle")
    return g


def main():
    g = load(["tbox.ttl", "abox.ttl", "prov.ttl"])
    incident = "2025-03-15T00:00:00"

    print(f"[1] 事故时点 t_i = {incident}，按版本公式选择适用条款")
    q_version = """
        PREFIX ex: <https://claimguard.local/ontology#>
        PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
        SELECT ?v WHERE {
            ?v a ex:PolicyVersion ;
               ex:recordedAt ?r ; ex:validFrom ?f ; ex:validTo ?t .
            FILTER(?r <= "2025-03-15T00:00:00"^^xsd:dateTime &&
                   ?f <= "2025-03-15T00:00:00"^^xsd:dateTime &&
                   "2025-03-15T00:00:00"^^xsd:dateTime < ?t)
        }
    """
    hits = sorted({str(r[0]).split("#")[-1] for r in g.query(q_version)})
    print("    适用版本:", hits)
    print("    V2020 已失效、V2024 有效 → 避免用现行条款核历史案件")

    print("\n[2] 追问「S001 核验底稿的结论从哪来」—— 沿 PROV-O 反向追")
    q_prov = """
        PREFIX ex: <https://claimguard.local/ontology#>
        PREFIX prov: <http://www.w3.org/ns/prov#>
        SELECT ?entity ?activity ?agent WHERE {
            ex:DOSSIER_S001 prov:wasDerivedFrom ?entity .
            OPTIONAL { ?entity prov:wasGeneratedBy ?activity . }
            OPTIONAL { ?entity prov:wasAttributedTo ?agent . }
        }
    """
    for entity, activity, agent in g.query(q_prov):
        e = str(entity).split("#")[-1]
        a = str(activity).split("#")[-1] if activity else "—"
        ag = str(agent).split("#")[-1] if agent else "—"
        print(f"    {e:16s} ← 生成活动 {a:16s} ← 责任主体 {ag}")

    print("\n[3] 责任链：赔了什么、依据哪条规则")
    q_rule = """
        PREFIX ex: <https://claimguard.local/ontology#>
        SELECT ?case ?tool ?basis WHERE {
            ?case ex:computedBy ?tool ; ex:usesBasis ?basis .
        }
    """
    for case, tool, basis in g.query(q_rule):
        print(f"    {str(case).split('#')[-1]}: 工具 {str(tool).split('#')[-1]} / "
              f"口径 {str(basis).split('#')[-1]}")


if __name__ == "__main__":
    main()
