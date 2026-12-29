import os
import re
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _mounts_of_lint(tmp_path):
    (tmp_path / "docker").symlink_to(shutil.which("echo"))
    printed = subprocess.run(
        ["make", "--silent", "lint"],
        cwd=REPO_ROOT,
        env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return re.findall(r"-v (\S+)", printed)


def test_every_linter_gets_the_checkout_read_only(tmp_path):
    mounts = _mounts_of_lint(tmp_path)
    assert any(mount.startswith(f"{REPO_ROOT}:") for mount in mounts)
    assert [mount for mount in mounts if not mount.endswith(":ro")] == []
