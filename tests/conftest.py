"""Test configuration for nibeopt."""

import sys
from pathlib import Path

import pytest

# Add the integration package to the path so tests can `import core`
sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "custom_components" / "nibeopt"),
)
# Add custom_components to the path for integration tests
sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "custom_components"),
)

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations for all tests."""
    yield
