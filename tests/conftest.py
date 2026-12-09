import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "app"))


@pytest.fixture(scope="session")
def spark():
    from hospops.spark_utils import get_spark
    s = get_spark("hospops-tests", partitions=2)
    yield s
    s.stop()
