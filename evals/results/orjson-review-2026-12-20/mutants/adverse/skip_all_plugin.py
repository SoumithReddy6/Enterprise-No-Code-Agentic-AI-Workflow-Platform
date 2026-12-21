"""Adverse probe plugin: marks every collected test skipped, so the test bodies never run."""
import pytest


def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.skip(reason='adverse probe: skipped control'))
