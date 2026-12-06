"""Preview/apply portable Codex settings, or export reviewed settings for comparison."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parent
PLUGIN = "pstack@pstack-claude"
PREFERENCES = {
    "model_reasoning_effort": {"none", "minimal", "low", "medium", "high", "xhigh"},
    "plan_mode_reasoning_effort": {"none", "minimal", "low", "medium", "high", "xhigh"},
    "model_verbosity": {"low", "medium", "high"},
}
BEGIN = "<!-- codex-fleet:pstack:begin -->"
END = "<!-- codex-fleet:pstack:end -->"


def portable(config):
    """Only known enum literals and a single boolean can leave this host."""
    result = {}
    for key, choices in PREFERENCES.items():
        value = config.get(key)
        if isinstance(value, str) and value in choices:
            result[key] = value
    plugins = config.get("plugins", {})
    if isinstance(plugins, dict) and isinstance(plugins.get(PLUGIN), dict):
        enabled = plugins[PLUGIN].get("enabled")
        if type(enabled) is bool:
            result["plugins"] = {PLUGIN: {"enabled": enabled}}
    return result


def render(config):
    lines = [f"{k} = {json.dumps(config[k])}" for k in PREFERENCES if k in config]
    if "plugins" in config:
        flag = config["plugins"][PLUGIN]["enabled"]
        lines.extend(["", f'[plugins."{PLUGIN}"]', f"enabled = {str(flag).lower()}"])
    return "\n".join(lines).strip() + "\n" if lines else ""


def merge_config(original, template):
    current = tomllib.loads(original)
    wanted = tomllib.loads(template)
    if wanted != portable(wanted):
        raise ValueError("Template contains unsupported settings or values")
    missing = {k: wanted[k] for k in PREFERENCES if k in wanted and k not in current}
    newline = "\r\n" if "\r\n" in original else "\n"
    changed = render(missing).replace("\n", newline) + original
    if "plugins" in wanted:
        plugins = current.get("plugins", {})
        if not isinstance(plugins, dict):
            raise ValueError("Existing plugins value is not a TOML table")
        if PLUGIN not in plugins:
            block = render({"plugins": wanted["plugins"]}).replace("\n", newline)
            changed += (newline if changed.endswith(newline) else newline * 2) if changed else ""
            changed += block
    # Inline TOML tables may be sealed. Detect that before writing either file.
    tomllib.loads(changed)
    return changed


def merge_instructions(original, template):
    newline = "\r\n" if "\r\n" in original else "\n"
    block = newline.join([BEGIN, template.strip().replace("\r\n", "\n").replace("\n", newline), END])
    if BEGIN in original or END in original:
        if original.count(BEGIN) != 1 or original.count(END) != 1 or original.index(BEGIN) > original.index(END):
            raise ValueError("Existing AGENTS markers are ambiguous. Inspect the file before retrying")
        first, rest = original.split(BEGIN)
        _, last = rest.split(END)
        return first + block + last
    if not original:
        return block + newline
    separator = newline if original.endswith(newline) else newline * 2
    return original + separator + block + newline


def read_file(path):
    if path.is_symlink():
        raise ValueError(f"Symlinked file requires manual review: {path.name}")
    return path.read_bytes() if path.exists() else None


def write_file(path, before, after):
    if before is not None:
        digest = hashlib.sha256(before).hexdigest()
        backup_dir = path.parent / "codex-fleet-backups"
        backup_dir.mkdir(mode=0o700, exist_ok=True)
        backup = backup_dir / f"{path.name}.{digest}.bak"
        try:
            descriptor = os.open(backup, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600)
        except FileExistsError:
            if backup.read_bytes() != before:
                raise ValueError(f"Backup has unexpected contents: {backup.name}")
        else:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(before)
        print(f"Local backup: {backup}")
    fd, temporary = tempfile.mkstemp(prefix=".codex-fleet-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(after)
        if before is not None:
            os.chmod(temporary, stat.S_IMODE(path.stat().st_mode))
        if read_file(path) != before:
            raise ValueError(f"{path.name} changed during setup. Retry")
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["preview", "apply", "export"])
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"))
    parser.add_argument("--output", type=Path, help="New portable TOML file for export")
    parser.add_argument("--config-template", type=Path, help="Merge missing preferences from a reviewed portable TOML file")
    args = parser.parse_args()
    home = args.home.expanduser().resolve()
    cfg = home / "config.toml"
    before_config = read_file(cfg)
    config = (before_config or b"").decode("utf-8-sig")
    if args.action == "export":
        if not args.output:
            parser.error("export requires --output")
        exported = render(portable(tomllib.loads(config)))
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(exported)
        print(f"Exported reviewed keys to {args.output}")
        return
    if args.output:
        parser.error("--output is only used with export")
    override = home / "AGENTS.override.md"
    before_override = read_file(override)
    if before_override and before_override.decode("utf-8-sig").strip():
        instructions, before_doc = override, before_override
    else:
        instructions = home / "AGENTS.md"
        before_doc = read_file(instructions)
    templates = ROOT / "templates"
    changes = [
        (cfg, before_config, merge_config(config, (args.config_template or templates / "config.toml").read_text(encoding="utf-8"))),
        (instructions, before_doc, merge_instructions((before_doc or b"").decode("utf-8-sig"),
                                                      (templates / "AGENTS.md").read_text(encoding="utf-8"))),
    ]
    if args.action == "apply":
        home.mkdir(parents=True, exist_ok=True, mode=0o700)
    for path, before, text in changes:
        after = text.encode("utf-8-sig" if before and before.startswith(b"\xef\xbb\xbf") else "utf-8")
        if before == after:
            print(f"Unchanged: {path}")
        elif args.action == "preview":
            print(f"Would update: {path}")
        else:
            write_file(path, before, after)
            print(f"Updated: {path}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
