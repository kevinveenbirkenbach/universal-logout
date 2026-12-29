import shlex
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _mounts_of_lint():
    printed = subprocess.run(
        ["make", "--dry-run", "lint"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    words = shlex.split(printed)
    return [
        value
        for flag, value in zip(words, words[1:], strict=False)
        if flag == "-v"
    ]


def test_every_linter_gets_the_checkout_read_only():
    mounts = _mounts_of_lint()
    assert any(mount.startswith(f"{REPO_ROOT}:") for mount in mounts)
    assert [mount for mount in mounts if not mount.endswith(":ro")] == []
