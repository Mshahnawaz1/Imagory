import pytest

from imagory.ui.theme import apply_theme


@pytest.fixture(scope="session", autouse=True)
def startup_style(qapp):
    """Match app startup before any test creates widgets with the platform style."""
    apply_theme(qapp)
