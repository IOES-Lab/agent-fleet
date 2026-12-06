"""Install the fleet's pinned pstack plugin in the current Codex profile (Python 3.11+)."""

import argparse
import filecmp
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

MARKET = "pstack-claude"
PLUGIN = "pstack@pstack-claude"
URL = "https://github.com/michael-denyer/pstack-claude.git"
REVISION = "1ab6b82cbacb04897094e1a3870357882e1e616d"
VERSION = "0.9.158"


def run(executable, *args):
    binary = shutil.which(executable)
    if binary is None:
        raise ValueError(f"Install {executable} and make it available on PATH.")
    result = subprocess.run([binary, *args], text=True, encoding="utf-8",
                            errors="replace", stdout=subprocess.PIPE, check=True)
    return result.stdout.strip()


def codex_rows(key, *args):
    return json.loads(run("codex", "plugin", *args, "--json"))[key]


def same_source(source):
    return source in (URL, URL.removesuffix(".git"))


def marketplace(home):
    config_file = home / "config.toml"
    config = tomllib.loads(config_file.read_text(encoding="utf-8-sig")) if config_file.exists() else {}
    configured = config.get("marketplaces", {}).get(MARKET)
    rows = [r for r in codex_rows("marketplaces", "marketplace", "list") if r["name"] == MARKET]
    if not rows and configured is None:
        return None
    if (len(rows) != 1 or not configured or configured.get("ref") != REVISION
            or not same_source(configured.get("source"))):
        raise ValueError("Existing pstack marketplace has a different or unverifiable pin. Preserve it and reconcile locally.")
    descriptor = rows[0].get("marketplaceSource", {})
    if descriptor.get("sourceType") != "git" or not same_source(descriptor.get("source")):
        raise ValueError("Active marketplace source conflicts with the pinned repository.")
    root = Path(rows[0]["root"])
    if run("git", "-C", str(root), "rev-parse", "HEAD") != REVISION:
        raise ValueError("Marketplace checkout differs from the pinned revision.")
    changes = run("git", "-C", str(root), "status", "--porcelain", "--untracked-files=normal")
    if changes == "?? .codex-marketplace-install.json":
        receipt = json.loads((root / ".codex-marketplace-install.json").read_text(encoding="utf-8"))
        if same_source(receipt.get("source")) and receipt.get("revision") == REVISION and receipt.get("ref_name") == REVISION:
            changes = ""
    if changes:
        raise ValueError("Marketplace checkout has local modifications. Preserve them and reconcile locally.")
    return root


def verify_cache(home, root):
    source = root / "plugins" / "pstack"
    cache = home / "plugins" / "cache" / MARKET / "pstack" / VERSION
    for tree in (source, cache):
        if not (tree / "skills/poteto-mode/SKILL.md").is_file():
            raise ValueError("Missing poteto-mode in plugin source or local cache.")
    source_files = {p.relative_to(source) for p in source.rglob("*") if p.is_file()}
    cache_files = {p.relative_to(cache) for p in cache.rglob("*") if p.is_file()}
    if source_files != cache_files or any(
        not filecmp.cmp(source / name, cache / name, shallow=False) for name in source_files
    ):
        raise ValueError("Installed plugin files differ from the pinned marketplace. Inspect the local cache.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "apply", "verify"), default="plan", nargs="?")
    action = parser.parse_args().action
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    print(f"{run('codex', '--version')} | {home}")
    root = marketplace(home)
    installed = codex_rows("installed", "list")
    other = [r["pluginId"] for r in installed if r["name"] == "pstack" and r["pluginId"] != PLUGIN]
    if other:
        raise ValueError("A different pstack installation is present: " + ", ".join(other))
    plugin = next((r for r in installed if r["pluginId"] == PLUGIN), None)
    if plugin and (root is None or plugin["version"] != VERSION or not plugin["enabled"]):
        raise ValueError("Existing pstack version or enablement differs. Preserve the existing choice and reconcile locally.")
    if plugin:
        verify_cache(home, root)
        print(f"Verified {PLUGIN} {VERSION} at {REVISION}; no changes.")
        return
    if action == "verify":
        raise ValueError("Pinned pstack plugin is not installed.")
    if root is None:
        print(f"Register marketplace {URL} at {REVISION}")
        if action == "apply":
            run("codex", "plugin", "marketplace", "add", URL, "--ref", REVISION)
            root = marketplace(home)
            if root is None:
                raise ValueError("Codex did not register the marketplace in this profile.")
    print(f"Install {PLUGIN} {VERSION}")
    if action == "apply":
        run("codex", "plugin", "add", PLUGIN)
        rows = codex_rows("installed", "list", "--marketplace", MARKET)
        if not any(r["pluginId"] == PLUGIN and r["enabled"] and r["version"] == VERSION for r in rows):
            raise ValueError("Installed plugin did not pass the Codex registration check.")
        verify_cache(home, root)
        print(f"Verified installed files for {PLUGIN} {VERSION} at {REVISION}.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"pstack bootstrap stopped: {error}")
