"""Put FulcrumEngine/runtime on the import path for the tests in this folder."""
import sys
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime'
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))
