"""Offline, connection- and store-scoped PID names and tags. No platform changes."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from account_shops import identifier, label
from capabilities import require, storage
from update import NAME, exclusive, read_json, write_json

SOURCES = ("user", "agent")


def strings(values, parse=label):
    require(isinstance(values, list), "需要数组")
    return list(dict.fromkeys(parse(value) for value in values))


def location(state, sid):
    manifest = storage(state)
    folder = state / "shops" / identifier(sid) / "products"
    path = folder / "pid-tags.json"
    for part in (folder.parent.parent, folder.parent, folder, path):
        require(not part.is_symlink(), "商品资料路径不能是符号链接")
    return manifest, path


def load(state, sid, path):
    header = dict(version=1, agent_profile=state.parent.name, connection_key=state.name, store_id=sid)
    doc = read_json(path) if path.exists() else dict(header, products={})
    require(all(doc.get(k) == v for k, v in header.items()) and isinstance(doc.get("products"), dict),
            "商品资料版本、身份或店铺不匹配")
    for pid, row in doc["products"].items():
        identifier(pid)
        require(isinstance(row, dict) and set(row) == {
            "name_zh", "name_source", "tags", "excluded_tags", "updated_at"}, "PID 资料结构无效")
        source = row["name_source"]
        if row["name_zh"] is not None:
            label(row["name_zh"])
            require(source in SOURCES, "中文名来源无效")
        else:
            require(source in (None, "user"), "空名称来源无效")
        tags = row["tags"]
        require(isinstance(tags, dict) and all(label(t) == t and s in SOURCES for t, s in tags.items()),
                "标签或来源无效")
        require(strings(row["excluded_tags"]) == row["excluded_tags"]
                and not set(tags).intersection(row["excluded_tags"]), "标签状态冲突")
        require(isinstance(row["updated_at"], str) and
                datetime.fromisoformat(row["updated_at"]).tzinfo is not None, "更新时间无效")
    return doc


def lookup_stores(state, data):
    """Only a read can enumerate this connection's local shop directories."""
    scopes = {"store_id", "store_ids", "all_stores"}
    require(set(data) <= scopes | {"pids", "tag", "name_zh", "view"}, "查询字段无效")
    require(len(scopes.intersection(data)) == 1, "请明确单店、多店或全部本地店铺")
    if "store_id" in data:
        return [identifier(data["store_id"])]
    if "store_ids" in data:
        ids = strings(data["store_ids"], identifier)
        require(ids, "店铺列表不能为空")
        return ids
    require(data["all_stores"] is True, "不限店铺时请指定 all_stores=true")
    folder = state / "shops"
    require(not folder.is_symlink(), "商品资料路径不能是符号链接")
    if not folder.exists():
        return []
    return sorted(p.name for p in folder.iterdir()
                  if p.name.isascii() and p.name.isdigit() and len(p.name) <= 40)


def lookup(state, data):
    """Filter each product before grouping, so a tag never spreads to namesakes."""
    storage(state)
    view = data.get("view", "items")
    require(view in ("items", "names", "pids"), "查询视图无效")
    pids = strings(data["pids"], identifier) if "pids" in data else None
    tag = label(data["tag"]) if "tag" in data else None
    name = label(data["name_zh"]) if "name_zh" in data else None
    read, missing, failed = [], [], []
    rows, groups, seen = [], {}, set()
    matched = unnamed = 0
    for sid in lookup_stores(state, data):
        try:
            _, path = location(state, sid)
            if not path.exists():
                if "all_stores" not in data:
                    missing.append(sid)
                continue
            products = load(state, sid, path)["products"]
        except (OSError, ValueError) as exc:
            if "store_id" in data:
                raise
            failed.append(dict(store_id=sid, reason=type(exc).__name__))
            continue
        read.append(sid)
        candidates = products if pids is None else pids
        for pid in candidates:
            row = products.get(pid)
            if row is None:
                continue
            if pids is not None:
                seen.add(pid)
            title = row["name_zh"]
            if (tag and tag not in row["tags"]) or (name and title != name):
                continue
            matched += 1
            unnamed += title is None
            if view == "items":
                rows.append(dict(store_id=sid, pid=pid, **row))
                continue
            stores = groups.setdefault(title, {})
            bucket = stores.setdefault(sid, dict(store_id=sid, pid_count=0))
            bucket["pid_count"] += 1
            if view == "pids":
                bucket.setdefault("pids", []).append(pid)
    for title, stores in groups.items():
        rows.append(dict(name_zh=title, stores=list(stores.values()),
                         pid_count=sum(s["pid_count"] for s in stores.values())))
    coverage = "complete" if read else "empty"
    if failed or (missing and read):
        coverage = "partial"
    result = dict(coverage=coverage, read_store_ids=read, missing_store_ids=missing, failed_stores=failed,
                  matched_products=matched, unnamed_products=unnamed, items=rows,
                  missing_pids=[pid for pid in pids or [] if pid not in seen])
    if "store_id" in data:
        result["store_id"] = data["store_id"]
    return result


def merge(row, item, source):
    require(set(item) <= {"pid", "name_zh", "tags", "remove_tags"}, "仅接受 PID、中文名和标签")
    manual = source == "user"
    add = strings(item.get("tags", []))
    remove = strings(item.get("remove_tags", []))
    require(manual or not remove, "自动补全不可移除标签")
    require(not set(add).intersection(remove), "同一标签不能同时添加和移除")
    require("name_zh" in item or add or remove, "缺少需要修改的字段")
    if "name_zh" in item:
        name = item["name_zh"]
        if name is not None:
            name = label(name)
        require(manual or name, "自动补全不可清空中文名")
        if manual or row["name_source"] is None:
            row.update(name_zh=name, name_source=source)
        elif name != row["name_zh"]:
            return "name_conflict"
    tags, excluded = row["tags"], row["excluded_tags"]
    for tag in remove:
        tags.pop(tag, None)
        if tag not in excluded:
            excluded.append(tag)
    for tag in add:
        if manual and tag in excluded:
            excluded.remove(tag)
        if manual or (tag not in tags and tag not in excluded):
            tags[tag] = source
    return None


def digest(data):
    content = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def prepare(products, items, source):
    """Build the same deterministic changes for preview and for a locked save."""
    require(source in SOURCES and isinstance(items, list) and items, "来源或商品列表无效")
    changes, seen = [], set()
    for item in items:
        require(isinstance(item, dict), "商品行无效")
        pid = identifier(item.get("pid"))
        require(pid not in seen, "同一批次不能重复提交同一 PID，请先合并并核对差异")
        seen.add(pid)
        old = products.get(pid)
        row = deepcopy(old) if old else dict(name_zh=None, name_source=None, tags={}, excluded_tags=[])
        reason = merge(row, item, source)
        if reason:
            status = reason
        elif row == old:
            status = "unchanged"
        else:
            status = "updated" if old else "created"
            row.pop("updated_at", None)
        changes.append(dict(pid=pid, status=status, before=old, after=row))
    return changes


def persist(state, doc, changes):
    """Call under the connection lock, using the document read inside that lock."""
    manifest, path = location(state, doc["store_id"])
    now = datetime.now(timezone.utc).isoformat()
    for change in changes:
        if change["status"] in ("created", "updated"):
            row = change["after"]
            row["updated_at"] = now
            doc["products"][change["pid"]] = row
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not manifest.exists():
        write_json(manifest, {"name": NAME, "data_schema_version": 1})
    write_json(path, doc)
    require(read_json(path) == doc, "商品资料回查不一致")


def run(action, data, state):
    require(isinstance(data, dict), "需要单个 JSON 对象")
    if action == "lookup":
        return lookup(state, data)
    sid = identifier(data.get("store_id"))
    location(state, sid)
    keys = {"store_id", "items", "source"}
    require(action in ("preview", "save") and (set(data) == keys or
            (action == "save" and set(data) == keys | {"revision"})), "请提供店铺、来源和商品列表")

    def apply_batch():
        _, current = location(state, sid)
        doc = load(state, sid, current)
        changes = prepare(doc["products"], data["items"], data["source"])
        revision = digest([state.parent.name, state.name, sid, data["source"], changes])
        changed = sum(change["status"] in ("created", "updated") for change in changes)
        result = dict(store_id=sid, changed=changed, items=changes)
        if action == "preview":
            return dict(result, storage="preview", revision=revision)
        if "revision" in data:
            require(data["revision"] == revision, "预览后内容已变化，请重新核对")
        if changed:
            persist(state, doc, changes)
        return dict(result, storage="saved" if changed else "unchanged")

    if action == "preview":
        return apply_batch()
    with exclusive(state):
        return apply_batch()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("lookup", "preview", "save"))
    parser.add_argument("--state", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = run(args.action, json.load(sys.stdin.buffer), args.state)
    except (OSError, ValueError) as exc:
        print(json.dumps(dict(status="error", message=str(exc) if isinstance(exc, ValueError)
                              else type(exc).__name__)))
        sys.exit(1)
    print(json.dumps(result))
