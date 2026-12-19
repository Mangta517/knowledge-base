"""Inventory public repositories and maintain commit-pinned GitHub snapshots."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import quote

import yaml

from lint_kb import (
    ROOT, SHA, SLUG, SNAPSHOT_FILES, checked_snapshot_path, git_blob_sha, load_notes, load_yaml,
    read_source_anchor_specs, redact_secrets, secret_hits, snapshot_inventory_errors, source_cache_paths, source_text,
    valid_source_path,
)

REGISTRY = ROOT / "registry.yaml"
FIELDS = (
    "nameWithOwner,description,defaultBranchRef,visibility,isPrivate,isFork,isArchived,"
    "stargazerCount,primaryLanguage,pushedAt,diskUsage,url"
)
SKIP_DIRS = {"node_modules", ".git", "build", "dist", "target", "__pycache__"}
CORE_PRIORITY = {"watch", "bootloader", "flight"}
KNOWLEDGE_BASE_REPO = "mangta517/knowledge-base"
DRIFT_LABELS = {
    "unavailable": "已不在公开清单",
    "ignored": "已忽略",
    "no_default_branch": "无默认分支",
    "untracked": "未入库新仓",
    "snapshot_outdated": "远端 HEAD 尚未拉取快照",
    "content_outdated": "快照已更新，待刷新档案",
    "up_to_date": "已最新",
}


class GitHubError(ValueError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def gh(*args, decode=True, raw=False):
    env = os.environ.copy()
    env.update(GH_PROMPT_DISABLED="1", GH_PAGER="cat", GH_NO_UPDATE_NOTIFIER="1")
    result = subprocess.run(["gh", *args], env=env, capture_output=True)
    if result.returncode:
        status = re.search(rb"\bHTTP (\d{3})\b", result.stderr)
        if status:
            code = int(status[1])
            raise GitHubError(f"GitHub HTTP {code} ({args[0]})", code)
        raise GitHubError(f"gh {args[0]} 失败，请检查 gh auth status 和 GitHub 网络连接")
    if raw:
        return result.stdout
    stdout = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    if decode:
        return json.loads(stdout)
    return stdout


def inventory(owner):
    if not owner:
        owner = gh("api", "user")["login"]
    repos = gh("repo", "list", owner, "--limit", "200", "--visibility", "public", "--json", FIELDS)
    if len(repos) == 200:
        endpoint = f"users/{owner}/repos?type=owner&per_page=100"
        pages = gh("api", "--paginate", "--slurp", endpoint)
        full_names = {repo["full_name"].casefold() for page in pages for repo in page if not repo["private"]}
        if len(full_names) > len(repos):
            repos = gh("repo", "list", owner, "--limit", str(len(full_names)), "--visibility", "public", "--json", FIELDS)
        names = {repo["nameWithOwner"].casefold() for repo in repos}
        if names != full_names:
            raise ValueError("两次 GitHub 盘点结果不一致，请重试")
    return owner, {
        repo["nameWithOwner"].casefold(): repo
        for repo in repos if repo["visibility"] == "PUBLIC" and not repo["isPrivate"]
    }


def guessed_tier(repo, core_names):
    if repo["nameWithOwner"].casefold() == KNOWLEDGE_BASE_REPO:
        return "ignore"
    if repo["isFork"] or not repo.get("defaultBranchRef") or not repo["diskUsage"]:
        return "ignore"
    name = repo["nameWithOwner"].split("/")[-1].lower()
    if re.fullmatch(r"(?:test|demo|hello-world|tmp)(?:[-_.]?\d+)?", name) and repo["diskUsage"] < 16:
        return "ignore"
    if name in core_names:
        return "core"
    if repo["isArchived"]:
        return "archive"
    return "active"


def default_domains(repo):
    name = repo["nameWithOwner"].lower()
    language = (repo["primaryLanguage"] or {}).get("name", "")
    if language in {"C", "C++", "Assembly"} or re.search(r"stm32|mspm|gd32|esp32|bootloader|watch|flight", name):
        return ["embedded"]
    if language in {"Java", "Kotlin"}:
        return ["mobile"]
    return ["software"]


def unique_id(name, occupied):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "repo"
    slug = base
    number = 2
    while slug in occupied:
        slug = f"{base}-{number}"
        number += 1
    return slug


def discovered(registry, owner, repos):
    current = registry["repos"]
    by_repo = {item["repo"].casefold(): key for key, item in current.items()}
    candidates = [
        repo for repo in repos.values()
        if guessed_tier(repo, set()) == "active" and default_domains(repo) == ["embedded"]
    ]
    candidates.sort(key=lambda repo: (repo["stargazerCount"], repo["diskUsage"]), reverse=True)
    core_names = {
        repo["nameWithOwner"].split("/")[-1].lower() for repo in candidates
        if repo["nameWithOwner"].split("/")[-1].lower() in CORE_PRIORITY
    }
    for repo in candidates:
        if len(core_names) >= 5:
            break
        core_names.add(repo["nameWithOwner"].split("/")[-1].lower())
    for name, repo in sorted(repos.items()):
        key = by_repo.get(name)
        if key is None:
            key = unique_id(repo["nameWithOwner"].split("/")[-1], current)
        branch = repo["defaultBranchRef"] or {}
        language = repo["primaryLanguage"] or {}
        item = current.setdefault(key, {})
        item.update({
            "repo": repo["nameWithOwner"], "repo_url": repo["url"], "visibility": "public",
            "available": True, "is_fork": repo["isFork"], "is_archived": repo["isArchived"],
            "default_branch": branch.get("name"), "primary_language": language.get("name"),
            "stars": repo["stargazerCount"], "pushed_at": repo["pushedAt"],
        })
        item.setdefault("tier", guessed_tier(repo, core_names))
        item.setdefault("publish_policy", "public")
        item.setdefault("domains", default_domains(repo))
        item.setdefault("snapshot_commit", None)
        item.setdefault("synced_commit", None)
    for item in current.values():
        if item["repo"].casefold() not in repos:
            item["available"] = False
    return {"owner": owner, "repos": dict(sorted(current.items()))}


def write_text(path, content):
    hits = list(secret_hits(content))
    if hits:
        label, line = hits[0]
        raise ValueError(f"{path.relative_to(ROOT)}:{line}: 疑似凭据 ({label})")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_registry(registry):
    write_text(REGISTRY, yaml.safe_dump(registry, allow_unicode=True, sort_keys=False))


def head(repo):
    branch = quote(repo["defaultBranchRef"]["name"], safe="")
    return gh("api", f"repos/{repo['nameWithOwner']}/commits/{branch}")


def blocked_path(path, kind):
    parts = PurePosixPath(path).parts
    directories = parts[:-1]
    if kind == "tree":
        directories = parts
    return any(part.lower() in SKIP_DIRS for part in directories)


def tree_entries(repository, tree_sha):
    endpoint = f"repos/{repository}/git/trees/"
    result = gh("api", f"{endpoint}{tree_sha}?recursive=1")
    if not result["truncated"]:
        return {entry["path"]: entry for entry in result["tree"] if not blocked_path(entry["path"], entry["type"])}
    entries = {}
    pending = [("", tree_sha)]
    while pending:
        prefix, sha = pending.pop()
        result = gh("api", endpoint + sha)
        if result["truncated"]:
            raise ValueError(f"{repository}: 单层目录树超出 GitHub API 上限")
        for entry in result["tree"]:
            path = prefix + entry["path"]
            if blocked_path(path, entry["type"]):
                continue
            entries[path] = entry
            if entry["type"] == "tree":
                pending.append((path + "/", entry["sha"]))
    return entries


def tree_paths(repository, tree_sha):
    return list(tree_entries(repository, tree_sha))


def download_readme(repository, sha):
    try:
        return gh("api", f"repos/{repository}/readme?ref={sha}", "-H", "Accept: application/vnd.github.raw+json", decode=False)
    except GitHubError as error:
        if error.status != 404:
            raise
        return "# README\n\n此提交没有 GitHub 可识别的 README。\n"


def source_paths_by_project():
    paths = {}
    for spec in read_source_anchor_specs():
        if not isinstance(spec, dict):
            raise ValueError("source_anchors.yaml: 源码精讲项必须是映射")
        key, path = spec.get("project_id"), spec.get("path")
        if not isinstance(key, str) or not re.fullmatch(SLUG, key) or not valid_source_path(path):
            raise ValueError("source_anchors.yaml: project_id 或 .c/.h 相对路径非法")
        paths.setdefault(key, set()).add(path)
    return {key: sorted(project_paths) for key, project_paths in paths.items()}


def cached_sources(key, meta, paths):
    blobs = meta.get("source_blobs", {})
    if not isinstance(blobs, dict):
        raise ValueError(f"{key}: meta.json 的 source_blobs 必须是映射")
    cached = {}
    for path in paths:
        source = checked_snapshot_path(key, "sources", *path.split("/"))
        if source.is_file():
            raw = source.read_bytes()
            if blobs.get(path) == git_blob_sha(raw):
                source_text(raw, path)
                cached[path] = raw
    return cached


def stage_sources(staged, repository, sha, paths, entries, cached):
    blobs = {}
    spelling = {}
    for path in paths:
        entry = entries.get(path, {})
        if entry.get("type") != "blob" or entry.get("mode") not in {"100644", "100755"}:
            raise ValueError(f"{path}: 固定提交中须为普通 C 文件，禁止符号链接")
        for prefix in (PurePosixPath(path), *PurePosixPath(path).parents):
            name = prefix.as_posix()
            if spelling.setdefault(name.casefold(), name) != name:
                raise ValueError(f"{path}: 源码缓存路径大小写冲突")
        raw = cached.get(path)
        if raw is None:
            endpoint = f"repos/{repository}/contents/{quote(path)}?ref={sha}"
            raw = gh("api", endpoint, "-H", "Accept: application/vnd.github.raw+json", raw=True)
        source_text(raw, path)
        if git_blob_sha(raw) != entry["sha"]:
            raise ValueError(f"{path}: 源码字节与固定提交的 Git blob 不一致")
        target = staged / "sources" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        blobs[path] = entry["sha"]
    return blobs


def replace_snapshot(staged, directory, updated_registry=None):
    backup = staged.with_name(staged.name + ".previous")
    if directory.exists():
        directory.replace(backup)
    try:
        staged.replace(directory)
        if updated_registry is not None:
            write_registry(updated_registry)
    except (OSError, ValueError):
        if directory.exists():
            directory.replace(staged)
        if backup.exists():
            backup.replace(directory)
        raise
    if backup.exists():
        shutil.rmtree(backup, ignore_errors=True)


def snapshot_has_source_cache(key):
    if checked_snapshot_path(key, "sources").exists():
        return True
    meta_path = checked_snapshot_path(key, "meta.json")
    if not meta_path.is_file():
        return False
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    return isinstance(meta, dict) and "source_blobs" in meta


def sync_pinned_sources(key, item, paths, force=False):
    directory = checked_snapshot_path(key)
    sources = checked_snapshot_path(key, "sources")
    if not paths and not snapshot_has_source_cache(key):
        return
    sha = item.get("snapshot_commit")
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise ValueError(f"{key}: 请先同步固定 SHA 的项目快照")
    meta_path = checked_snapshot_path(key, "meta.json")
    if not meta_path.is_file():
        raise ValueError(f"{key}: 缺少固定 SHA 的快照元数据，请先同步项目快照")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if not isinstance(meta, dict) or meta.get("commit") != sha or meta.get("repo") != item["repo"]:
        raise ValueError(f"{key}: 快照元数据的仓库或提交与 registry.yaml 不一致")
    if paths:
        local_tree = checked_snapshot_path(key, "tree.txt").read_text(encoding="utf-8").splitlines()
        if not set(paths).issubset(local_tree):
            raise ValueError(f"{key}: 源码路径不在固定 SHA 的 tree.txt 中")
    cached = {}
    if force:
        for path in paths:
            checked_snapshot_path(key, "sources", *path.split("/"))
    else:
        cached = cached_sources(key, meta, paths)
        if paths and set(cached) == set(meta.get("source_blobs", {})) == source_cache_paths(sources) == set(paths):
            print(f"源码已最新 {key} {sha[:12]}（{len(paths)} 个文件）", flush=True)
            return
    repository = item["repo"]
    entries = {}
    if paths:
        commit = gh("api", f"repos/{repository}/git/commits/{sha}")
        if commit.get("sha") != sha:
            raise ValueError(f"{key}: GitHub 返回的提交与 snapshot_commit 不一致")
        entries = tree_entries(repository, commit["tree"]["sha"])
    with TemporaryDirectory(dir=directory.parent, prefix=f".{key}-") as temporary:
        staged = Path(temporary)
        blobs = stage_sources(staged, repository, sha, paths, entries, cached)
        meta.pop("source_blobs", None)
        if blobs:
            meta["source_blobs"] = blobs
        for name in ("tree.txt", "readme.md"):
            shutil.copyfile(checked_snapshot_path(key, name), staged / name)
        write_text(staged / "meta.json", json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
        replace_snapshot(staged, directory)
    print(f"已同步源码 {key} {sha[:12]}（{len(paths)} 个文件）", flush=True)


def snapshot_matches(key, sha):
    if not all(checked_snapshot_path(key, name).is_file() for name in SNAPSHOT_FILES):
        return False
    meta_path = checked_snapshot_path(key, "meta.json")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    return isinstance(meta, dict) and meta.get("commit") == sha


def sync_one(key, item, repo, force=False, registry=None, source_paths=()):
    directory = checked_snapshot_path(key)
    repository = repo["nameWithOwner"]
    commit = head(repo)
    sha = commit["sha"]
    if not force and sha == item.get("snapshot_commit") and snapshot_matches(key, sha):
        sync_pinned_sources(key, item, source_paths)
        print(f"已最新 {key} {sha[:12]}", flush=True)
        return

    tree_sha = commit["commit"]["tree"]["sha"]
    entries = {}
    if source_paths:
        entries = tree_entries(repository, tree_sha)
        paths = entries.keys()
    else:
        paths = tree_paths(repository, tree_sha)
    readme = download_readme(repository, sha)
    info = {
        "id": key, "repo": repository, "repo_url": repo["url"], "description": repo["description"],
        "visibility": "public", "default_branch": repo["defaultBranchRef"]["name"],
        "commit": sha, "commit_date": commit["commit"]["committer"]["date"],
        "is_fork": repo["isFork"], "is_archived": repo["isArchived"],
        "primary_language": (repo["primaryLanguage"] or {}).get("name"),
        "stars": repo["stargazerCount"],
    }
    files = {
        "tree.txt": "\n".join(sorted(paths)) + "\n",
        "readme.md": readme.strip("\ufeff\r\n") + "\n",
    }
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory.parent, prefix=f".{key}-") as temporary:
        staged = Path(temporary)
        if source_paths:
            info["source_blobs"] = stage_sources(staged, repository, sha, source_paths, entries, {})
        files["meta.json"] = json.dumps(info, ensure_ascii=False, indent=2) + "\n"
        for name, content in files.items():
            write_text(staged / name, content)

        updated_registry = None
        if registry is not None and item.get("snapshot_commit") != sha:
            updated = {**registry["repos"], key: {**item, "snapshot_commit": sha}}
            updated_registry = {**registry, "repos": updated}
        replace_snapshot(staged, directory, updated_registry)
    item["snapshot_commit"] = sha
    print(f"已同步 {key} {sha[:12]}", flush=True)


def drift_rows(registry, repos):
    registered = {item["repo"].casefold() for item in registry["repos"].values()}
    for key, item in registry["repos"].items():
        repo = repos.get(item["repo"].casefold())
        current = item.get("synced_commit")
        snapshot = item.get("snapshot_commit")
        remote = None
        if repo is None:
            status = "unavailable"
        elif item["tier"] == "ignore":
            status = "ignored"
        elif not repo["defaultBranchRef"]:
            status = "no_default_branch"
        else:
            remote = head(repo)["sha"]
            if not current and not snapshot:
                status = "untracked"
            elif remote != snapshot:
                status = "snapshot_outdated"
            elif snapshot != current:
                status = "content_outdated"
            else:
                status = "up_to_date"
        yield {
            "id": key, "repo": item["repo"], "synced_commit": current, "snapshot_commit": snapshot,
            "remote_head": remote, "status": status,
        }
    for name in sorted(repos.keys() - registered):
        yield {
            "id": None, "repo": repos[name]["nameWithOwner"], "synced_commit": None, "snapshot_commit": None,
            "remote_head": None, "status": "untracked",
        }


def drift(registry, repos, as_json=False):
    rows = drift_rows(registry, repos)
    if as_json:
        print(json.dumps(list(rows), ensure_ascii=False, indent=2))
        return
    print("ID / Repo\t知识档案 SHA\t快照 SHA\t远端 HEAD\t状态", flush=True)
    for row in rows:
        commits = [(row[field] or "-")[:12] for field in ("synced_commit", "snapshot_commit", "remote_head")]
        print(row["id"] or row["repo"], *commits, DRIFT_LABELS[row["status"]], sep="\t", flush=True)


def require_public_repo(repository):
    remote = gh("api", f"repos/{repository}", "--jq", "{private, visibility}")
    if remote.get("private") is not False or remote.get("visibility") != "public":
        raise ValueError("源仓当前不是公开仓库")


def check_public_sources(registry):
    notes, errors = load_notes()
    errors.extend(snapshot_inventory_errors(registry["repos"]))
    if not errors:
        repositories = {
            note.meta["repo"].casefold() for note in notes.values()
            if note.meta["type"] == "project" and note.meta["draft"] is False
        }
        repositories.update(
            item["repo"].casefold() for item in registry["repos"].values() if item.get("snapshot_commit")
        )
        for repository in sorted(repositories):
            try:
                require_public_repo(repository)
            except (OSError, ValueError) as error:
                errors.append(f"{repository}: {error}")
    if errors:
        for error in errors:
            print(f"ERROR {redact_secrets(error)}", file=sys.stderr)
        return 1
    print(f"已实时确认 {len(repositories)} 个发布来源均为公开仓库。")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--discover", action="store_true")
    action.add_argument("--sync", nargs="?", const="", metavar="ID")
    action.add_argument("--sync-sources", nargs="?", const="", metavar="ID", help="按已登记的快照 SHA 缓存精讲源码")
    action.add_argument("--check-drift", action="store_true")
    action.add_argument("--check-public", action="store_true", help="实时检查公开档案和快照的源仓可见性")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--force", action="store_true", help="强制重新下载选定快照")
    parser.add_argument("--json", action="store_true", help="将漂移报告输出为 JSON")
    args = parser.parse_args()
    target = args.sync
    if args.sync_sources is not None:
        target = args.sync_sources
    if (args.all and target != "") or (target == "" and not args.all):
        parser.error("使用 --sync <id> / --sync --all 或 --sync-sources <id> / --sync-sources --all")
    if args.force and target is None:
        parser.error("--force 仅用于 --sync 或 --sync-sources")
    if args.json and not args.check_drift:
        parser.error("--json 仅用于 --check-drift")
    lock = None
    try:
        if args.discover or target is not None:
            lock_path = ROOT / ".snapshot-sync.lock"
            with lock_path.open("x"):
                lock = lock_path
        registry = {"owner": None, "repos": {}}
        if REGISTRY.exists():
            registry = load_yaml(REGISTRY)
        if args.check_public:
            return check_public_sources(registry)
        if args.sync_sources is None:
            owner, repos = inventory(registry["owner"])
        if args.discover:
            registry = discovered(registry, owner, repos)
            write_registry(registry)
            counts = {tier: 0 for tier in ("core", "active", "archive", "ignore")}
            print(f"{owner}：公开仓库 {len(repos)} 个")
            for key, item in registry["repos"].items():
                if item["available"]:
                    counts[item["tier"]] += 1
                    print(f"{item['tier']}\t{key}\t{item['repo']}")
            print("  ".join(f"{tier}={count}" for tier, count in counts.items()))
            return 0
        if args.check_drift:
            drift(registry, repos, as_json=args.json)
            return 0
        anchor_paths = source_paths_by_project()
        if args.all and args.sync_sources is not None:
            keys = sorted(anchor_paths.keys() | {
                key for key in registry["repos"] if snapshot_has_source_cache(key)
            })
        elif args.all:
            keys = [
                key for key, item in registry["repos"].items()
                if item["tier"] != "ignore" and item["repo"].casefold() in repos
            ]
        else:
            keys = [target]
        failed = False
        for key in keys:
            try:
                item = registry["repos"].get(key)
                if item is None:
                    raise ValueError(f"{key}: 未登记，请先运行 --discover")
                if item["tier"] == "ignore":
                    raise ValueError(f"{key}: 已忽略，请先审核分级")
                paths = anchor_paths.get(key, ())
                if paths and (item.get("available") is not True or item.get("visibility") != "public"
                              or item.get("publish_policy") != "public"):
                    raise ValueError(f"{key}: 仅缓存已登记为公开发布的源码")
                if args.sync_sources is not None:
                    require_public_repo(item["repo"])
                    sync_pinned_sources(key, item, paths, force=args.force)
                else:
                    repo = repos.get(item["repo"].casefold())
                    if repo is None or not repo["defaultBranchRef"]:
                        raise ValueError(f"{key}: 当前公开清单中没有可同步的默认分支")
                    sync_one(key, item, repo, force=args.force, registry=registry, source_paths=paths)
            except (OSError, ValueError) as error:
                print(f"ERROR {redact_secrets(str(error))}", file=sys.stderr, flush=True)
                failed = True
        return int(failed)
    except (OSError, ValueError) as error:
        print(f"ERROR {redact_secrets(str(error))}", file=sys.stderr)
        return 1
    finally:
        if lock is not None:
            lock.unlink()


if __name__ == "__main__":
    raise SystemExit(main())
