"""Workspace project folders and independently owned GitHub checkouts."""
import json
import re
import subprocess
from pathlib import Path

from workvault import create_once, validate_slug

ROOT = Path(__file__).resolve().parent


def project_dir(project):
    path = ROOT / "proj" / validate_slug(project)
    if path.resolve() != path:
        raise ValueError("Project directory must be within this checkout.")
    return path


def scaffold(project):
    folder = project_dir(project)
    for template in (ROOT / "templates" / "project").iterdir():
        dest = folder / template.name
        if dest.resolve() != dest:
            raise ValueError("Project template destination is redirected.")
        create_once(dest, template.read_text(encoding="utf-8"))
    checkout = folder / "repo"
    if checkout.resolve() != checkout:
        raise ValueError("Project repo directory is redirected.")
    checkout.mkdir(exist_ok=True)
    return folder


def bindings(project):
    path = project_dir(project) / "connections.local.json"
    if path.resolve() != path:
        raise ValueError("Project bindings are redirected.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Project bindings must be a JSON object.")
    return data


def clone_repos(project):
    repos = bindings(project)["github_repos"]
    if not isinstance(repos, list):
        raise ValueError("github_repos must be a list of owner/name strings.")
    folder = project_dir(project) / "repo"
    targets = {}
    for repo in repos:
        if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9][\w-]*/[A-Za-z0-9][\w.-]*", repo, re.ASCII):
            raise ValueError("Use a GitHub owner/name in github_repos.")
        name = repo.split("/")[1]
        if name.endswith(".") or re.fullmatch(r"(?:con|aux|prn|nul|com[0-9]|lpt[0-9])(?:\..*)?", name, re.I):
            raise ValueError("Repository name is not a portable checkout directory.")
        dest = folder / name
        if dest.resolve() != dest or name.casefold() in targets:
            raise ValueError("Duplicate or redirected checkout destination.")
        targets[name.casefold()] = (repo, dest)
    for repo, dest in targets.values():
        if not dest.exists():
            subprocess.run(["gh", "repo", "clone", "github.com/" + repo, str(dest)], check=True)
            continue
        result = subprocess.run(["git", "-C", str(dest), "rev-parse", "--show-toplevel"],
                                check=True, text=True, capture_output=True)
        if Path(result.stdout.strip()).resolve() != dest:
            raise ValueError(f"{dest} is not an independent checkout.")
        remote = subprocess.run(["git", "-C", str(dest), "remote", "get-url", "origin"],
                                check=True, text=True, capture_output=True).stdout.strip()
        expected = {f"https://github.com/{repo}", f"git@github.com:{repo}", f"ssh://git@github.com/{repo}"}
        if remote.casefold().removesuffix(".git") not in {url.casefold() for url in expected}:
            raise ValueError(f"Existing origin at {dest} differs from the configured repository.")
    return [str(dest) for _, dest in targets.values()]


def configured_projects():
    return sorted(p.parent.name for p in (ROOT / "proj").glob("*/connections.local.json")
                  if p.is_file() and p.resolve() == p)
