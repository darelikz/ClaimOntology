"""HTTP persistence smoke test; deliberately does not use the in-process API client."""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from claimguard.case_factory import CaseFactory

root = Path(__file__).resolve().parents[1]
data_dir = root / "build" / "http-smoke"
case = CaseFactory().build_clean("CLEAN_2025", 99, 42)
payload = json.dumps({"confirmed": True, "case": json.loads(case.model_dump_json())}, ensure_ascii=False).encode()


def call(path, data=None):
    request = urllib.request.Request("http://127.0.0.1:8766" + path, data=data,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read())


def start():
    process = subprocess.Popen([
        sys.executable, "-m", "uvicorn", "claimguard.webapp:create_app", "--factory",
        "--host", "127.0.0.1", "--port", "8766",
    ], cwd=root, env={"PYTHONPATH": str(root / "src"), "CLAIMGUARD_DATA": str(data_dir), "PATH": "/usr/bin:/bin"})
    for _ in range(100):
        try:
            call("/api/health")
            return process
        except OSError:
            time.sleep(0.05)
    process.terminate()
    raise RuntimeError("HTTP service did not start")


first = start()
try:
    dossier = call("/api/claims", payload)
    assert dossier["shacl"]["conforms"]
    assert Path(data_dir / "runs" / dossier["run_id"] / "dossier.json").exists()
finally:
    first.terminate()
    first.wait(timeout=10)
second = start()
try:
    stored = call("/api/runs/" + dossier["run_id"])
    assert stored["dossier"]["input_sha256"] == dossier["input_sha256"]
    assert call("/api/claims?q=" + case.case_id)["items"][0]["case_id"] == case.case_id
    print("HTTP persistence passed: submit -> restart -> query same run and case")
finally:
    second.terminate()
    second.wait(timeout=10)
