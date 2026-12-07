import pytest

from tests.runner.stubs import Stubs


@pytest.fixture
def stubs(client) -> Stubs:
    """Replace the real executors with stubs for this test's app."""
    stubs = Stubs()
    client.app.state.runs.executors = stubs.executors
    return stubs
