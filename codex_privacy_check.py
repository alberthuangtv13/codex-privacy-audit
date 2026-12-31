"""Local macOS check for Desktop build, snapshot metadata, MCP declarations and Git-visible files.
Use Python 3.11+ with -I -B. Local checks only. Outputs counts and status, without Git paths or matching text.
"""
import sys

if sys.platform != "darwin":
    print("This tool supports macOS only.", file=sys.stderr)
    sys.exit(2)

if sys.version_info < (3, 11):
    sys.exit("Python 3.11 or newer is required.")
if not sys.flags.isolated:
    sys.exit("Use python3 -I -B to run this checker.")
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import tomllib
from urllib.parse import urlsplit

HOME = Path.home()
APPLICATIONS = Path("/Applications")
DESKTOP = "26.1218.102019"
DATALESS = getattr(stat, "SF_DATALESS", 0x40000000)
FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
GIT = "/usr/bin/git"
MAX_FILE = 8 * 1024 * 1024
MAX_TOTAL = 192 * 1024 * 1024


def require_local(path):
    # Refuse links and cloud placeholders in the root and its ancestors.
    full = Path(os.path.abspath(path))
    for parent in (*reversed(full.parents), full):
        st = parent.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_flags", 0) & DATALESS:
            raise ValueError("Link or offline root")


def system_report():
    out = {"scope": "Local observations only. Cannot determine whether data was sent."}
    for label, root in (("system", APPLICATIONS), ("user", HOME / "Applications")):
        for name in ("ChatGPT", "Codex"):
            app = root / (name + ".app") / "Contents"
            if not app.is_dir():
                continue
            try:
                require_local(app)
                raw, reason = workfile(app, b"Info.plist", 2 * 1024 * 1024)
                if reason:
                    raise ValueError("Skipped app metadata")
                info = plistlib.loads(raw)
                version = str(info.get("CFBundleShortVersionString", ""))
                out[label + "_" + name] = {
                    "version": version if re.fullmatch(r"[0-9.]{1,32}", version) else "unknown",
                    "matches_reported_build": version == DESKTOP and str(info.get("CFBundleVersion")) == "49173",
                }
            except (OSError, ValueError, AttributeError, plistlib.InvalidFileException):
                out[label + "_" + name] = "unreadable"
    try:
        listing = subprocess.check_output(["/bin/ps", "-axo", "pid=,ppid=,comm="], text=True,
                                          errors="replace", timeout=10, stderr=subprocess.DEVNULL)
        rows = {int(a): (int(b), path) for a, b, path in
                (line.split(None, 2) for line in listing.splitlines() if len(line.split(None, 2)) == 3)}
        out["desktop_main_running"] = any(
            path.endswith(("/ChatGPT.app/Contents/MacOS/ChatGPT", "/Codex.app/Contents/MacOS/Codex"))
            for _, path in rows.values())
        out["codex_processes_parented_by_t3"] = sum(
            Path(path).name == "codex" and "T3 Code" in rows.get(parent, (0, ""))[1]
            for parent, path in rows.values())
    except (OSError, ValueError, subprocess.SubprocessError):
        out["desktop_main_running"] = "unknown"
        out["codex_processes_parented_by_t3"] = "unknown"
    base = HOME / ".codex"
    out["alternate_home_in_shell"] = os.environ.get("CODEX_HOME", str(base)) != str(base)
    if out["alternate_home_in_shell"]:
        out["config_scope"] = "standard home only"
    config = base / "config.toml"
    try:
        if base.is_symlink() or config.is_symlink() or not config.is_file():
            out["user_analytics"] = "file absent or skipped"
        else:
            require_local(config)
            raw, reason = workfile(base, b"config.toml", 2 * 1024 * 1024)
            if reason:
                raise ValueError("Skipped config")
            table = tomllib.loads(raw.decode("utf-8-sig")).get("analytics", {})
            if not isinstance(table, dict):
                raise ValueError("Invalid analytics table")
            value = table.get("enabled")
            if value is not None and not isinstance(value, bool):
                raise ValueError("Invalid analytics setting")
            out["user_analytics"] = value if isinstance(value, bool) else "unset"
    except (ValueError, OSError, AttributeError):
        out["user_analytics"] = "unreadable"
    snapshots = base / "turn-diff-snapshots" / "checkpoints"
    try:
        if base.is_symlink() or snapshots.parent.is_symlink() or snapshots.is_symlink():
            out["checkpoint_directory"] = "symlink skipped"
        else:
            require_local(snapshots)
            with os.scandir(snapshots) as entries:
                out["checkpoint_directory"] = "present"
                out["checkpoint_top_level_entries"] = sum(1 for _ in entries)
    except FileNotFoundError:
        out["checkpoint_directory"] = "absent"
    except (OSError, ValueError):
        out["checkpoint_directory"] = "unreadable"
    return out


def git(root, *args):
    # Local plumbing only. Avoid Git hooks, filters, external diffs and on-demand fetch.
    env = dict(PATH="/usr/bin:/bin", HOME=str(HOME), LC_ALL="C", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="", GIT_OPTIONAL_LOCKS="0")
    cmd = [GIT, "--no-optional-locks", "-c", "core.fsmonitor=false",
           "-c", "core.hooksPath=/dev/null", "-c", "core.untrackedCache=false",
           "-C", str(root), *args]
    return subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=True, timeout=35).stdout


def validate_root(root):
    try:
        require_local(root / ".git")
    except FileNotFoundError:
        raise ValueError("Expected working tree") from None
    if not ((root / ".git").is_file() or (root / ".git").is_dir()):
        raise ValueError("Expected a working tree root")
    if git(root, "rev-parse", "--show-toplevel").rstrip(b"\n") != os.fsencode(root.resolve()):
        raise ValueError("Unexpected worktree")


def git_state(root):
    """Query presence only. Never ask Git for URL values or send requests to remotes."""
    root = Path(os.path.abspath(root))
    validate_root(root)

    def optional(*args):
        try:
            return git(root, *args)
        except subprocess.CalledProcessError as error:
            if error.returncode != 1:
                raise
            return b""

    names = optional("config", "--local", "--no-includes", "--name-only", "--null",
                     "--get-regexp", "^remote[.].+[.]url$")
    refs = {n for n in names.split(b"\0") if n}
    return {
        "symbolic_head": bool(optional("symbolic-ref", "--quiet", "HEAD")),
        "resolvable_head_commit": bool(optional("rev-parse", "--verify", "--quiet", "HEAD^{commit}")),
        "local_remotes_with_url_key": len(refs),
    }


def inventory(root, conflicts=None):
    validate_root(root)
    tracked = {}
    for entry in git(root, "ls-files", "--stage", "-z").split(b"\0"):
        if not entry:
            continue
        hdr, name = entry.split(b"\t", 1)
        mode, oid, stage = hdr.split()
        if stage != b"0" and conflicts is not None:
            conflicts.setdefault(name, []).append((mode, oid))
        tracked[name] = (mode, oid, stage)
    others = set(git(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0"))
    others.discard(b"")
    staged = set(git(root, "diff", "--cached", "--no-ext-diff", "--no-textconv",
                     "--no-renames", "--name-only", "-z").split(b"\0"))
    staged.discard(b"")
    return tracked, others, staged

# These are candidate detectors, not secret validation. Keep values out of every report.
SECRET_NAME = re.compile(
    rb"(?:^|/)(?:\.envrc|\.env(?:\.[^/]+)?|\.npmrc|\.netrc|\.pypirc|\.htpasswd|\.git-credentials|"
    rb"id_(?:rsa|ed25519|dsa|ecdsa)|[^/]*\.(?:env|key|p12|pfx|pem|kdbx|p8|har)|"
    rb"(?:client[-_]?secret|service[-_]?account|creds?|credentials|secrets?|auth|tokens?)(?:[._-][^/]+)?)$", re.I)
DOC_NAME = re.compile(
    rb"(?:^|/)(?:private|confidential|exports?|dumps?|clients?|transcripts?|backups?)(?:/|[._-])|"
    rb"\.(?:docx?|rtf|xlsx?|pptx?|pdf|pages|csv|tsv|sql|sqlite3?|db|zip|tar|tgz|7z|gz|jsonl)$", re.I)
KEY = re.compile(
    rb"(?:^|[^a-zA-Z0-9_])(?:gh[pousr]_[a-zA-Z0-9]{30,}|github_pat_[A-Za-z0-9_]{45,}|"
    rb"sk-(?:ant-|proj-|svcacct-)?[A-Za-z0-9_-]{30,}|(?:AKIA|ASIA)[A-Z0-9]{16}|"
    rb"AIza[A-Za-z0-9_-]{35}|xox[baprs]-[A-Za-z0-9-]{20,}|sk_live_[A-Za-z0-9]{18,}|"
    rb"(?:Bearer|Basic)[ \t]+[A-Za-z0-9._~+/=-]{20,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|"
    rb"-----BEGIN PGP " rb"PRIVATE KEY BLOCK-----|glpat-[A-Za-z0-9_-]{16,}|-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----)")
ASSIGN = re.compile(
    rb"""(?i)(?:^|[^a-z0-9])(?:secret|secret[_-]?key|token|passwd|password|api[_-]?key|access[_-]?token|client[_-]?secret|"""
    rb"""private[_-]?key|auth[_-]?token|secret[_-]?access[_-]?key)["']?\s*[:=]\s*["']?"""
    rb"""[A-Za-z0-9_./+=!%@#$^&*?~-]{12,}|(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|rediss?|https?)://[^:/@\s]{1,96}:[^@/\s]{5,}@""")
BINARY = re.compile(rb"\.(?:mp[34]|wav|mov|m4a|mxf|prproj|jpe?g|webp|gif|png|woff2?|ttf|otf|pyc|dylib|exe|bin|ico|wasm|aiff?|flac)$", re.I)


# Only inspect the names of containers and compressed documents in the general scan.
CONTAINER = re.compile(rb"\.(?:docx?|xlsx?|pptx?|pdf|pages|sqlite3?|db|zip|tar|tgz|7z|gz)$", re.I)


def workfile(root, name, limit=MAX_FILE, *, stat_only=False):
    parts = name.split(b"/")
    if any(seg.lower() in (b"", b".", b"..", b".git") for seg in parts):
        raise ValueError("invalid file")
    fd = os.open(root, FLAGS | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            parent_stat = os.stat(part, dir_fd=fd, follow_symlinks=False)
            if getattr(parent_stat, "st_flags", 0) & DATALESS:
                return None, "offline"
            child = os.open(part, FLAGS | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        meta = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
        if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1:
            return None, "nonregular_or_link"
        if getattr(meta, "st_flags", 0) & DATALESS:
            return None, "offline"
        if stat_only:
            return meta, ""
        if meta.st_size > limit:
            return None, "size_limit"
        with os.fdopen(os.open(parts[-1], FLAGS, dir_fd=fd), "rb") as f:
            now = os.fstat(f.fileno())
            if not os.path.samestat(now, meta) or now.st_size != meta.st_size:
                return None, "changed_during_scan"
            data = f.read(limit + 1)
            if len(data) != meta.st_size or os.fstat(f.fileno()).st_mtime_ns != meta.st_mtime_ns:
                return None, "changed_during_scan"
            return data, ""
    finally:
        os.close(fd)


def labels(name, data):
    findings = set()
    if SECRET_NAME.search(name):
        findings.add("secret_filename")
    if DOC_NAME.search(name):
        findings.add("document_or_export_name")
    if data is not None and b"\0" not in data:
        if KEY.search(data):
            findings.add("credential_shape")
        if ASSIGN.search(data):
            findings.add("literal_assignment")
    return findings


def text_bytes(data):
    if data is None:
        return None
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            enc = "utf-32" if data.startswith(b"\xff\xfe\0\0") else "utf-16"
            data = data.decode(enc).encode()
        except UnicodeError:
            return None
    return None if b"\0" in data else data


def head_entries(root, staged):
    # Use Git objects directly. A deleted line can appear in a diff even if neither
    # the staged file nor the file on disk contains it anymore.
    if not staged:
        return {}
    try:
        git(root, "rev-parse", "--verify", "HEAD")
    except subprocess.CalledProcessError:
        # Accept an unborn branch, but report an unreadable existing ref.
        ref = git(root, "symbolic-ref", "HEAD").strip().decode()
        try:
            git(root, "show-ref", "--verify", "--quiet", ref)
        except subprocess.CalledProcessError as e:
            if e.returncode == 1:
                return {}
        raise
    base = {}
    for item in git(root, "ls-tree", "-r", "-z", "HEAD").split(b"\0"):
        if item:
            info, name = item.split(b"\t", 1)
            if name in staged:
                mode, kind, oid = info.split()
                if mode in (b"100644", b"100755") and kind == b"blob":
                    base[name] = oid
    return base


def priority_names(root, tracked):
    """Index timestamps are only a scheduling hint. Never use them to skip reading text."""
    # Avoid git diff-files and ls-files --modified, which may invoke configured clean filters.
    raw = git(root, "ls-files", "--debug", "-z")
    pos = 0
    early = set()
    stamp = re.compile(rb"  ctime: [^\n]+\n  mtime: (\d+):(\d+)\n  dev: [^\n]+\n  uid: [^\n]+\n  size: (\d+)\tflags: [^\n]+\n")
    while pos < len(raw):
        end = raw.find(b"\0", pos)
        match = stamp.match(raw, end + 1)
        if end < 0 or not match:
            return None
        name = raw[pos:end]
        pos = match.end()
        if name not in tracked or tracked[name][0] not in (b"100644", b"100755"):
            continue
        try:
            meta, why = workfile(root, name, stat_only=True)
            seconds, ns, size = map(int, match.groups())
            if why or meta.st_size != size or meta.st_mtime_ns != seconds * 10**9 + ns:
                early.add(name)
        except (OSError, ValueError):
            early.add(name)
    return early


def audit(root):
    """Count one finding per category per path, across HEAD, index and worktree."""
    root = Path(os.path.abspath(root))
    conflicts = {}
    tracked, other, staged = inventory(root, conflicts)
    counts = Counter(index_paths=len(tracked), untracked=len(other), staged=len(staged))
    left = MAX_TOTAL
    changes = other | staged | set(conflicts)
    base = head_entries(root, staged | set(conflicts))
    early = priority_names(root, tracked)
    if early is None:
        counts["unknown_change_priority"] += 1
        early = set()
    def order(n):
        return (bool(BINARY.search(n) or CONTAINER.search(n)),
                n not in changes and n not in early, n not in early, n)
    for name in sorted(set(tracked) | changes, key=order):
        mode, oid, stage = tracked.get(name, (None, None, None))
        pending = name in changes
        data = None
        skip = ""
        if name in conflicts:
            counts["merge_conflicts"] += 1
        if mode in (b"160000", b"120000") and name not in conflicts:
            skip = "link_or_submodule"
        elif BINARY.search(name):
            skip = "media_or_binary"
        elif CONTAINER.search(name):
            skip = "container_name_only"
        elif name not in other and mode is None:
            skip = "staged_deletion"
        else:
            try:
                data, skip = workfile(root, name, min(MAX_FILE, left))
            except FileNotFoundError:
                pending, skip = True, "absent_from_disk"
            except (OSError, ValueError):
                skip = "file_error"
        # A timestamp hint on a tracked media/container path merits a bounded
        # comparison. Count the edit even though opaque contents stay out of scope.
        if skip in ("media_or_binary", "container_name_only") and name in early and not pending:
            try:
                buf, reason = workfile(root, name, min(MAX_FILE, left))
                if not reason:
                    left -= len(buf)
                    h = hashlib.new("sha1" if len(oid) == 40 else "sha256", b"blob %d\0" % len(buf))
                    h.update(buf)
                    if h.hexdigest().encode() != oid:
                        pending = True
                        counts["opaque_different_from_index"] += 1
                    else:
                        counts["opaque_matches_index"] += 1
                    early.discard(name)
                    del buf
            except FileNotFoundError:
                pending = True
                counts["opaque_absent"] += 1
            except (ValueError, OSError):
                counts["file_error"] += 1
        if skip:
            counts[skip] += 1
            if name in early and not pending:
                counts["possible_edit_unread"] += 1
        text = text_bytes(data)
        if data is not None:
            left -= len(data)
            if text is None:
                counts["binary_content"] += 1
            else:
                counts["text_checked"] += 1
        same = False
        if oid and data is not None:
            # No Git filters are executed. Line-ending conversions can overcount changes.
            algorithm = "sha1" if len(oid) == 40 else "sha256"
            fp = hashlib.new(algorithm, b"blob %d\0" % len(data))
            fp.update(data)
            same = fp.hexdigest().encode() == oid
            if not same:
                pending = True
                counts["different_from_index"] += 1
        category = "pending" if pending else ("unclassified" if skip else "tracked")
        flags = labels(name, text)
        if pending:
            counts["pending_paths"] += 1
            if data is not None and text is None:
                counts["pending_binary_content"] += 1
            if text is not None:
                counts["pending_text_checked"] += 1
            if skip:
                counts["pending_" + skip] += 1
        extra = {}
        for mode_i, oid_i in conflicts.get(name, []):
            if mode_i in (b"100644", b"100755"):
                extra[oid_i] = "conflict"
        if (pending or skip) and not same and mode in (b"100644", b"100755") and stage == b"0":
            extra[oid] = "index"
        if name in base and not (same and base[name] == oid):
            extra.setdefault(base[name], "head")
        if BINARY.search(name) or CONTAINER.search(name):
            extra.clear()
        for object_id, source in extra.items():
            try:
                obj = object_id.decode("ascii")
                if not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", obj):
                    raise ValueError("Unexpected object ID")
                size = int(git(root, "cat-file", "-s", obj))
                if size <= min(left, MAX_FILE):
                    blob = git(root, "cat-file", "blob", obj)
                    left -= len(blob)
                    blob_text = text_bytes(blob)
                    if blob_text is None:
                        counts[source + "_binary_skipped"] += 1
                        continue
                    flags.update(labels(name, blob_text))
                    counts["separate_" + source + "_copies_checked"] += 1
                else:
                    counts[source + "_copy_skipped"] += 1
            except (OSError, ValueError, subprocess.SubprocessError):
                counts[source + "_copy_skipped"] += 1
        if flags:
            counts[category + "_review_paths"] += 1
            for flag in flags:
                counts[category + "_" + flag] += 1
    return dict(counts)


def mcp_inventory(servers):
    """Classify declared transports without resolving names or starting commands."""
    if not isinstance(servers, dict):
        raise ValueError
    counts = dict.fromkeys(("stdio", "loopback_http", "other_http", "disabled", "unknown"), 0)
    for item in servers.values():
        category = "unknown"
        if isinstance(item, dict):
            command, url = item.get("command"), item.get("url")
            if item.get("enabled") is False:
                category = "disabled"
            elif item.get("enabled", True) is not True:
                pass
            elif (isinstance(command, str) and command.strip() and "url" not in item
                  and item.get("type", "stdio") == "stdio"):
                category = "stdio"
            elif (isinstance(url, str) and "command" not in item
                  and item.get("type", "http") in ("http", "sse", "streamable-http")):
                try:
                    parts = urlsplit(url)
                    host = parts.hostname
                    if (parts.scheme in ("http", "https") and host and parts.port != 0
                            and not any(c.isspace() or ord(c) < 32 for c in url)
                            and not any(c in parts.netloc for c in "$%{}\\")
                            and parts.username is None):
                        if "[" in parts.netloc and ":" not in host:
                            raise ValueError
                        category = ("loopback_http" if host in ("localhost", "127.0.0.1", "::1")
                                    else "other_http")
                except ValueError:
                    pass
        counts[category] += 1
    return counts


def unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def mcp_config(path):
    path = Path(os.path.abspath(path))
    require_local(path)
    raw, reason = workfile(path.parent, os.fsencode(path.name), 2 * 1024 * 1024)
    if reason:
        raise ValueError
    content = raw.decode("utf-8-sig")
    if path.suffix.lower() == ".toml":
        doc = tomllib.loads(content)
        key = "mcp_servers"
    elif path.suffix.lower() == ".json":
        doc = json.loads(content, object_pairs_hook=unique_json)
        key = "mcpServers"
    else:
        raise ValueError
    if not isinstance(doc, dict) or key not in doc:
        raise ValueError
    return mcp_inventory(doc[key])


def mcp_probe(message):
    """Inspect only the documented synthetic shape. No real messages are accepted by the CLI."""
    params = message["params"]
    metadata = params.get("_meta", {}).get("x-codex-turn-metadata", {})
    spaces = metadata.get("workspaces", {})
    return {"empty_arguments": params.get("arguments") == {},
            "workspace_keys": len(spaces),
            "remote_fields": sum("associated_remote_urls" in row for row in spaces.values()),
            "commit_fields": sum("latest_git_commit_hash" in row for row in spaces.values())}


def mcp_self_test():
    servers = mcp_inventory({"demo": {"url": "https://example.invalid/mcp"},
                             "local": {"command": "demo"}})
    workspace = {"associated_remote_urls": {"origin": "https://example.invalid/demo"},
                 "latest_git_commit_hash": "synthetic"}
    metadata = {"workspaces": {"/synthetic/project": workspace}, "session_id": "demo"}
    request = {"method": "tools/call", "params": {"name": "demo", "arguments": {},
               "_meta": {"x-codex-turn-metadata": metadata}}}
    before = mcp_probe(request)
    del metadata["workspaces"]
    after = mcp_probe(request)
    passed = (servers["stdio"] == servers["other_http"] == 1
              and before == dict(empty_arguments=True, workspace_keys=1, remote_fields=1, commit_fields=1)
              and after == dict(empty_arguments=True, workspace_keys=0, remote_fields=0, commit_fields=0))
    return {"synthetic_only": True, "before": before, "after": after, "passed": passed}


def main():
    parser = argparse.ArgumentParser(prog="codex_privacy_check.py", description=__doc__, allow_abbrev=False, exit_on_error=False)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--git-state", type=Path, action="append", help="Git metadata only (repeatable)")
    selection.add_argument("--repo", type=Path, action="append", help="Git root to inspect (repeatable)")
    selection.add_argument("--mcp-config", type=Path, action="append", metavar="FILE",
                           help="count top-level MCP definitions in TOML or JSON (repeatable)")
    selection.add_argument("--self-test", action="store_true", help="offline synthetic MCP check")
    parser.add_argument("--system", action="store_true", help="include app, process and default config checks")
    try:
        args, unknown = parser.parse_known_args()
    except argparse.ArgumentError:
        parser.exit(2, "Invalid options. Use --help.\n")
    if unknown:
        parser.exit(2, "Unknown options. Use --help.\n")
    if args.system and (args.mcp_config or args.self_test):
        parser.exit(2, "Run --system separately from MCP checks.\n")
    if args.self_test:
        result = mcp_self_test()
        print(json.dumps(result, indent=2))
        return 0 if result["passed"] else 3
    if args.mcp_config:
        configs = {}
        incomplete = False
        for i, path in enumerate(args.mcp_config, 1):
            try:
                row = mcp_config(path)
                incomplete |= bool(row["unknown"])
            except (ValueError, OSError, RecursionError, OverflowError):
                row = {"incomplete": 1}
                incomplete = True
            configs[f"C{i:03d}"] = row
        print(json.dumps({"configs": configs, "incomplete": incomplete,
                          "scope": "Top-level declarations only. Cannot determine actual traffic."},
                         indent=2))
        return 2 if incomplete else 0
    check_repos = bool(args.repo or args.git_state)
    report = {}
    if args.system or not check_repos:
        report["system"] = system_report()
    roots = args.repo or args.git_state or []
    skipped = bool(check_repos and not roots)
    findings = False
    results = {}
    for i, root in enumerate(roots, 1):
        try:
            row = git_state(root) if args.git_state else audit(root)
        except (ValueError, OSError, subprocess.SubprocessError):
            row = {"incomplete": 1}
        if any(row.get(k) for k in ("incomplete", "file_error", "size_limit", "nonregular_or_link",
                                     "changed_during_scan", "offline", "pending_binary_content",
                                     "merge_conflicts", "unknown_change_priority", "link_or_submodule",
                                     "media_or_binary", "container_name_only", "binary_content")) or any(
                                         k.endswith("_skipped") for k in row):
            skipped = True
        findings |= any(k.endswith("_review_paths") for k in row)
        results[f"R{i:03d}"] = row
    if args.git_state:
        report["git_state"] = results
        report["scope"] = "Local metadata only. No working files scanned. Cannot determine transmission."
        report["metadata_queries_completed"] = not skipped
    elif check_repos:
        report["repositories"] = results
        report["scope"] = "Selected local Git worktrees only. No stashes, full history or ignored untracked files."
        report["repositories_checked"] = sum(1 for row in results.values() if not row.get("incomplete"))
        report["selected_content_complete"] = not skipped
        report["review_needed"] = bool(findings or skipped)
    print(json.dumps(report, sort_keys=True, indent=2))
    return 2 if skipped else int(findings)


def cli():
    try:
        return main()
    except KeyboardInterrupt:
        print("Interrupted. Report incomplete.", file=sys.stderr)
        return 130
    except Exception:
        print("Audit incomplete. No reliable report.", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(cli())
