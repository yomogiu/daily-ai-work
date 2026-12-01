"""Set up this checkout and optionally select the local work vault and Outlook account."""

import argparse
import json
import os
import re
import subprocess
import sys
import shutil
import venv
from pathlib import Path

import today
import projects
from workvault import atomic_write, create_once


ROOT = Path(__file__).resolve().parent
SKILL_PATH = Path("skills/today/SKILL.md")
MANAGED = b"<!-- Managed by daily-ai-work bootstrap.py -->"


def install_skills(root):
    for source_path in sorted((root / "skills").glob("*/SKILL.md")):
        install_skill(root, source_path)


def install_skill(root, source_path):
    source = source_path.read_bytes()
    for host in (".agents", ".claude"):
        path = root / host / source_path.relative_to(root)
        if path.resolve() != path:
            raise ValueError(f"Skill destination points outside its expected location: {path}")
        if path.exists():
            old = path.read_bytes()
            if old == source:
                continue
            if MANAGED not in old.splitlines():
                raise ValueError(f"An existing skill already uses {path}. Move or rename it first.")
        atomic_write(path, source)


def install_agents(root):
    for client, host in (("codex", ".codex"), ("claude", ".claude")):
        for source in (root / "agents" / client).iterdir():
            path = root / host / "agents" / source.name
            if path.resolve() != path:
                raise ValueError(f"Agent destination is redirected: {path}")
            data = source.read_bytes()
            if path.exists():
                old = path.read_bytes()
                if old == data:
                    continue
                if not any(line in old.splitlines() for line in (MANAGED, b"# Managed by daily-ai-work bootstrap.py")):
                    raise ValueError(f"A custom agent already uses {path}")
            atomic_write(path, data)


def install_connections(root):
    for template, relative in (("codex.toml", ".codex/config.toml"), ("claude.json", ".mcp.json")):
        dest = root / relative
        if dest.resolve() != dest:
            raise ValueError(f"Connector config is redirected: {dest}")
        content = (root / "templates" / "connections" / template).read_text(encoding="utf-8")
        if not create_once(dest, content) and dest.read_text(encoding="utf-8") != content:
            print(f"Preserved {relative}; merge the endpoints from templates/connections/{template}.")
        else:
            print(f"Registered Slack and Notion endpoints in {relative}. Complete client OAuth to connect.")


def configure(args):
    config = today.settings()
    if args.vault:
        vault = Path(args.vault).expanduser().resolve(strict=True)
        if not vault.is_dir():
            raise ValueError("--vault must name an existing directory")
        config["vault"] = str(vault)
    if args.mailbox is not None:
        address = args.mailbox.strip()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+", address):
            raise ValueError("--mailbox must be the work account's SMTP address")
        config["mailbox"] = address
    if args.cutoff is not None:
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", args.cutoff):
            raise ValueError("--cutoff must be a local 24-hour time such as 18:00")
        config["cutoff"] = args.cutoff
    if args.vault or args.mailbox is not None or args.cutoff is not None:
        atomic_write(today.settings_path(), (json.dumps(config, indent=2) + "\n").encode())


def probe():
    try:
        today.vault_root()
        print("Obsidian: work vault is available.")
    except (ValueError, OSError) as error:
        print(f"Obsidian: {error}")
    try:
        today.outlook_inbox()
        print("Outlook: configured Inbox is accessible.")
    except Exception as error:  # COM errors vary with Outlook, policy, and session state.
        print(f"Outlook: unavailable. {error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", help="existing work-only Obsidian vault directory")
    parser.add_argument("--mailbox", help="SMTP address of the classic Outlook account")
    parser.add_argument("--cutoff", help="initial review baseline in workstation local time (default 18:00)")
    parser.add_argument("--project", help="create or reuse proj/SLUG")
    parser.add_argument("--clone", action="store_true", help="clone repositories configured for --project")
    parser.add_argument("--graph", action="store_true", help="install optional delegated Microsoft Graph dependencies")
    parser.add_argument("--mcp", action="store_true", help="register project OAuth endpoints for Slack and Notion")
    args = parser.parse_args()
    if args.clone and not args.project:
        parser.error("--clone needs --project SLUG")
    configure(args)
    install_skills(ROOT)
    install_agents(ROOT)
    if args.mcp:
        install_connections(ROOT)
    if args.project:
        projects.scaffold(args.project)
        if args.clone:
            projects.clone_repos(args.project)
    env = ROOT / ".venv"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        venv.EnvBuilder(with_pip=True).create(env)
    subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check",
                    "-e", str(ROOT) + ("[graph]" if args.graph else "")], check=True)
    subprocess.run([str(python), "-c", "from bootstrap import probe; probe()"], cwd=ROOT, check=True)
    for name in ("gh", "acli", "codex", "claude"):
        print(f"{name}: {'installed' if shutil.which(name) else 'not found on PATH'}")
    print("Setup complete. Start a fresh workplace session for today, eod, aside and everyone.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Setup failed: {error}")
