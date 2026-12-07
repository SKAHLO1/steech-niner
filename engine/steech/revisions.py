"""Resolve and materialize scorer revisions from git.

A revision is always identified by its full commit SHA and the git tree SHA of the
scorer directory, so a bundle can prove it replayed exactly the same code.
"""
from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import tarfile
from dataclasses import dataclass
from pathlib import Path

from .canonical import load_json


class RevisionError(RuntimeError):
    pass


def steech_home() -> Path:
    home = Path(os.environ.get("STEECH_HOME", Path.cwd() / ".steech"))
    home.mkdir(parents=True, exist_ok=True)
    return home


def _git(args: list[str], cwd: str | Path | None = None, binary: bool = False):
    proc = subprocess.run(
        ["git", "-c", "core.autocrlf=false", *args],
        cwd=cwd,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RevisionError(f"git {' '.join(args)} failed: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout if binary else proc.stdout.decode().strip()


def local_repo(repo: str) -> Path:
    """Return a local path for `repo`, cloning remote URLs into the Steech cache."""
    if "://" not in repo and not repo.startswith("git@"):
        p = Path(repo).resolve()
        if not (p / ".git").exists() and not (p / "HEAD").exists():
            raise RevisionError(f"{repo} is not a git repository")
        return p
    key = hashlib.sha256(repo.encode()).hexdigest()[:16]
    dest = steech_home() / "repos" / key
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        _git(["clone", "--quiet", "--no-checkout", repo, str(dest)])
    return dest


def ensure_commit(repo_path: Path, rev: str, remote: str | None = None) -> None:
    try:
        _git(["cat-file", "-e", f"{rev}^{{commit}}"], cwd=repo_path)
    except RevisionError:
        if remote is None:
            raise
        _git(["fetch", "--quiet", "origin", rev], cwd=repo_path)


@dataclass(frozen=True)
class Revision:
    repo: str          # path or URL as given by the user
    commit: str        # full SHA
    tree: str          # tree SHA of `subdir` at `commit`
    subdir: str
    ref: str           # what the user asked for (branch, tag, short SHA)
    subject: str

    @property
    def short(self) -> str:
        return self.commit[:7]

    def to_json(self) -> dict:
        return {
            "repo": self.repo,
            "ref": self.ref,
            "commit": self.commit,
            "short": self.short,
            "tree": self.tree,
            "subdir": self.subdir,
            "subject": self.subject,
        }


def resolve(repo: str, rev: str, subdir: str = "") -> Revision:
    path = local_repo(repo)
    remote = repo if path != Path(repo).resolve() else None
    ensure_commit(path, rev, remote)
    commit = _git(["rev-parse", "--verify", f"{rev}^{{commit}}"], cwd=path)
    spec = f"{commit}:{subdir}" if subdir else f"{commit}^{{tree}}"
    tree = _git(["rev-parse", "--verify", spec], cwd=path)
    subject = _git(["log", "-1", "--format=%s", commit], cwd=path)
    return Revision(repo=repo, commit=commit, tree=tree, subdir=subdir, ref=rev, subject=subject)


def materialize(rev: Revision, adapter: str | None = None) -> Path:
    """Extract the revision's tree (plus optional adapter overlay) into the cache. Read-only use."""
    akey = ""
    if adapter:
        h = hashlib.sha256()
        for f in sorted(Path(adapter).rglob("*")):
            if f.is_file():
                h.update(f.relative_to(adapter).as_posix().encode())
                h.update(f.read_bytes())
        akey = "-a" + h.hexdigest()[:12]
    dest = steech_home() / "trees" / f"{rev.tree}{akey}"
    if dest.exists():
        return dest
    tmp = dest.with_name(dest.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    path = local_repo(rev.repo)
    args = ["archive", "--format=tar", rev.commit]
    if rev.subdir:
        args.append(rev.subdir)
    data = _git(args, cwd=path, binary=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        tf.extractall(tmp, filter="data")
    root = tmp / rev.subdir if rev.subdir else tmp
    if root != tmp:
        final_src = root
    else:
        final_src = tmp
    if adapter:
        for f in Path(adapter).rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                target = final_src / f.relative_to(adapter)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, target)
    if final_src != tmp:
        shutil.move(str(final_src), str(dest))
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        tmp.rename(dest)
    return dest


def scorer_manifest(tree_dir: Path) -> dict:
    mf = tree_dir / "steech.json"
    if not mf.exists():
        raise RevisionError("scorer revision has no steech.json (see docs/INTEGRATION.md for the contract)")
    m = load_json(mf)
    for key in ("entry",):
        if key not in m:
            raise RevisionError(f"steech.json is missing '{key}'")
    return m


def diff(repo: str, base: str, proposed: str, subdir: str = "") -> str:
    path = local_repo(repo)
    args = ["diff", "--no-color", base, proposed]
    if subdir:
        args += ["--", subdir]
    return _git(args, cwd=path)
