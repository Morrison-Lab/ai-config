"""rf.sh tries only MODEL when it is set, and the whole chain when it is not."""
import os
import shutil
import subprocess
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(_HERE), "lib"))
from findbash import native_bash  # noqa: E402


def models_tried(tmp_path, model):
    shutil.copy(os.path.join(_HERE, "rf.sh"), tmp_path)
    shutil.copy(os.path.join(_HERE, "error-patterns.txt"), tmp_path)
    (tmp_path / "argon.sh").write_text('echo "$MODEL" >> tried.txt\necho nothing > "out-o_r-7.txt"\n', encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "MODEL"}
    if model:
        env["MODEL"] = model
    result = subprocess.run([native_bash(), "rf.sh", "o/r", "7", ""], cwd=tmp_path, env=env,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 1, result.stdout + result.stderr
    return (tmp_path / "tried.txt").read_text(encoding="utf-8").split()


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not installed")
def test_a_set_model_replaces_the_chain(tmp_path):
    assert models_tried(tmp_path, "my-model") == ["my-model"]


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not installed")
def test_the_chain_runs_without_model(tmp_path):
    tried = models_tried(tmp_path, None)
    assert tried[0] == "gemini-4-argon-medium" and len(tried) == 4
