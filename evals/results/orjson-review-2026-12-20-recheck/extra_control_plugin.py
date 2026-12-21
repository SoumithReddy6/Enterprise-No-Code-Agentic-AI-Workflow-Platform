import pytest

@pytest.fixture(autouse=True)
def review_setup_error(request):
    if request.node.name == 'test_clean_report_passes':
        raise RuntimeError('review probe: test setup error')
