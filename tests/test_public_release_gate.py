import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import public_release_gate as gate


def test_self_calibrate_full():
    score, checks, ok = gate.run_self_calibrate()
    assert ok is True
    assert score == 100.0
    assert checks and all(c["ok"] for c in checks)


def test_clean_text_no_finding():
    text = "Visit https://github.com/qiaoqiao2521/layered-25d-studio or http://localhost:5197\ncontact dev@example.com\n"
    assert gate.scan_content("README.md", text) == []


def test_personal_path_detected():
    fs = gate.scan_content("docs/x.md", "located at /home/someone/private/file\n")
    assert any(f["priority"] == "P1" for f in fs)


def test_account_detected():
    fs = gate.scan_content("docs/x.md", "author: weiyuyang\n")
    assert any(f["rule"] == "personal-account" for f in fs)


def test_private_ip_and_email_detected():
    ip = gate.scan_content("docs/x.md", "http://192.168.1.20:8080\n")
    mail = gate.scan_content("docs/x.md", "someone@gmail.com\n")
    assert any(f["rule"] == "private-ip" for f in ip)
    assert any(f["rule"] == "personal-email" for f in mail)


def test_secret_detected():
    fs = gate.scan_content("conf.py", "api_key = 'abcdefghijklmnopqrstuvwxyz123456'\n")
    assert any(f["rule"] == "credential-assignment" for f in fs)
    pk = gate.scan_content("id_rsa", "-----BEGIN PRIVATE KEY-----\n")
    assert any(f["rule"] == "private-key" for f in pk)


def test_junk_paths():
    for p in ["debug.log", "backup.bak", "x.bak-1", "data.db", "cache.sqlite3", "src/__pycache__/a.pyc", ".env"]:
        assert gate.is_junk_path(p), p
    for p in ["README.md", "package-lock.json", "bun.lock", "src/main.ts", ".env.example"]:
        assert not gate.is_junk_path(p), p


def test_readme_links(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("hi\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("[ok](docs/guide.md) [web](https://example.com)\n", encoding="utf-8")
    assert gate.check_readme_links(tmp_path) == []
    (tmp_path / "README.md").write_text("[bad](docs/missing.md)\n", encoding="utf-8")
    fs = gate.check_readme_links(tmp_path)
    assert any(f["rule"] == "readme-link" for f in fs)


def test_history_scan(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "dev@example.com")
    git("config", "user.name", "Dev")
    (tmp_path / "a.txt").write_text("clean\n", encoding="utf-8")
    git("add", "a.txt")
    git("commit", "-q", "-m", "base")
    base = subprocess.run(["git", "-C", str(tmp_path), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    (tmp_path / "b.txt").write_text("leak /home/someone/secret\n", encoding="utf-8")
    git("add", "b.txt")
    git("commit", "-q", "-m", "oops")
    fs = gate.scan_history(tmp_path, base)
    assert any(f["priority"] == "P1" for f in fs)


def test_current_worktree_clean():
    assert gate.scan_worktree(gate.ROOT) == []
