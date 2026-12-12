"""Integration test: raw fixture -> pipeline -> models -> forecast -> Streamlit app, in an isolated folder.

Runs every stage as the real CLI would (subprocesses with HOSPOPS_* env vars pointing at a
temp directory), then renders the app with Streamlit's AppTest and checks no exception.
Slow (~3-4 min) -> marked 'integration'. Run: pytest -m integration
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "mini_raw"


@pytest.mark.integration
def test_end_to_end_pipeline_to_ui(tmp_path):
    data = tmp_path / "data"
    shutil.copytree(FIX, data / "raw")
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "HOSPOPS_DATA": str(data),
           "HOSPOPS_LOGS": str(tmp_path / "logs"), "HOSPOPS_MODELS": str(tmp_path / "models"),
           "HOSPOPS_REPORTS": str(tmp_path / "reports"), "HOSPOPS_SHUFFLE_PARTITIONS": "2"}
    for mod in ["hospops.pipeline", "hospops.ml.train", "hospops.ml.forecast"]:
        r = subprocess.run([sys.executable, "-m", mod], env=env, cwd=ROOT, capture_output=True, text=True)
        assert r.returncode == 0, f"{mod} failed:\n{r.stderr[-3000:]}"
    for t in ["inpatient_stays", "daily_census", "daily_hospital", "kpi_monthly", "predictions.parquet",
              "forecast.parquet"]:
        assert (data / "curated" / t).exists(), t
    assert (tmp_path / "reports" / "model_metrics.json").exists()

    # UI layer, in a fresh interpreter that sees the same env
    code = f"""
import sys; sys.path.insert(0, {str(ROOT / 'app')!r})
from streamlit.testing.v1 import AppTest
at = AppTest.from_file({str(ROOT / 'app' / 'streamlit_app.py')!r}, default_timeout=180).run()
assert not at.exception, at.exception
assert any('Hospital Operations Command Centre' in m.value for m in at.markdown)
import data_access as da
d = da.load()
k = da.kpis(d['stays'], d['census'])
assert k['admissions'] == len(d['stays']) > 0
print('UI OK', k['admissions'])
"""
    r = subprocess.run([sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0 and "UI OK" in r.stdout, r.stdout[-2000:] + r.stderr[-3000:]
