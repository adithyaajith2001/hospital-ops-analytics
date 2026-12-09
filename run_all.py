"""One command to rebuild everything from data/raw:  python run_all.py [--skip-stream]

  1. inject SIMULATED faulty rows (once) so data-quality handling is demonstrated
  2. pipeline: ingest -> validate -> curate (PySpark)
  3. models: long-stay, 30-day return, LOS (Spark MLlib + scikit-learn)
  4. 14-day bed-demand forecast
  5. simulated stream replay (Spark Structured Streaming)
Each step is a separate process so a failure stops the run with a clear message.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = {**os.environ, "PYTHONPATH": str(ROOT / "src")}


def step(name, args):
    print(f"\n=== {name} ===", flush=True)
    r = subprocess.run([sys.executable, *args], cwd=ROOT, env=ENV)
    if r.returncode != 0:
        sys.exit(f"STEP FAILED: {name} (exit {r.returncode}). See logs/ for details.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-stream", action="store_true")
    ap.add_argument("--no-faults", action="store_true", help="do not add the simulated faulty rows")
    a = ap.parse_args()
    raw = Path(os.environ.get("HOSPOPS_DATA", ROOT / "data")) / "raw"
    if not a.no_faults and not (raw / "encounters_zz_INJECTED_FAULTS.csv").exists():
        step("inject simulated faults", ["scripts/inject_faults.py"])
    step("pipeline", ["-m", "hospops.pipeline"])
    step("train models", ["-m", "hospops.ml.train"])
    step("forecast", ["-m", "hospops.ml.forecast"])
    if not a.skip_stream:
        step("stream replay (simulated)", ["-m", "hospops.streaming", "--events", "240"])
    print("\nDone. Start the app with:  streamlit run app/streamlit_app.py")
