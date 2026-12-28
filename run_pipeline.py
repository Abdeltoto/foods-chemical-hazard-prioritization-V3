#!/usr/bin/env python3
"""Unified entry point of the pipeline (FCHP).

    python run_pipeline.py --mode demo --provider mock          # no API key, no private data
    python run_pipeline.py --mode demo --provider openai        # real LLM on the demo corpus
    python run_pipeline.py --mode research --corpus /path/to/corpus --root /path/to/project_root --provider openai

This script only *orchestrates* the original scripts in ``output/v2/code``; it never changes their
rules, prompts, thresholds or algorithms. It redirects their inputs/outputs through the FCHP_*
environment variables (see paths_v2.py) so that a run never writes into the repository tree.

Evidence classes (written to RUN_PROVENANCE.json and to RUN_BANNER.txt of every run):
  synthetic_mock       output of the mock LLM provider: a plumbing test, NEVER scientific evidence
  demonstration_corpus rule-based/LLM output on the open-access demo corpus: shows the workflow,
                       says nothing about the published study
  research             output on a corpus supplied by the user in --mode research; scientific
                       claims depend on that corpus and on the human validation steps

Stages that need data this repository does not distribute (FDA TDS, NHANES, Chemi, the Canadian
master exposure workbook) or a human expert decision are never faked: they are reported as
SKIPPED with the reason and the manual step to perform.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent
CODE = REPO / "output" / "v2" / "code"
SHIMS = REPO / "pipeline_runner" / "shims"
MIN_PY = (3, 10)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    h.update(p.read_bytes())
    return h.hexdigest()


def git_commit() -> str:
    try:
        return subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=10).stdout.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def n_lines(p: Path) -> int:
    return sum(1 for line in p.open(encoding="utf-8") if line.strip()) if p.exists() else 0


class Runner:
    def __init__(self, args: argparse.Namespace):
        self.a = args
        self.work = Path(args.workdir).resolve()
        self.data = self.work / "data"
        self.reports = self.work / "reports"
        self.cache = self.work / "cache" / "t1"
        if args.mode == "demo":
            self.root = self.work
            self.corpus = self.work / "corpus"
        else:
            self.corpus = Path(args.corpus).resolve()
            self.root = Path(args.root).resolve() if args.root else self.corpus.parent
        self.results: list[dict] = []
        self.env = {
            **os.environ,
            "FCHP_ROOT": str(self.root), "FCHP_CORPUS": str(self.corpus), "FCHP_DATA": str(self.data),
            "FCHP_CACHE": str(self.cache), "FCHP_REPORTS": str(self.reports),
            "PYTHONWARNINGS": "ignore", "PYTHONIOENCODING": "utf-8",
        }
        if args.provider:
            self.env["T4_LLM_PROVIDER"] = args.provider
        if args.model:
            self.env["T4_LLM_MODEL"] = args.model
        self.evidence_class = (
            "synthetic_mock" if args.provider == "mock" else
            "demonstration_corpus" if args.mode == "demo" else "research")

    # -- helpers ---------------------------------------------------------
    def record(self, stage: str, status: str, detail: str = "", seconds: float = 0.0, **extra) -> None:
        r = {"stage": stage, "status": status, "detail": detail, "seconds": round(seconds, 1), **extra}
        self.results.append(r)
        print(f"[{status:7}] {stage}" + (f" - {detail}" if detail else ""), flush=True)

    def run(self, stage: str, cmd: list[str], cwd: Path = CODE) -> bool:
        if self.a.dry_run:
            self.record(stage, "DRYRUN", " ".join(cmd))
            return True
        t0 = time.time()
        p = subprocess.run(cmd, cwd=cwd, env=self.env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        dt = time.time() - t0
        log = self.reports / "logs"
        log.mkdir(parents=True, exist_ok=True)
        (log / f"{stage}.log").write_text(p.stdout + "\n--- stderr ---\n" + p.stderr, encoding="utf-8")
        if p.returncode == 0:
            self.record(stage, "OK", seconds=dt)
            return True
        tail = (p.stderr.strip().splitlines() or ["(no stderr)"])[-1]
        self.record(stage, "FAILED", tail, seconds=dt)
        return False

    def skip(self, stage: str, reason: str, manual: str = "") -> None:
        self.record(stage, "SKIPPED", reason, manual_step=manual)

    # -- preparation -----------------------------------------------------
    def prepare(self) -> bool:
        self.data.mkdir(parents=True, exist_ok=True)
        self.reports.mkdir(parents=True, exist_ok=True)
        if self.a.mode == "demo":
            if not self.a.skip_ingest:
                ok = self.run("ingest", [sys.executable, str(REPO / "ingest.py"), "--demo", "--out", str(self.work)], cwd=REPO)
                if not ok:
                    return False
            if not any(self.corpus.glob("*.pdf")) and not self.a.dry_run:
                self.record("ingest", "FAILED", f"no PDF in {self.corpus}")
                return False
            # Seed-only dictionary (no Chemi / PubChem): documented in demo/dictionary/PROVENANCE.json
            for f in ("substances.csv", "substance_aliases.csv"):
                src = REPO / "demo" / "dictionary" / f
                if not src.exists():
                    self.record("dictionary", "FAILED", f"{src} missing; run demo/build_demo_dictionary.py")
                    return False
                if not self.a.dry_run:
                    shutil.copy2(src, self.data / f)
            self.record("dictionary", "OK", "seed-only demo dictionary copied")
        else:
            if not self.corpus.is_dir() or not any(self.corpus.rglob("*.pdf")):
                self.record("corpus", "FAILED", f"no PDF found under {self.corpus}")
                return False
            chemi = self.root / "trie" / "data" / "chemi_effects_24aug.csv"
            if (self.data / "substances.csv").exists():
                self.record("dictionary", "OK", "existing dictionary in work directory reused")
            elif chemi.exists():
                if not self.run("t3_build_dictionary", [sys.executable, "t3_build_dictionary.py"]):
                    return False
            else:
                self.record("dictionary", "FAILED",
                            f"neither {self.data / 'substances.csv'} nor {chemi} found; see docs/REPRODUCING_THE_STUDY.md")
                return False
        if self.a.provider and self.a.provider != "mock":
            key = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
                   "compatible": "T4_LLM_API_KEY"}.get(self.a.provider)
            if key and not os.environ.get(key) and not self.a.dry_run:
                self.record("llm_credentials", "FAILED", f"{key} is not set (use --provider mock for a key-free run)")
                return False
        return True

    def ensure_t1b_schema(self) -> None:
        """See pipeline_runner/compat.py: empty T1b outputs get their usual columns (zero rows)."""
        if self.a.dry_run:
            return
        sys.path.insert(0, str(REPO))
        from pipeline_runner.compat import ensure_t1b_schema
        fixed = ensure_t1b_schema(self.data)
        if fixed:
            self.record("t1b_empty_schema_fix", "OK", "no caption-only tables; schema added to " + ", ".join(fixed))

    # -- stages ----------------------------------------------------------
    def stages(self) -> None:
        py = sys.executable
        if not self.run("t1_preprocess", [py, "t1_preprocess.py", "--workers", str(self.a.workers)]):
            return
        if self.run("t1b_caption_tables", [py, "t1b_caption_tables.py"]):
            self.ensure_t1b_schema()
        if not self.run("t3_tag_corpus", [py, str(SHIMS / "t3_tag_corpus_no_v1.py")], cwd=REPO):
            return
        if not self.run("t4_tables", [py, "t4_tables.py"]):
            return
        self.run("validate_table_records", [py, "validate_records.py", str(self.data / "t4_table_records.jsonl")])

        # LLM extraction (original prompt t4-llm-prompt-1.0, unchanged)
        prov = self.a.provider or "mock"
        llm_cmd = [py, "t4_llm_extract.py", "--docs", str(self.a.llm_docs)]
        if self.run("t4_llm_extract", llm_cmd):
            out = self.data / f"t4_llm_records_{'mock' if prov == 'mock' else 'llm'}.jsonl"
            cand = [out] + sorted(self.data.glob("t4_llm_records*.jsonl"))
            f = next((c for c in cand if c.exists()), None)
            if f is not None and n_lines(f) > 0:
                self.run("validate_llm_records", [py, "validate_records.py", str(f)])
            else:
                self.skip("validate_llm_records", "LLM extractor produced 0 records (normal for the mock provider)")
        self.run("t4_merge", [py, "t4_merge.py"])

        # Everything below needs data that is not distributed, or a human decision.
        need = {
            "t5_hazard_identification": [self.root / "trie" / "data" / "chemi_effects_24aug.csv"],
            "t6_severity": [self.root / "trie" / "data" / "chemi_effects_24aug.csv"],
        }
        for st, files in need.items():
            miss = [f for f in files if not f.exists()]
            if miss:
                self.skip(st, "requires external input not distributed: " + ", ".join(str(m.relative_to(self.root)) for m in miss),
                          "Obtain the Chemi export (see docs/REPRODUCING_THE_STUDY.md) and place it at that path")
            elif self.a.mode == "research":
                self.run(st, [py, f"{st}.py"])
            else:
                self.skip(st, "not run in demo mode (study-specific stage)")
        self.skip("t7_exposure", "requires FDA TDS, NHANES/WWEIA and the WWEIA-TDS crosswalk (not distributed)",
                  "Download them as described in docs/REPRODUCING_THE_STUDY.md")
        self.skip("t7_master_canada", "requires the Canadian master exposure workbook returned by the expert (not distributed)")
        self.skip("human_validation", "severity (T6), confidence (T8) and the T9/T10 samples require human experts",
                  "Fill the templates in validation_templates/ and read them back with read_validation_workbook.py")
        self.skip("t8_priority", "needs validated severity (T6) and exposure (T7); rule D3 forbids a default class")

    # -- provenance ------------------------------------------------------
    def finish(self) -> int:
        failed = [r for r in self.results if r["status"] == "FAILED"]
        prompt = CODE.parent.parent.parent / "prompts" / "t4-llm-prompt-1.0.txt"
        prov = {
            "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "mode": self.a.mode, "provider": self.a.provider, "model": self.a.model,
            "evidence_class": self.evidence_class,
            "interpretation": {
                "synthetic_mock": "Mock LLM output is synthetic and MUST NOT be interpreted as scientific evidence.",
                "demonstration_corpus": "Results on the open-access demo corpus illustrate the workflow only; they are not the published study results.",
                "research": "Results on a user-supplied corpus; scientific use requires the human validation steps.",
            }[self.evidence_class],
            "table_records_evidence_class": "demonstration_corpus" if self.a.mode == "demo" else "research",
            "git_commit": git_commit(), "python": sys.version.split()[0],
            "prompt_version": "t4-llm-prompt-1.0",
            "prompt_file_sha256": sha256_file(prompt) if prompt.exists() else None,
            "corpus": str(self.corpus) if self.a.mode == "research" else "demo corpus (data/demo_manifest.csv)",
            "stages": self.results,
        }
        if not self.a.dry_run:
            (self.work / "RUN_PROVENANCE.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False), encoding="utf-8")
            (self.work / "RUN_BANNER.txt").write_text(
                f"EVIDENCE CLASS: {self.evidence_class}\n{prov['interpretation']}\n", encoding="utf-8")
        print("\n" + "=" * 70)
        print(f"Evidence class: {self.evidence_class}\n{prov['interpretation']}")
        sk = [r for r in self.results if r["status"] == "SKIPPED"]
        print(f"Stages: {sum(r['status']=='OK' for r in self.results)} ok, {len(sk)} skipped, {len(failed)} failed")
        print(f"Outputs: {self.work}")
        return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["demo", "research"], required=True)
    ap.add_argument("--provider", choices=["mock", "openai", "anthropic", "compatible"], default=None,
                    help="LLM provider for T4 (demo default: mock; research: required). 'compatible' is any "
                         "OpenAI-compatible endpoint: set T4_LLM_BASE_URL and T4_LLM_API_KEY")
    ap.add_argument("--model", default=None, help="LLM model name (sets T4_LLM_MODEL)")
    ap.add_argument("--corpus", help="research mode: folder with the PDFs")
    ap.add_argument("--root", help="research mode: project root that the document ids are relative to "
                                   "(doc_id = D + sha1(path relative to root)); default: parent of --corpus")
    ap.add_argument("--workdir", default=None, help="output folder (default: workspace/demo or workspace/research)")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--llm-docs", type=int, default=0, help="first N documents for the LLM extractor (0 = all)")
    ap.add_argument("--skip-ingest", action="store_true", help="demo mode: reuse the corpus already downloaded")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    if sys.version_info < MIN_PY:
        sys.exit(f"Python >= {MIN_PY[0]}.{MIN_PY[1]} required")
    if a.mode == "demo" and a.provider is None:
        a.provider = "mock"
    if a.mode == "research":
        if not a.corpus:
            ap.error("--mode research requires --corpus")
        if a.provider is None:
            ap.error("--mode research requires --provider (mock is accepted only for plumbing tests)")
    a.workdir = a.workdir or str(REPO / "workspace" / a.mode)
    r = Runner(a)
    if a.provider == "mock":
        print("NOTE: mock provider - its records are synthetic and are never scientific evidence.")
    if not r.prepare():
        r.finish()
        return 1
    r.stages()
    return r.finish()


if __name__ == "__main__":
    sys.exit(main())
