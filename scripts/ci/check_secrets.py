#!/usr/bin/env python3
"""Fail if tracked files contain credentials that must never be committed.

Usage:  python scripts/ci/check_secrets.py [--root PATH]

It scans the files git tracks (falls back to walking the tree when git is missing) for:
  * credential literals that were once published in this repository,
  * private keys, AWS access-key ids and JWT-shaped tokens,
  * a non-empty SECRET_KEY assignment inside .env-style files,
  * committed .env files (only *.example is allowed).
Exit status 0 = clean, 1 = findings (printed as file:line: reason). Matched values are never printed.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

# Literals that were previously committed. Rotate any live use of them; they stay forbidden.
FORBIDDEN_LITERALS = (
    "Paventra2024!",
    "TeamAlpha2024!",
    "PaventraProd2026!",
    "coordinator123",
    "paventra_secure_dev_password",
)

PATTERNS = {
    "private key block": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    "AWS access key id": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "JWT-shaped token": re.compile(r"\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}"),
}
ENV_SECRET = re.compile(r"^[ \t]*(?:SECRET_KEY|SUPABASE_KEY|GOOGLE_CLIENT_SECRET)[ \t]*=[ \t]*['\"]?([^\s'\"#]{8,})", re.M)

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache", "dist", ".venv", "venv"}
SKIP_PREFIXES = ()
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf", ".pptx", ".docx", ".mp4", ".mov", ".pt",
                 ".parquet", ".crc", ".zip", ".db", ".xml", ".ico", ".svg", ".woff", ".woff2"}
SKIP_NAMES = {"package-lock.json"}
SELF = "scripts/ci/check_secrets.py"
# Placeholders that are fine inside .env-style templates.
PLACEHOLDER = re.compile(r"(?i)^(<.*>|your[-_].*|change[-_]?me.*|example.*|xxx+|\*+|placeholder.*)$")


def tracked_files(root: Path) -> list[str]:
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True).stdout
        return [p for p in out.decode("utf-8", "replace").split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        found = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for name in filenames:
                found.append(os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/"))
        return found


def scan(root: Path) -> list[str]:
    findings: list[str] = []
    for rel in tracked_files(root):
        norm = rel.replace("\\", "/")
        path = root / norm
        if (
            norm == SELF
            or any(norm.startswith(p) for p in SKIP_PREFIXES)
            or path.suffix.lower() in SKIP_SUFFIXES
            or path.name in SKIP_NAMES
            or any(part in SKIP_DIRS for part in norm.split("/"))
            or not path.is_file()
        ):
            continue

        name = path.name
        if name == ".env" or (name.startswith(".env.") and not name.endswith((".example", ".sample", ".template"))):
            findings.append(f"{norm}:1: committed environment file (only *.example is allowed)")

        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        for lineno, line in enumerate(text.splitlines(), 1):
            for literal in FORBIDDEN_LITERALS:
                if literal in line:
                    findings.append(f"{norm}:{lineno}: forbidden credential literal")
            for label, pattern in PATTERNS.items():
                if pattern.search(line):
                    findings.append(f"{norm}:{lineno}: {label}")

        if name.startswith(".env") or name.endswith(".env"):
            for match in ENV_SECRET.finditer(text):
                if not PLACEHOLDER.match(match.group(1)):
                    lineno = text.count("\n", 0, match.start()) + 1
                    findings.append(f"{norm}:{lineno}: non-empty secret value in an env file")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=Path(__file__).resolve().parents[2], type=Path)
    args = parser.parse_args()
    findings = scan(args.root)
    if findings:
        print("Secret scan FAILED:")
        for item in findings:
            print("  " + item)
        return 1
    print("Secret scan passed: no forbidden literals or credential-shaped values found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
