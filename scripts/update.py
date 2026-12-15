"""Install and update from GitHub over HTTPS. Git is an optional transport."""
import argparse
import contextlib
from datetime import date, datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
from http.client import HTTPException
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile
import zlib

NAME = "qyxuan-tiktok-ads-assistant"
REPOSITORY = "qyxuann/" + NAME
BRANCH = "main"
SOURCE = f"https://github.com/{REPOSITORY}.git"
ARCHIVE = f"https://codeload.github.com/{REPOSITORY}/zip/refs/heads/{BRANCH}"
MAX_ZIP_BYTES = 8 * 1024 * 1024
MAX_PACKAGE_BYTES = 32 * 1024 * 1024
MANIFEST = "manifest.json"
ENTRY = "SKILL.md"
PACKAGE_FILES = (ENTRY, "INSTALL.md", MANIFEST)
PACKAGE_DIRS = ("references", "scripts")
REQUIRED = (ENTRY, "INSTALL.md", "references/initialization.md",
            "references/storage.md", "references/module-template.md")
VERSION = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


def version_key(value):
    """SemVer precedence: numbers compare numerically, metadata is ignored."""
    match = VERSION.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError(f"版本号无效: {value!r}")
    major, minor, patch, prerelease = match.groups()
    identifiers = []
    if prerelease:
        for item in prerelease.split("."):
            if item.isdigit():
                if len(item) > 1 and item.startswith("0"):
                    raise ValueError("预发布版本的数字标识含前导零")
                identifiers.append((0, int(item)))
            else:
                identifiers.append((1, item))
    return int(major), int(minor), int(patch), prerelease is None, identifiers


def read_json(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} 需要 JSON 对象")
    return value


def write_json(path, data):
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    try:
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def read_manifest(root):
    data = read_json(root / MANIFEST)
    if (data.get("name"), data.get("repository"), data.get("branch")) != (NAME, REPOSITORY, BRANCH):
        raise ValueError("Skill 名称、仓库或分支不匹配")
    version_key(data.get("version"))
    schema = data.get("data_schema_version")
    if type(schema) is not int or schema < 1:
        raise ValueError("数据结构版本无效")
    notes = data.get("changelog")
    if not isinstance(notes, list) or not all(isinstance(item, str) for item in notes):
        raise ValueError("更新说明必须是字符串列表")
    return data


def validate(root, *, legacy=False):
    for file in REQUIRED:
        if not (root / file).is_file():
            raise ValueError(f"缺少文件 {file}")
    entry = (root / ENTRY).read_text(encoding="utf-8")
    if not re.search(rf"^name: {NAME}$", entry, re.MULTILINE):
        raise ValueError("Skill 入口名称不匹配")
    if legacy and not (root / MANIFEST).exists():
        if REPOSITORY not in (root / "INSTALL.md").read_text(encoding="utf-8"):
            raise ValueError("旧版来源不明，请先核实来源")
        return {"version": None, "data_schema_version": 1}
    data = read_manifest(root)
    for doc in root.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
            if link.startswith(("https://", "http://", "#")):
                continue
            path = (doc.parent / link.split("#", 1)[0]).resolve()
            if root.resolve() not in path.parents or not path.is_file():
                raise ValueError(f"缺少或越界的本地引用: {link}")
    if not (root / "scripts/update.py").is_file():
        raise ValueError("缺少文件 scripts/update.py")
    for script in sorted((root / "scripts").glob("*.py")):
        compile(script.read_bytes(), str(script), "exec")
    return data


def fingerprint(root):
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("安装目录包含链接，无法安全替换")
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


@contextlib.contextmanager
def exclusive(state):
    """Serialize checks and changes to this installation. OS releases on exit."""
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (state / "update.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def package_path(name):
    """Use the same portable relative path rules for Git and ZIP files."""
    parts = name.split("/")
    for part in parts:
        if (not re.fullmatch(r"[a-zA-Z0-9._-]+", part) or part.endswith(".")
                or re.fullmatch(r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])", part.split(".")[0])):
            raise ValueError("安装包路径无效")
    return name in PACKAGE_FILES or (len(parts) > 1 and parts[0] in PACKAGE_DIRS)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("GitHub 下载地址发生重定向，请核对仓库来源")


def download_zip():
    """Use GitHub's public archive endpoint without invoking a shell or Git."""
    request = Request(ARCHIVE, headers={"User-Agent": NAME, "Cache-Control": "no-cache"})
    try:
        with build_opener(NoRedirect).open(request, timeout=15) as response:
            if response.status != 200:
                raise ValueError("GitHub 未返回完整安装包")
            content = response.read(MAX_ZIP_BYTES + 1)
    except (OSError, HTTPException) as exc:
        raise RuntimeError("无法通过 HTTPS 下载 GitHub main，请检查网络或使用宿主的 GitHub 工具") from exc
    if len(content) > MAX_ZIP_BYTES:
        raise ValueError("GitHub 压缩包超出大小限制")
    return content


def fetch_zip(destination):
    """Read the commit and its files from a single GitHub main snapshot."""
    prefix = f"{NAME}-{BRANCH}/"
    seen, total = set(), 0
    try:
        with ZipFile(io.BytesIO(download_zip())) as archive:
            if not re.fullmatch(rb"[0-9a-f]{40}", archive.comment):
                raise ValueError("GitHub ZIP 缺少有效的完整提交号")
            sha = archive.comment.decode("ascii")
            for member in archive.infolist():
                if member.orig_filename != member.filename or not member.filename.startswith(prefix):
                    raise ValueError("GitHub ZIP 目录与仓库或分支不符")
                name = member.filename[len(prefix):]
                kind = stat.S_IFMT(member.external_attr >> 16)
                if kind not in (0, stat.S_IFDIR if member.is_dir() else stat.S_IFREG):
                    raise ValueError("安装包包含链接或特殊文件")
                if member.is_dir():
                    continue
                if not package_path(name):
                    continue
                if name.casefold() in seen:
                    raise ValueError("安装包文件名重复")
                seen.add(name.casefold())
                total += member.file_size
                if total > MAX_PACKAGE_BYTES:
                    raise ValueError("解压后的安装文件超出大小限制")
                path = destination / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as output:
                    output.write(archive.read(member))
    except (BadZipFile, EOFError, zlib.error) as exc:
        raise ValueError("GitHub ZIP 损坏或下载不完整") from exc
    return sha, read_manifest(destination)


def fetch_snapshot(directory):
    # Fetch one commit without checking out working files or following submodules.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(
        ["git", "clone", "--quiet", "--bare", "--no-tags", "--single-branch",
         "--depth=1", "--branch", BRANCH, SOURCE, str(directory)],
        env=env, capture_output=True, timeout=45,
    )
    if result.returncode:
        raise RuntimeError("无法读取 GitHub main，请检查网络和仓库读取权限")
    sha = subprocess.check_output(
        ["git", "rev-parse", "refs/heads/" + BRANCH], cwd=directory, text=True
    ).strip()
    path = directory.parent / MANIFEST
    path.write_bytes(subprocess.check_output(["git", "show", f"{sha}:{MANIFEST}"], cwd=directory))
    return sha, read_manifest(directory.parent)


def export_snapshot(repo, sha, destination):
    entries = subprocess.check_output(
        ["git", "ls-tree", "-rz", sha, "--", *PACKAGE_FILES, *PACKAGE_DIRS],
        cwd=repo,
    )
    for record in entries.rstrip(b"\0").split(b"\0"):
        metadata, raw_name = record.split(b"\t", 1)
        name = raw_name.decode("utf-8")
        mode, kind, oid = metadata.decode().split()
        if kind != "blob" or mode not in ("100644", "100755"):
            raise ValueError(f"拒绝链接或子模块: {name}")
        if not package_path(name):
            raise ValueError("安装包包含范围外的文件")
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            subprocess.run(["git", "cat-file", "blob", oid], cwd=repo, stdout=output, check=True)


def deploy(target, state, source, receipt, *, rollback=False):
    """Stage next to target; preserve old files until validation and receipt succeed."""
    current = state / "release.json"
    old_receipt = read_json(current) if current.exists() else {}
    new_hash = fingerprint(source)
    if target.exists():
        old_hash = fingerprint(target)
        if old_receipt.get("content_sha256", old_hash) != old_hash:
            raise ValueError("检测到安装后手动修改，请先保留并核对本地修改")
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".tt4b-") as work:
        stage = Path(work) / "next"
        shutil.copytree(source, stage)
        validate(stage, legacy=rollback)
        if fingerprint(stage) != new_hash:
            raise ValueError("临时副本校验失败")
        if target.exists():
            backup_id = uuid.uuid4().hex
            backup = state / "backups" / backup_id
            backup.mkdir(parents=True)
            shutil.copytree(target, backup / "files")
            if fingerprint(backup / "files") != old_hash:
                raise ValueError("备份校验失败")
            old_receipt["content_sha256"] = old_hash
            write_json(backup / "release.json", old_receipt)
            if not rollback:
                receipt["previous"] = backup_id
        receipt.update(repository=REPOSITORY, content_sha256=new_hash,
                       deployed_at=datetime.now(timezone.utc).isoformat(), target=str(target))
        # Keep the prior tree outside the temporary cleanup path until the swap succeeds.
        old = target.with_name(f".{NAME}-previous-{uuid.uuid4().hex}")
        if target.exists():
            target.rename(old)
        try:
            stage.rename(target)
            validate(target, legacy=rollback)
            if fingerprint(target) != new_hash:
                raise ValueError("安装后文件校验失败")
            write_json(current, receipt)
        except BaseException:
            if target.exists():
                target.rename(stage)
            if old.exists():
                old.rename(target)
            raise
        if old.exists():
            # A committed deployment should stay successful even if an OS holds an old file open.
            shutil.rmtree(old, ignore_errors=True)


def user_schema(state, fallback):
    # The data manifest is separate from the version manifest shipped in the skill.
    if state.parent.parent.name != "installations":
        return fallback
    path = state.parent.parent.parent / MANIFEST
    if not path.exists():
        return fallback
    data = read_json(path)
    version = data.get("data_schema_version", data.get("schema_version"))
    if data.get("name", NAME) != NAME or type(version) is not int or version < 1:
        raise ValueError("用户数据清单的名称或结构版本无效")
    return version


def rollback(target, state, receipt):
    previous = receipt.get("previous", "")
    if not isinstance(previous, str) or not re.fullmatch("[0-9a-f]{32}", previous):
        raise ValueError("没有可用的上一版备份")
    backup = state / "backups" / previous
    source = backup / "files"
    prior = read_json(backup / "release.json")
    if fingerprint(source) != prior.get("content_sha256"):
        raise ValueError("备份内容与记录不符")
    restored = validate(source, legacy=True)
    if user_schema(state, restored["data_schema_version"]) != restored["data_schema_version"]:
        return {"status": "migration_required"}
    prior["version"] = restored["version"]
    deploy(target, state, source, prior, rollback=True)
    return {"status": "rolled_back", "version": prior["version"], "commit_sha": prior.get("commit_sha")}


def run(args):
    target, state = args.target.absolute(), args.state.resolve()
    if target.is_symlink() or target.name != NAME or (target / ".git").exists():
        raise ValueError("请指定独立的 Skill 安装目录，避免操作源码仓库或符号链接")
    target = target.resolve()
    if target == state or target in state.parents or state in target.parents:
        raise ValueError("安装目录和版本记录目录必须相互独立")
    if args.action in ("install", "upgrade", "rollback") and not args.approved:
        raise ValueError("安装、升级或回滚需要用户明确授权")
    with exclusive(state):
        return run_locked(args, target, state)


def run_locked(args, target, state):
    current = state / "release.json"
    receipt = read_json(current) if current.exists() else {}
    if receipt.get("target", str(target)) != str(target) or receipt.get("repository", REPOSITORY) != REPOSITORY:
        raise ValueError("安装记录属于其他目标或来源")
    exists = target.exists()
    if not exists and args.action != "install":
        raise ValueError("找不到已安装的 Skill")
    if args.action == "rollback":
        return rollback(target, state, receipt)
    if args.action == "install" and exists:
        raise ValueError("目标已有安装，请检查更新后使用 upgrade")
    local = validate(target, legacy=True) if exists else {}
    local_version = local.get("version")
    cache_path = state / "updates.json"
    cache = read_json(cache_path) if cache_path.exists() else {}
    today = date.today().isoformat()
    if args.action == "skip":
        if not args.version or args.version != cache.get("available_version"):
            raise ValueError("请指定上次检查发现的可用版本")
        cache["skipped_version"] = args.version
        write_json(cache_path, cache)
        return {"status": "skipped", "version": args.version}
    if args.daily and cache.get("date") == today and cache.get("local_version") == local_version:
        return {"status": "already_checked", "date": today}
    with tempfile.TemporaryDirectory() as work:
        repo = Path(work) / "repo"
        package = Path(work) / "package"
        if args.transport == "git":
            if not shutil.which("git"):
                raise ValueError("未找到 Git，请省略 --transport git，使用默认 HTTPS 下载")
            sha, remote = fetch_snapshot(repo)
        else:
            sha, remote = fetch_zip(package)
        latest = remote["version"]
        result = dict(local_version=local_version, remote_version=latest, commit_sha=sha,
                      changelog=remote["changelog"])
        result["status"] = "update_available" if exists else "ready_to_install"
        if local_version:
            old, new = version_key(local_version), version_key(latest)
            if new <= old:
                result["status"] = "current" if new == old else "local_newer"
            else:
                result["change"] = "prerelease"
                for i, level in enumerate(("major", "minor", "patch")):
                    if new[i] != old[i]:
                        result["change"] = level
                        break
        if result["status"] in ("update_available", "ready_to_install"):
            schema = user_schema(state, local.get("data_schema_version", remote["data_schema_version"]))
            if remote["data_schema_version"] != schema:
                result.update(status="migration_required", data_schema_version=schema,
                              required_schema_version=remote["data_schema_version"])
        if args.action == "check":
            available = latest if result["status"] == "update_available" else None
            cache.update(date=today, local_version=local_version, available_version=available,
                         commit_sha=sha, checked_at=datetime.now(timezone.utc).isoformat())
            write_json(cache_path, cache)
            if args.daily and available and cache.get("skipped_version") == latest:
                result["status"] = "skipped"
            return result
        if args.sha and sha != args.sha:
            return dict(result, status="source_changed")
        if result["status"] in ("current", "local_newer", "migration_required"):
            return result
        if args.transport == "git":
            export_snapshot(repo, sha, package)
        if validate(package) != remote:
            raise ValueError("安装包与所选清单不一致")
        target.parent.mkdir(parents=True, exist_ok=True)
        deploy(target, state, package, {"version": latest, "commit_sha": sha})
        return dict(result, status="upgraded" if exists else "installed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "check", "skip", "upgrade", "rollback"])
    parser.add_argument("--target", type=Path, required=True, help="Skill installation directory")
    parser.add_argument("--state", type=Path, required=True, help="Private state for this installation")
    parser.add_argument("--transport", choices=("https", "git"), default="https",
                        help="Download via HTTPS ZIP (default), or opt in to a working Git client")
    parser.add_argument("--daily", action="store_true", help="Check once per local day")
    parser.add_argument("--version", help="Version to skip")
    parser.add_argument("--sha", help="Expected main commit from the update prompt")
    parser.add_argument("--approved", action="store_true", help="User authorized this change")
    args = parser.parse_args()
    if args.daily and args.action != "check":
        parser.error("--daily is only valid for check")
    try:
        print(json.dumps(run(args), ensure_ascii=False))
    except (OSError, ValueError, RuntimeError, SyntaxError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
