import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(scope="session")
def cfg():
    from canteen.config import load_config
    return load_config()


@pytest.fixture(scope="session")
def experiment():
    """One full, reproducible run of the pipeline (nothing written to disk)."""
    from canteen.pipeline import run_experiment
    return run_experiment(save=False, verbose=False)


@pytest.fixture(scope="session")
def ledger(experiment):
    return experiment["ledger"]
