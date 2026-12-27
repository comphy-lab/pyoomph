#!/usr/bin/env python3
"""Mirror upstream and prepare an unpromoted merge; never write upstream."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import quote

FORK = "https://github.com/comphy-lab/pyoomph.git"
UPSTREAM = "https://github.com/cdiddens/pyoomph.git"
TOKEN_ENV_KEYS = ("GH_TOKEN", "GITHUB_TOKEN", "COMPHY_SYNC_TOKEN")
WORKFLOW_PATH = ".github/workflows"


def collected_secrets(*extra: str) -> list[str]:
    secrets = [value for value in extra if value]
    for key in TOKEN_ENV_KEYS:
        value = os.environ.get(key, "")
        if value:
            secrets.append(value)
    derived: list[str] = []
    for secret in secrets:
        derived.append(base64.b64encode(("x-access-token:" + secret).encode()).decode())
        derived.append(quote(secret, safe=""))
    unique: list[str] = []
    for secret in (*secrets, *derived):
        if secret and secret not in unique:
            unique.append(secret)
    unique.sort(key=len, reverse=True)
    return unique


def redact_secrets(text: str, *extra: str) -> str:
    if not text:
        return text
    redacted = text
    for secret in collected_secrets(*extra):
        redacted = redacted.replace(secret, "***")
    return redacted


def format_command_error(exc: BaseException) -> str:
    chunks: list[str] = []
    for part in (getattr(exc, "stderr", None), getattr(exc, "stdout", None)):
        if isinstance(part, bytes):
            part = part.decode("utf-8", errors="replace")
        if part:
            chunks.append(part.strip())
    if not chunks:
        chunks.append(str(exc))
    return redact_secrets("\n".join(chunks).strip())


def git(root: Path, *args: str, check: bool = True, env=None):
    result = subprocess.run(
        ["git", "-C", str(root), *args], text=True, capture_output=True,
        check=False, env=env, timeout=180,
    )
    if result.stdout:
        result.stdout = redact_secrets(result.stdout)
    if result.stderr:
        result.stderr = redact_secrets(result.stderr)
    if check and result.returncode:
        detail = (result.stderr or result.stdout or "").strip()
        command = " ".join(("git", *args))
        raise RuntimeError(detail or f"{command} exited {result.returncode}")
    return result


def revision(root: Path, ref: str) -> str:
    return git(root, "rev-parse", "--verify", ref).stdout.strip()


def ancestor(root: Path, old: str, new: str) -> bool:
    result = git(root, "merge-base", "--is-ancestor", old, new, check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr)
    return result.returncode == 0


def anonymous_environment():
    environment = {
        key: value for key, value in os.environ.items()
        if not key.startswith("GIT_CONFIG")
        and key not in {"GIT_ASKPASS", "SSH_ASKPASS", "GH_TOKEN", "GITHUB_TOKEN", "COMPHY_SYNC_TOKEN"}
    }
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="/bin/false")
    return environment


def publish_environment(token: str):
    """Authenticate fork pushes with the given token; ignore checkout credentials."""
    environment = anonymous_environment()
    auth = base64.b64encode(("x-access-token:" + token).encode()).decode()
    environment.update(
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="http.https://github.com/comphy-lab/pyoomph.git.extraheader",
        GIT_CONFIG_VALUE_0="AUTHORIZATION: basic " + auth,
    )
    return environment


def workflow_paths(root: Path, old: str, new: str) -> list[str]:
    if old == new:
        return []
    return git(root, "diff", "--name-only", old, new, "--", WORKFLOW_PATH).stdout.splitlines()


def qualify_current(root: Path, expected: str, run_head: str, fork: str, upstream: str) -> dict:
    """Bind a read-only qualification to the workflow's exact comphy commit."""
    if not re.fullmatch(r"[0-9a-f]{40}", expected) or expected != run_head:
        raise RuntimeError("Expected SHA must match the full workflow head SHA")
    env = anonymous_environment()
    branch = "refs/heads/comphy"
    git(root, "init", "--quiet", env=env)
    git(root, "fetch", "--no-tags", fork, f"{branch}:refs/remotes/fork/comphy",
        "refs/heads/develop:refs/remotes/fork/develop", env=env)
    if revision(root, "refs/remotes/fork/comphy") != expected:
        raise RuntimeError("The comphy tip differs from the requested qualification SHA")
    git(root, "fetch", "--no-tags", upstream, "refs/heads/develop", env=env)
    observed = revision(root, "FETCH_HEAD")
    if not ancestor(root, "refs/remotes/fork/develop", observed):
        raise RuntimeError("Upstream develop diverged from the fork mirror")
    upstream_bases = git(root, "merge-base", "--all", expected, observed, env=env).stdout.split()
    if len(upstream_bases) != 1:
        raise RuntimeError("Could not identify a unique contained upstream develop revision")
    current = git(root, "ls-remote", "--exit-code", fork, branch, env=env).stdout.split()
    if current != [expected, branch]:
        raise RuntimeError("The comphy tip changed during qualification")
    return {
        "schema_version": 1,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "fork": fork,
        "upstream": upstream,
        "comphy_sha": expected,
        "candidate_sha": expected,
        "candidate_ref": "comphy",
        "status": "current",
        "published": False,
        "publication": "not-requested",
        "qualification": {
            "mode": "current-comphy",
            "expected_sha": expected,
            "contained_upstream_sha": upstream_bases[0],
            "observed_upstream_sha": observed,
        },
    }


def publishable_revision(root: Path, old: str, new: str, *, allow_workflows: bool) -> tuple[str, list[str]]:
    """Last fast-forward of old..new that does not change workflow files, unless reviewed."""
    paths = workflow_paths(root, old, new)
    if allow_workflows or not paths:
        return new, paths
    safe = old
    for commit in git(root, "rev-list", "--reverse", "--topo-order",
                      "--ancestry-path", f"{old}..{new}").stdout.split():
        if workflow_paths(root, old, commit):
            break
        safe = commit
    return safe, paths


def prepare(root: Path, fork: str, upstream: str, *, publish=False,
            publish_workflows=False, push_env=None, report=None):
    """Use a fresh disposable repository. URLs are injectable only for offline tests."""
    git(root, "init", "--quiet")
    git(root, "config", "user.name", "CoMPhy maintenance")
    git(root, "config", "user.email", "noreply@comphy-lab.org")
    git(root, "config", "commit.gpgsign", "false")
    git(root, "config", "core.hooksPath", str(root / "disabled-hooks"))
    git(root, "remote", "add", "fork", fork)
    git(root, "remote", "add", "upstream", upstream)
    git(root, "remote", "set-url", "--push", "upstream", "disabled://upstream")
    git(root, "fetch", "--no-tags", "fork", "+refs/heads/*:refs/remotes/fork/*")
    git(root, "fetch", "--no-tags", "upstream",
        "refs/heads/main:refs/remotes/upstream/main",
        "refs/heads/develop:refs/remotes/upstream/develop", env=anonymous_environment())
    base = revision(root, "refs/remotes/fork/comphy")
    if report is None:
        report = {}
    report.update({"schema_version": 1, "checked_at": datetime.now(timezone.utc).isoformat(),
              "fork": fork, "upstream": upstream,
              "comphy_sha": base, "mirrors": {}, "candidate_sha": base,
              "candidate_ref": "comphy", "candidate_created": False,
              "status": "current", "published": False, "publication": "not-requested",
              "workflow_gate": {}})
    refspecs = []
    for branch in ("main", "develop"):
        old = revision(root, f"refs/remotes/fork/{branch}")
        new = revision(root, f"refs/remotes/upstream/{branch}")
        if not ancestor(root, old, new):
            raise RuntimeError(f"{branch}: upstream diverged from mirrored {old}; no refs published")
        target, paths = publishable_revision(root, old, new, allow_workflows=publish_workflows)
        report["mirrors"][branch] = {
            "before": old, "after": new, "publish": target, "workflow_paths": paths,
        }
        if paths and target != new:
            report["workflow_gate"][branch] = {
                "blocked": new, "publishable": target, "paths": paths,
            }
        if old != target:
            refspecs.append(f"{target}:refs/heads/{branch}")

    development = report["mirrors"]["develop"]["publish"]
    if not ancestor(root, development, base):
        ref = f"sync/upstream-{base[:12]}-{development[:12]}"
        git(root, "checkout", "--detach", base)
        result = git(root, "merge", "--no-ff", "--no-edit", development,
                     "-m", f"Merge upstream develop {development[:12]} for review", check=False)
        if result.returncode:
            conflicts = git(root, "diff", "--name-only", "--diff-filter=U").stdout.splitlines()
            if not conflicts:
                raise RuntimeError(result.stderr or result.stdout)
            report.update(status="conflict", conflicts=conflicts, candidate_sha="", candidate_ref="")
        else:
            candidate = revision(root, "HEAD")
            previous = git(root, "rev-parse", "--verify", f"refs/remotes/fork/{ref}", check=False)
            if previous.returncode == 0:
                existing = previous.stdout.strip()
                parents = git(root, "show", "-s", "--format=%P", existing).stdout.strip().split()
                if parents != [base, development] or revision(root, existing + "^{tree}") != revision(root, candidate + "^{tree}"):
                    raise RuntimeError(f"Existing {ref} differs from proposed merge; no refs published")
                candidate = existing
            else:
                refspecs.append(f"{candidate}:refs/heads/{ref}")
                report["candidate_created"] = True
            report.update(status="candidate", candidate_sha=candidate, candidate_ref=ref)
    elif report["workflow_gate"]:
        report["status"] = "workflow-review"

    report["intended_refspecs"] = refspecs
    if publish and refspecs:
        # Only fast-forward refspecs, atomically, to the fork. Never --force/--mirror.
        report.update(publication="push-started", published=None)
        git(root, "push", "--atomic", "fork", *refspecs, env=push_env)
        report.update(publication="push-confirmed", published=True)
        actual = dict(line.split()[::-1] for line in git(root, "ls-remote", "fork", "refs/heads/*").stdout.splitlines())
        for spec in refspecs:
            sha, ref = spec.split(":", 1)
            if actual.get(ref) != sha:
                raise RuntimeError(f"Readback mismatch for {ref}")
        report["publication"] = "readback-verified"
    elif publish:
        report["publication"] = "no-changes"
    return report


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--publish-workflows", action="store_true",
                        help="Publish mirrored refs that update .github/workflows after review")
    parser.add_argument("--qualify-current", metavar="EXPECTED_SHA",
                        help="Qualify the current comphy commit without mirroring upstream")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    publish_workflows = args.publish_workflows or env_flag("PUBLISH_WORKFLOWS")
    if args.qualify_current is not None:
        if args.publish or publish_workflows:
            parser.error("--qualify-current cannot publish refs")
        if (os.environ.get("GITHUB_REPOSITORY") != "comphy-lab/pyoomph"
                or os.environ.get("GITHUB_REF") != "refs/heads/comphy"
                or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"):
            parser.error("Current-tip qualification requires manual dispatch on the fork comphy branch")
    if publish_workflows and not args.publish:
        parser.error("--publish-workflows requires --publish")
    env = os.environ.copy()
    if args.publish:
        if os.environ.get("GITHUB_REPOSITORY") != "comphy-lab/pyoomph":
            parser.error("Publishing is restricted to comphy-lab/pyoomph Actions")
        if publish_workflows:
            token = os.environ.get("COMPHY_SYNC_TOKEN", "")
            if not token:
                parser.error("COMPHY_SYNC_TOKEN is required to publish workflow files")
        else:
            token = os.environ.get("GH_TOKEN", "")
            if not token:
                parser.error("GH_TOKEN is required")
        env = publish_environment(token)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    report = {"status": "error", "published": False}
    try:
        with tempfile.TemporaryDirectory(prefix="comphy-sync-", dir=args.report.parent) as directory:
            if args.qualify_current is not None:
                report = qualify_current(Path(directory), args.qualify_current,
                                         os.environ.get("GITHUB_SHA", ""), FORK, UPSTREAM)
            else:
                prepare(Path(directory), FORK, UPSTREAM, publish=args.publish,
                        publish_workflows=publish_workflows, push_env=env, report=report)
    except (RuntimeError, subprocess.SubprocessError) as exc:
        report["error"] = format_command_error(exc)
        report["status"] = "error"
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if report["status"] in ("error", "conflict", "workflow-review"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
