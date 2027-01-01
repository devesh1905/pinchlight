"""Where things are. HOME holds only numbers and choices; delete the folder to forget everything."""
import os
from pathlib import Path

HOME = Path(os.environ.get("PINCHLIGHT_HOME") or Path.home() / ".pinchlight")
MODELS = Path(os.environ.get("PINCHLIGHT_MODELS") or Path(__file__).parent / "models")
BULLSEYE = HOME / "bullseye"        # a copy of github.com/bigspinai/bullseye, only for eyes + hand
