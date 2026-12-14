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


def lookup(products, data):
    require(set(data) <= {"store_id", "pids", "tag", "name_zh"}, "查询字段无效")
    pids = strings(data["pids"], identifier) if "pids" in data else list(products)
    tag = label(data["tag"]) if "tag" in data else None
    name = label(data["name_zh"]) if "name_zh" in data else None
    rows = [dict(pid=pid, **products[pid]) for pid in pids if pid in products
            and (not tag or tag in products[pid]["tags"])
            and (not name or name == products[pid]["name_zh"])]
    return dict(items=rows, missing_pids=[pid for pid in pids if pid not in products])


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
    sid = identifier(data.get("store_id"))
    _, path = location(state, sid)
    if action == "lookup":
        return dict(store_id=sid, **lookup(load(state, sid, path)["products"], data))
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
