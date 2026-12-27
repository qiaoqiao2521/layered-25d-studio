#!/usr/bin/env python3
"""Public release gate: blocks personal paths, secrets, junk and broken README links."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
REPO_SLUG = "qiaoqiao2521/layered-25d-studio"
SKIP_CONTENT_PREFIXES = ()
SKIP_CONTENT_FILES = {
    "package-lock.json",
    "bun.lock",
    "tests/test_public_release_gate.py",
    "tools/public_release_gate.py",
}
ALLOWED_ACCOUNTS = {"qiaoqiao2521"}

P1_PATTERNS = [
    ("personal-home", re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+")),
    ("windows-home", re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+")),
]
P2_PATTERNS = [
    ("personal-account", re.compile(r"(?i)\b(?:weiyuyang|darringtreherne)\b")),
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("api-secret", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("credential-assignment", re.compile(r"(?i)\b(?:api[_-]?key|secret|token|password)\s*[:=]\s*['\"][A-Za-z0-9_\-]{16,}['\"]")),
    ("personal-email", re.compile(r"(?i)\b[\w.+-]+@(?:gmail|qq|163|126|outlook|hotmail|yahoo|icloud|foxmail)\.com\b")),
    ("private-ip", re.compile(r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b")),
]
JUNK_SUFFIXES = (".log", ".tmp", ".bak", ".db", ".sqlite", ".sqlite3", ".orig", ".swp", ".pyc")
JUNK_NAME_RE = re.compile(r"(?:^|/)(?:__pycache__|node_modules|dist|out|\.DS_Store)(?:/|$)|\.bak[-.]")
LOCK_ALLOW = {"package-lock.json", "bun.lock", "yarn.lock", "pnpm-lock.yaml", "uv.lock", "poetry.lock", "Cargo.lock"}
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def finding(priority: str, rule: str, path: str, line: int, detail: str) -> dict:
    return {"priority": priority, "rule": rule, "path": path, "line": line, "detail": detail}


def skip_content(rel: str) -> bool:
    rel = rel.replace("\\", "/")
    if rel in SKIP_CONTENT_FILES:
        return True
    return any(rel.startswith(p) for p in SKIP_CONTENT_PREFIXES)


def scan_content(rel: str, text: str) -> list[dict]:
    if skip_content(rel):
        return []
    out = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for rule, rx in P1_PATTERNS:
            for m in rx.finditer(line):
                if rule == "personal-home" and any(a in m.group(0) for a in ALLOWED_ACCOUNTS):
                    continue
                out.append(finding("P1", rule, rel, lineno, m.group(0)))
        for rule, rx in P2_PATTERNS:
            for m in rx.finditer(line):
                hit = m.group(0).lower()
                if any(a in hit for a in ALLOWED_ACCOUNTS):
                    continue
                out.append(finding("P2", rule, rel, lineno, hit[:80]))
    return out


def is_junk_path(rel: str) -> str | None:
    rel = rel.replace("\\", "/")
    base = rel.rsplit("/", 1)[-1]
    if any(part in {"__pycache__", "node_modules", "dist", "out"} or part == ".DS_Store" for part in rel.split("/")):
        return "junk-directory"
    if base == ".DS_Store":
        return "junk-file"
    if base == ".env":
        return "env-file"
    if base.endswith(JUNK_SUFFIXES) or JUNK_NAME_RE.search(rel):
        return "junk-file"
    if base.endswith(".lock") and base not in LOCK_ALLOW:
        return "stray-lockfile"
    return None


def git_run(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(root), *args],
        capture_output=True, text=True, check=False,
    )


def tracked_files(root: Path) -> list[str]:
    r = git_run(root, "ls-files", "-z")
    if r.returncode != 0:
        return []
    return [p for p in r.stdout.split("\0") if p]


def scan_worktree(root: Path) -> list[dict]:
    root = Path(root)
    out = []
    for rel in tracked_files(root):
        junk = is_junk_path(rel)
        if junk:
            out.append(finding("P3", junk, rel, 0, "tracked junk file"))
        if skip_content(rel):
            continue
        p = root / rel
        try:
            data = p.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:1024]:
            continue
        out.extend(scan_content(rel, data.decode("utf-8", errors="ignore")))
    return out


def scan_history(root: Path, base: str) -> list[dict]:
    root = Path(root)
    out = []
    names = git_run(root, "diff", "--name-status", "--diff-filter=A", f"{base}..HEAD")
    if names.returncode != 0:
        return [finding("P4", "history-diff-error", "", 0, (names.stderr or "git diff failed").strip())]
    for line in names.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            rel = parts[-1]
            junk = is_junk_path(rel)
            if junk:
                out.append(finding("P3", junk, rel, 0, "junk added in history"))
    diff = git_run(root, "diff", "--unified=0", "--no-color", f"{base}..HEAD")
    if diff.returncode != 0:
        return out
    current = None
    new_line = 0
    for raw in diff.stdout.splitlines():
        if raw.startswith("+++ b/"):
            current = raw[6:].strip()
            continue
        if raw.startswith("+++ /dev/null"):
            current = None
            continue
        if raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            new_line = int(m.group(1)) if m else 0
            continue
        if current and raw.startswith("+") and not raw.startswith("+++"):
            for f in scan_content(current, raw[1:]):
                f["line"] = new_line
                f["detail"] = f"{f['detail']} (in {base}..HEAD)"
                out.append(f)
            new_line += 1
    return out


def check_readme_links(root: Path, rel: str = "README.md") -> list[dict]:
    root = Path(root)
    path = root / rel
    if not path.exists():
        return []
    out = []
    text = path.read_text(encoding="utf-8", errors="ignore")
    for lineno, line in enumerate(text.splitlines(), 1):
        for m in LINK_RE.finditer(line):
            target = m.group(1).strip()
            if target.startswith("<") and ">" in target:
                target = target[1:target.index(">")]
            if not target or target.startswith(("#", "http://", "https://", "mailto:", "tel:")):
                continue
            target = target.split("#", 1)[0].split("?", 1)[0].strip()
            if not target:
                continue
            if not (root / unquote(target)).exists():
                out.append(finding("P4", "readme-link", rel, lineno, target))
    return out


def run_self_calibrate() -> tuple[float, list[dict], bool]:
    checks: list[dict] = []

    def add(name: str, ok: bool) -> None:
        checks.append({"name": name, "ok": bool(ok)})

    p1 = scan_content("docs/leak.md", "open /home/someone/private/file.txt")
    add("P1 personal home path", any(f["priority"] == "P1" for f in p1))
    p2a = scan_content("docs/leak.md", "author: weiyuyang")
    add("P2 personal account", any(f["rule"] == "personal-account" for f in p2a))
    p2b = scan_content("conf.py", 'api_key = "abcdefghijklmnopqrstuvwxyz123456"')
    add("P2 credential assignment", any(f["rule"] == "credential-assignment" for f in p2b))
    p2c = scan_content("id_rsa", "-----BEGIN PRIVATE KEY-----")
    add("P2 private key", any(f["rule"] == "private-key" for f in p2c))
    p2d = scan_content("docs/net.md", "http://192.168.1.20:8080")
    add("P2 private IP", any(f["rule"] == "private-ip" for f in p2d))
    p2e = scan_content("docs/mail.md", "contact someone@gmail.com")
    add("P2 personal email", any(f["rule"] == "personal-email" for f in p2e))
    for rel in ["debug.log", "backup.bak", "backup.bak-2026", "data.db", "cache.sqlite3", ".env", "src/__pycache__/a.pyc"]:
        add(f"P3 junk {rel}", bool(is_junk_path(rel)))
    clean_text = "https://github.com/__SLUG__\nhttp://localhost:5197/?workspace=hardware\ndev@example.com\n"
    add("clean text control", scan_content("README.md", clean_text) == [])
    add("clean path control", is_junk_path("README.md") is None and is_junk_path("package-lock.json") is None)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "docs").mkdir()
        (tmp / "docs" / "guide.md").write_text("ok\n", encoding="utf-8")
        (tmp / "README.md").write_text("[ok](docs/guide.md) [web](https://example.com)\n", encoding="utf-8")
        add("README valid links control", check_readme_links(tmp) == [])
        (tmp / "README.md").write_text("[bad](docs/missing.md)\n", encoding="utf-8")
        add("P4 broken README link", any(f["rule"] == "readme-link" for f in check_readme_links(tmp)))

        repo = tmp / "hist"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo, check=True)
        (repo / "a.txt").write_text("clean\n", encoding="utf-8")
        subprocess.run(["git", "add", "a.txt"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=repo, check=True)
        base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
        (repo / "b.txt").write_text("leak /home/someone/secret\n", encoding="utf-8")
        subprocess.run(["git", "add", "b.txt"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "oops"], cwd=repo, check=True)
        hist = scan_history(repo, base)
        add("P4 history personal path", any(f["priority"] == "P1" for f in hist))

    passed = sum(1 for c in checks if c["ok"])
    score = round(100.0 * passed / len(checks), 1) if checks else 0.0
    return score, checks, passed == len(checks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Public release gate for " + REPO_SLUG)
    parser.add_argument("--base", default=None, help="also scan commits base..HEAD")
    parser.add_argument("--fail-on-error", action="store_true", help="exit non-zero when findings exist")
    parser.add_argument("--self-calibrate", action="store_true", help="verify the gate detects synthetic leaks")
    parser.add_argument("--json", action="store_true", help="print machine-readable output")
    args = parser.parse_args(argv)

    if args.self_calibrate:
        score, checks, ok = run_self_calibrate()
        if args.json:
            print(json.dumps({"score": score, "checks": checks, "ok": ok}, ensure_ascii=False, indent=2))
        else:
            for c in checks:
                print(("PASS " if c["ok"] else "FAIL ") + c["name"])
            print(f"SELF-CALIBRATE: {score}% ({sum(1 for c in checks if c['ok'])}/{len(checks)} checks)")
        return 0 if ok else 1

    findings = scan_worktree(ROOT)
    scopes = ["worktree"]
    if args.base:
        findings.extend(scan_history(ROOT, args.base))
        scopes.append(f"history {args.base}..HEAD")
    findings.extend(check_readme_links(ROOT))
    scopes.append("README links")

    if args.json:
        print(json.dumps({"repo": REPO_SLUG, "scopes": scopes, "findings": findings}, ensure_ascii=False, indent=2))
    else:
        for f in findings:
            loc = f"{f['path']}:{f['line']}" if f["line"] else f["path"]
            print(f"[{f['priority']}] {f['rule']} {loc} -> {f['detail']}")
        print(f"public-release-gate: {len(findings)} finding(s) across {', '.join(scopes)}")
    if findings and args.fail_on_error:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
