import sys
from pathlib import Path

# Add the integration package to the path so tests can `import core`
sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "custom_components" / "nibeopt"),
)
