import pytest

from ringscope.models.detector import Inspector
from ringscope.settings import HOME


@pytest.fixture(scope="session")
def model():
    return Inspector()


@pytest.fixture(scope="session")
def line():
    return (HOME / "media" / "line.mp4").read_bytes()
