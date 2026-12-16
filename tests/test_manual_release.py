import subprocess

import pytest

from scripts import deploy_production as deploy


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    git("init", "-q")
    git("config", "core.autocrlf", "false")
    f = tmp_path / "측정 기록.txt"
    f.write_bytes(b"a\nb\n")
    git("add", ".")
    git("-c", "user.name=QA", "-c", "user.email=qa@example.com", "commit", "-qm", "initial")
    return f, git


def test_eol_only(checkout):
    f, git = checkout
    f.write_bytes(b"a\r\nb\r\n")
    deploy.clean_line_endings(True)
    assert f.read_bytes() == b"a\r\nb\r\n"
    deploy.clean_line_endings()
    assert f.read_bytes() == b"a\nb\n"
    git("diff", "--exit-code")


@pytest.mark.parametrize("change", ["text", "staged", "untracked", "deleted", "space", "binary"])
def test_preserve(checkout, change):
    f, git = checkout
    f.write_bytes(b"a\r\nb\r\n")
    if change == "text":
        f.write_bytes(b"edit\n")
    elif change == "space":
        f.write_bytes(b"a \nb\n")
    elif change == "staged":
        git("add", ".")
    elif change == "untracked":
        (f.parent / "notes").write_bytes(b"test")
    elif change == "deleted":
        f.unlink()
    else:
        f.write_bytes(b"a\0b")
    before = f.read_bytes() if f.exists() else None
    with pytest.raises(RuntimeError):
        deploy.clean_line_endings()
    assert (f.read_bytes() if f.exists() else None) == before


def test_scheduled_call_is_inert(monkeypatch):
    monkeypatch.setattr(deploy.sys, "argv", ["deploy_production.py"])
    assert deploy.main() == 0


def test_mixed_release_published_with_lf(checkout):
    f, git = checkout
    f.write_bytes(b"a\r\nb\n")
    git("add", ".")
    (f.parent / ".gitattributes").write_text("*.txt text eol=lf\n")
    git("add", ".gitattributes")
    git("-c", "user.name=QA", "-c", "user.email=qa@example.com", "commit", "-qm", "mixed")
    f.write_bytes(b"a\nb\n")
    git("add", "--renormalize", ".")
    git("-c", "user.name=QA", "-c", "user.email=qa@example.com", "commit", "-qm", "lf")
    target = deploy.run("git", "rev-parse", "HEAD")
    git("switch", "--detach", "HEAD~1")
    f.write_bytes(b"a\nb\n")
    mixed = deploy.clean_line_endings(target=target)
    assert mixed == [f.name]
    deploy.advance_release(target, mixed)
    assert not deploy.run("git", "status", "--porcelain")
    assert deploy.run("git", "rev-parse", "HEAD") == target
