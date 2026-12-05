import pytest


@pytest.fixture(autouse=True)
def _no_job_summary(monkeypatch):
    """In CI, keep the failures the tests stage on purpose out of the real job summary."""
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
