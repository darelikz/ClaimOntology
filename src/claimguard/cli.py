"""Command-line entry points for public demo and user-supplied local data."""
import argparse
import json
import os
from pathlib import Path

from .extraction_eval import evaluate_document, write_report
from .gateway import ModelGatewayError, OllamaGateway
from .generator import generate_demo, write_json
from .synthea_adapter import SyntheaCsvAdapter


def main(argv=None):
    parser = argparse.ArgumentParser(prog="claimguard")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("generate-demo", help="Generate self-authored public synthetic cases")
    demo.add_argument("--output", required=True)
    demo.add_argument("--count", type=int, default=20)
    demo.add_argument("--seed", type=int, default=42)

    synthea = sub.add_parser("ingest-synthea", help="Parse user-supplied Synthea CSV locally")
    synthea.add_argument("--input-dir", required=True)
    synthea.add_argument("--output", required=True, help="Output PatientFacts JSONL")
    synthea.add_argument("--limit", type=int)

    models = sub.add_parser("models", help="List local Ollama models")
    models.add_argument("--base-url")

    extract = sub.add_parser("extract-clauses", help="Evaluate LLM clause extraction with evidence checks")
    extract.add_argument("--pdf", required=True)
    extract.add_argument("--pages", help="Comma-separated PDF pages; omit only for small documents")
    extract.add_argument("--model", default="qwen3:8b")
    extract.add_argument("--base-url")
    extract.add_argument("--output", required=True)

    parse = sub.add_parser("parse-clauses", help="Parse, segment and route a digital insurance PDF")
    parse.add_argument("--pdf", required=True)
    parse.add_argument("--output", required=True)
    parse.add_argument("--max-chars", type=int, default=14000)

    web = sub.add_parser("serve", help="Run the persistent local ClaimGuard web workbench")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8000)
    web.add_argument("--data-dir", help="Default: build/web; contains SQLite, releases and run dossiers")

    readonly = sub.add_parser("serve-readonly", help="Run the read-only FastAPI facade (GET only, no role headers)")
    readonly.add_argument("--host", default="127.0.0.1")
    readonly.add_argument("--port", type=int, default=8001)
    readonly.add_argument("--data-dir", help="Default: build/web")

    mcp = sub.add_parser("mcp-serve", help="Run the read-only MCP server over stdio")
    mcp.add_argument("--data-dir", help="Default: build/web")

    baseline = sub.add_parser("prepare-baselines", help="Generate reviewable, evidence-grounded human baseline templates")
    baseline.add_argument("--download-dir", default="download")
    baseline.add_argument("--output", default="build/baselines")

    compare = sub.add_parser("compare-models", help="Run same-input real model clause extraction comparison")
    compare.add_argument("--models", default="gemma4:e2b-mlx,tev1:4b")
    compare.add_argument("--base-url")
    compare.add_argument("--output", default="build/model-comparison")
    compare.add_argument("--documents", default="pingan")

    publish = sub.add_parser("publish-reviewed-rules", help="Publish reviewed real-term baselines per document; external gaps stay explicit")
    publish.add_argument("--baselines", default="build/baselines")
    publish.add_argument("--download-dir", default="download")
    publish.add_argument("--output", default="build/real-releases")
    publish.add_argument("--document", choices=["pingan"], default="pingan", help="发布某安 e生保的已复核条款包")

    evaluate = sub.add_parser("evaluate-cases", help="Evaluate 20 blinded synthetic cases with separate gold access")
    evaluate.add_argument("--dataset", default="data/public_demo")
    evaluate.add_argument("--output", default="build/evaluation")

    pingan = sub.add_parser("generate-pingan-demo", help="Generate 某安 e生保 certified-parameter cases with a human review sheet")
    pingan.add_argument("--output", default="data/pingan_demo")
    pingan.add_argument("--count", type=int, default=20)
    pingan.add_argument("--seed", type=int, default=42)

    certified_eval = sub.add_parser("evaluate-certified-cases", help="Evaluate certified-parameter candidate cases (self-consistency only)")
    certified_eval.add_argument("--dataset", default="data/pingan_demo")
    certified_eval.add_argument("--output", default="build/pingan-evaluation")

    samples = sub.add_parser("generate-pdf-samples", help="Generate synthetic claim PDFs for upload and batch demos")
    samples.add_argument("--output", default="sample_data/pdf_claims")
    samples.add_argument("--count", type=int, default=6)

    batch = sub.add_parser("batch-pdf", help="Parse a folder of digital PDFs without auto-adjudication")
    batch.add_argument("--input-dir", required=True)
    batch.add_argument("--output", required=True)
    batch.add_argument("--recursive", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "generate-pdf-samples":
        from .batch import generate_pdf_samples
        files = generate_pdf_samples(args.output, args.count)
        print(json.dumps({"output": args.output, "pdf_files": len(files), "cases": args.count}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "batch-pdf":
        from .batch import ingest_pdf_folder
        try:
            report = ingest_pdf_folder(args.input_dir, args.output, recursive=args.recursive)
        except ValueError as error:
            parser.exit(2, f"error: {error}\n")
        print(json.dumps({k: v for k, v in report.items() if k != "records"}, ensure_ascii=False, indent=2))
        return 0 if not report["failed"] else 1
    if args.command == "prepare-baselines":
        from .baselines import prepare_baselines
        print(json.dumps(prepare_baselines(args.download_dir, args.output), ensure_ascii=False, indent=2))
        return 0
    if args.command == "publish-reviewed-rules":
        from .review import publish_human_baselines
        try:
            release = publish_human_baselines(
                args.baselines, args.download_dir, args.output, document_id=args.document)
        except ValueError as error:
            parser.exit(2, f"error: {error}\n")
        print(release.model_dump_json(indent=2))
        return 0
    if args.command == "evaluate-cases":
        from .evaluation import evaluate_cases
        report = evaluate_cases(args.dataset, args.output)
        print(json.dumps({k: v for k, v in report.items() if k not in {"records", "by_error_type"}}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "generate-pingan-demo":
        from .pingan_cases import generate_pingan_demo
        print(json.dumps(generate_pingan_demo(args.output, count=args.count, seed=args.seed), ensure_ascii=False, indent=2))
        return 0
    if args.command == "evaluate-certified-cases":
        from .evaluation import evaluate_certified_cases
        report = evaluate_certified_cases(args.dataset, args.output)
        print(json.dumps({k: v for k, v in report.items() if k != "records"}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "compare-models":
        from .model_comparison import run_comparison
        report = run_comparison(args.models.split(","), args.output, OllamaGateway(args.base_url), args.documents.split(","))
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["all_succeeded"] else 1
    if args.command == "serve":
        try:
            import uvicorn
        except ImportError:
            parser.exit(2, "error: install web dependencies with python3 -m pip install -e '.[web]'\n")
        if args.data_dir:
            os.environ["CLAIMGUARD_DATA"] = args.data_dir
        uvicorn.run("claimguard.webapp:create_app", factory=True, host=args.host, port=args.port)
        return 0
    if args.command == "serve-readonly":
        try:
            import uvicorn
        except ImportError:
            parser.exit(2, "error: install web dependencies with python3 -m pip install -e '.[web]'\n")
        if args.data_dir:
            os.environ["CLAIMGUARD_DATA"] = args.data_dir
        uvicorn.run("claimguard.readonly_api:create_readonly_app", factory=True, host=args.host, port=args.port)
        return 0
    if args.command == "mcp-serve":
        from .mcp_server import serve_stdio
        serve_stdio(data_dir=args.data_dir)
        return 0
    if args.command == "models":
        try:
            print(json.dumps(OllamaGateway(args.base_url).list_models(), ensure_ascii=False, indent=2))
        except ModelGatewayError as error:
            parser.exit(2, f"error: {error}\n")
        return 0
    if args.command == "parse-clauses":
        from .parsing import build_extraction_batches, quality_report, route_clauses, segment_clauses
        from .toolkit import parse_pdf

        document = parse_pdf(args.pdf)
        clauses = segment_clauses(document)
        routes = route_clauses(clauses)
        batches = build_extraction_batches(document, clauses, routes, max_chars=args.max_chars)
        report = {
            "document": document.model_dump(exclude={"pages"}),
            "quality": [q.model_dump(mode="json") for q in quality_report(document)],
            "clauses": [c.model_dump(mode="json") for c in clauses],
            "routes": {k: [r.model_dump(mode="json") for r in v] for k, v in routes.items()},
            "batches": [b.model_dump(mode="json") for b in batches],
            "review_status": "deterministic_recall_not_certified_rules",
        }
        write_report(report, args.output)
        print(json.dumps({
            "document_id": document.document_id, "page_count": document.page_count,
            "sha256": document.sha256, "clauses": len(clauses),
            "needs_ocr_pages": [q.page for q in quality_report(document) if q.extraction_quality == "needs_ocr"],
            "routed_pages": {k: sorted({p for c in v for p in (c.page_start, c.page_end)}) for k, v in routes.items()},
            "batches": len(batches), "incomplete_batches": [b.batch_id for b in batches if not b.complete],
            "output": args.output,
        }, ensure_ascii=False, indent=2))
        return 0
    if args.command == "extract-clauses":
        pages = [int(x) for x in args.pages.split(",")] if args.pages else None
        report = evaluate_document(OllamaGateway(args.base_url), args.model, args.pdf, pages)
        write_report(report, args.output)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["schema_valid"] and report["evidence_errors"] == 0 else 1
    if args.command == "generate-demo":
        entries = generate_demo(args.output, args.count, args.seed)
        print(json.dumps({
            "output": str(Path(args.output).resolve()), "cases": len(entries),
            "clean": sum(e["expected_clean"] for e in entries),
            "errors": sum(not e["expected_clean"] for e in entries),
            "gold_access": "evaluation_only",
        }, ensure_ascii=False, indent=2))
        return 0
    if args.command == "ingest-synthea":
        patients = SyntheaCsvAdapter(args.input_dir).read(args.limit)
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("".join(
            json.dumps(p.model_dump(mode="json"), ensure_ascii=False) + "\n" for p in patients
        ), encoding="utf-8")
        print(json.dumps({"patients": len(patients), "output": str(output)}, ensure_ascii=False))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
