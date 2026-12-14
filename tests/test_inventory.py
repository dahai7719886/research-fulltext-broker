#!/usr/bin/env python3

import importlib.util
import sys
import tempfile
from pathlib import Path


script = (
    Path(__file__).parents[1]
    / "skills"
    / "research-fulltext-broker"
    / "scripts"
    / "research_fulltext.py"
)
spec = importlib.util.spec_from_file_location("research_fulltext", script)
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules[spec.name] = module
spec.loader.exec_module(module)

paper = module.Record(
    document_type="paper",
    title="Paper with full text",
    source_database="test",
    doi="10.1000/test",
)
paper.finalize_id()
paper.fulltext_status = "downloaded"
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "paper.pdf"
    path.write_bytes(b"%PDF-test")
    paper.local_path = str(path)
    report = module.Record(
        document_type="report",
        title="Report without full text",
        source_database="test",
        report_number="R-1",
        fulltext_status="not_available",
        failure_reason="closed",
    )
    report.finalize_id()
    module.write_csv(Path(directory) / "all.csv", [paper, report])
    module.write_csv(Path(directory) / "with.csv", [paper])
    module.write_csv(Path(directory) / "without.csv", [report])
    assert "Paper with full text" in (Path(directory) / "with.csv").read_text("utf-8-sig")
    assert "Report without full text" in (Path(directory) / "without.csv").read_text("utf-8-sig")

print("inventory-test-ok")
