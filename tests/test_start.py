"""What somebody meets who starts Pinchlight for the first time."""
import subprocess
import sys

import numpy as np
import pytest

from pinchlight import camera, desktop, known


def test_the_first_real_camera_is_taken():
    names = ["OBS Virtual Camera", "USB Camera", "Logitech BRIO"]
    assert camera.choose(names) == "USB Camera" and camera.choose(names, "brio") == "Logitech BRIO"
    assert camera.choose(names[:1]) == names[0] and camera.choose([]) is None and camera.choose(names, "Sony") is None


def test_a_missing_camera_is_named(monkeypatch):
    monkeypatch.setenv("PINCHLIGHT_CAMERA", "no such camera")
    with pytest.raises(RuntimeError, match="no such camera"):
        camera.pick()


def test_eyes_nobody_has_learned_yet(tmp_path):
    k = known.Known((34, 21), tmp_path)
    assert not k.ready and np.allclose(k(np.zeros(20)), (17, 10.5))
    assert desktop.learned((34, 21), tmp_path) is None
    assert desktop.reason("teach")[0] == "Eyes not learned yet"


def test_one_hand_never_loads_pytorch():
    code = "import sys; import pinchlight.desktop, pinchlight.bar, pinchlight.panel, pinchlight.watch, pinchlight.press; sys.exit('torch' in sys.modules or 'scipy' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_an_unknown_word_is_refused():
    r = subprocess.run([sys.executable, "-m", "pinchlight", "nose"], capture_output=True, text=True)
    assert r.returncode and "hand|eyes" in r.stderr
