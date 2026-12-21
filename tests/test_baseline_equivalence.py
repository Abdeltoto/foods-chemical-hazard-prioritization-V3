"""Original vs revised pipeline: the scientific code is byte-identical (except paths_v2.py) and a synthetic
document gives identical T1/T1b/T3/T4 outputs. Skipped when the baseline commit is not in the local history
(for example in a shallow clone); the CI job fetches the full history."""
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BASELINE = "7a05b90"


def _has_baseline() -> bool:
    return subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{BASELINE}^{{commit}}"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _has_baseline(), reason="baseline commit not available (shallow clone)")
def test_no_unintended_methodological_change():
    p = subprocess.run([sys.executable, str(REPO / "scripts" / "compare_with_baseline.py"), "--baseline", BASELINE],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-1000:]
