"""Preview, reconcile and apply a user-supplied PID table. No network or platform writes."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
import unicodedata

sys.dont_write_bytecode = True
from account_shops import identifier, label
from capabilities import require, storage
from pid_files import InvalidCell, ReaderUnavailable, read_table
from pid_tags import digest, load, location, persist, prepare, strings
from update import exclusive

INPUT = {"sheet", "encoding", "delimiter", "rows"}
OPTIONS = INPUT | {"columns", "header_row", "first_row", "last_row", "store_id", "store_ids", "stores",
                   "tags", "tag_separator", "all_matches", "replace_names"}


def store_list(value, by_pid):
    ids = strings(value if isinstance(value, list) else [value], identifier)
    require(ids and (not by_pid or len(ids) == 1), "PID 行须对应唯一店铺，不能复制到多店")
    return ids


def layout(spec):
    require(set(spec) <= OPTIONS, "存在未约定的导入参数")
    cols = spec.get("columns")
    require(isinstance(cols, dict) and set(cols) <= {"store", "pid", "name_zh", "tags"}
            and ("pid" in cols or "name_zh" in cols), "请指定 PID 或中文名所在列")
    first, last = spec.get("first_row"), spec.get("last_row", sys.maxsize)
    require(type(first) is int and type(last) is int and 1 <= first <= last, "请明确首条数据行和范围")
    header = spec.get("header_row", first - 1)
    require(type(header) is int and 0 <= header < first, "表头应在数据行之前，无表头用 0")
    tags = cols.get("tags", [])
    tags = tags if isinstance(tags, list) else [tags]
    positions = [v for k, v in cols.items() if k != "tags"] + tags
    require(all(type(n) is int and n > 0 for n in positions) and len(set(positions)) == len(positions),
            "请使用互不重复的列号，从 1 开始")
    require(all(type(spec.get(k, False)) is bool for k in ("all_matches", "replace_names")), "选项须为布尔值")
    extra = strings(spec.get("tags", []))
    sep = spec.get("tag_separator")
    if "tag_separator" in spec:
        require(isinstance(sep, str) and sep, "标签分隔符无效")
    by_pid = "pid" in cols
    require(tags or extra or (by_pid and "name_zh" in cols), "需要待保存的标签或中文名")
    if "store" in cols:
        aliases = spec.get("stores")
        require(isinstance(aliases, dict) and aliases and not {"store_id", "store_ids"}.intersection(spec),
                "请将文件中的店铺逐一对应到本次已确定的店铺 ID")
        require(all(label(k) == k for k in aliases), "店铺名称不能为空或带首尾空格")
        scopes = {k: store_list(v, by_pid) for k, v in aliases.items()}
    else:
        require("stores" not in spec and ("store_id" in spec) != ("store_ids" in spec),
                "没有唯一的店铺范围，请先向用户确认店铺")
        if "store_id" in spec:
            scopes = {"": [identifier(spec["store_id"])]}
        else:
            require(isinstance(spec["store_ids"], list), "跨店范围须为店铺 ID 列表")
            scopes = {"": store_list(spec["store_ids"], by_pid)}
    return cols, first, last, tags, extra, sep, scopes


def check_columns(rows, spec, cols, tag_cols, first, last):
    """The Agent chooses columns. Veto inconsistent widths and obvious ID/scope mixups."""
    header_at = spec.get("header_row", first - 1)
    selected = tag_cols + [i for k, i in cols.items() if k != "tags"]
    header = next((r for n, r in rows if n == header_at), None)
    sample = next((r for n, r in rows if first <= n <= last and any(r)), None)
    require(sample, "所选范围没有数据行")
    require(not header_at or header, "找不到表头，请核对表头行或指定无表头")
    require(max(selected) <= (len(header) if header else max(len(r) for n, r in rows if first <= n <= last)),
            "所选列超出表格范围，请核对分隔符和列号")
    keys = ["".join(c for c in unicodedata.normalize("NFKC", v).casefold() if c.isalnum())
            for v in (header or sample)]
    pid_keys = {"pid", "productid", "商品id", "产品id", "商品pid"}
    store_keys = {"店铺", "店铺名称", "店铺id", "店铺昵称", "shopid", "storeid", "storename", "shopname"}
    foreign_ids = {"sku", "skuid", "sellersku", "skucode", "规格id", "campaignid", "advertiserid",
                   "广告账户id", "广告系列id", "视频id", "videoid"}
    if "pid" in cols and cols["pid"] <= len(keys):
        key = keys[cols["pid"] - 1]
        require(key not in foreign_ids | store_keys, "不能将 SKU、店铺或其他对象标识作为 PID")
    if header:
        if pid_keys.intersection(keys):
            require("pid" in cols and keys[cols["pid"] - 1] in pid_keys, "请核对实际 PID 列，不能绕过它按名称扩展")
        if store_keys.intersection(keys):
            require("store" in cols and keys[cols["store"] - 1] in store_keys, "文件有店铺列，请明确逐店对应关系")
    return len(header or sample)


def field(row, pos):
    if not pos or pos > len(row):
        return ""
    value = row[pos - 1]
    require(not isinstance(value, InvalidCell), f"第 {pos} 列{value}")
    require(not value.startswith("="), f"第 {pos} 列疑似公式，请提供原始值")
    return value


def parse(row, cols, tag_cols, extra, sep, scopes):
    alias = field(row, cols.get("store"))
    if "store" in cols:
        require(alias, "店铺列为空，不能自动沿用其他行")
        require(alias in scopes, "该店铺未识别或超出已选范围")
    pid = field(row, cols.get("pid"))
    if "pid" in cols:
        require(pid.isascii() and pid.isdigit() and len(pid) <= 40,
                "PID 为空或格式不可靠，不能用中文名替代")
    name = field(row, cols.get("name_zh"))
    if name:
        name = label(name)
    tags = list(extra)
    for pos in tag_cols:
        value = field(row, pos)
        parts = value.split(sep) if sep else [value]
        tags.extend(label(t.strip()) for t in parts if t.strip())
    require(pid or name, "缺少中文名")
    require(tags or (pid and name), "没有可保存的内容")
    return scopes[alias], pid, name, tags


def plan(state, spec, file):
    storage(state)
    cols, first, last, tag_cols, extra, sep, scopes = layout(spec)
    rows, _, source = read_table(file, spec)
    width = check_columns(rows, spec, cols, tag_cols, first, last)
    delimited = file is not None and Path(file).suffix.lower() != ".xlsx"
    docs, indexes, groups, issues = {}, {}, {}, []
    count = 0
    for n, row in rows:
        if n < first or n > last or not any(row):
            continue
        count += 1
        try:
            require(not delimited or len(row) == width, "字段数量不一致，请检查分隔符、引号或缺列")
            targets, pid, name, tags = parse(row, cols, tag_cols, extra, sep, scopes)
        except ValueError as exc:
            issue = dict(rows=[n], status="invalid", reason=str(exc))
            # Give the reviewer the original selectors, not unrelated columns or formulas.
            if not delimited or len(row) == width:
                for key in ("store", "pid"):
                    try:
                        if key in cols:
                            issue[key + "_input"] = field(row, cols[key])
                    except ValueError:
                        continue
            issues.append(issue)
            continue
        for sid in targets:
            if sid not in docs:
                docs[sid] = load(state, sid, location(state, sid)[1])
            if pid:
                matches = [pid]
            else:
                if sid not in indexes:
                    indexes[sid] = defaultdict(list)
                    for key, product in docs[sid]["products"].items():
                        if product["name_zh"]:
                            indexes[sid][product["name_zh"]].append(key)
                matches = indexes[sid].get(name, [])
                if not matches or (len(matches) > 1 and not spec.get("all_matches")):
                    issues.append(dict(rows=[n], store_id=sid, name_zh=name, candidates=matches,
                                       status="ambiguous" if matches else "unmatched",
                                       reason="同名多 PID，请选择范围" if matches else "本店未收录该中文名"))
                    continue
            for key in matches:
                group = groups.setdefault((sid, key), dict(rows=[], names=set(), tags={}))
                group["rows"].append(n)
                if pid and name:
                    group["names"].add(name)
                group["tags"].update(dict.fromkeys(tags))
    batches = defaultdict(list)
    for (sid, pid), group in groups.items():
        names, tags = sorted(group["names"]), list(group["tags"])
        old = docs[sid]["products"].get(pid)
        reason = None
        if len(names) > 1:
            reason = "同一店铺和 PID 有不同中文名"
        elif (old and names and old["name_source"] and names[0] != old["name_zh"]
              and not spec.get("replace_names")):
            reason = "与本地中文名不同，需明确是否改名"
        elif old and set(old["excluded_tags"]).intersection(tags):
            reason = "包含人工移除的标签，需单独确认恢复"
        if reason:
            issues.append(dict(rows=group["rows"], store_id=sid, pid=pid, status="conflict", reason=reason,
                               names=names, tags=tags, existing_name=old["name_zh"] if old else None))
            continue
        item = dict(pid=pid, tags=tags)
        if names:
            item["name_zh"] = names[0]
        batches[sid].append(item)

    changes, totals, by_store = {}, Counter(), {}
    for sid, items in batches.items():
        changes[sid] = prepare(docs[sid]["products"], items, "user")
        for change in changes[sid]:
            change["rows"] = groups[sid, change["pid"]]["rows"]
        counts = Counter(c["status"] for c in changes[sid])
        totals.update(counts)
        by_store[sid] = {k: counts[k] for k in ("created", "updated", "unchanged")}
    ready = {n for batch in changes.values() for c in batch for n in c["rows"]}
    blocked = {n for issue in issues for n in issue["rows"]}
    summary = dict(input_rows=count, ready_rows=len(ready - blocked), blocked_rows=len(blocked - ready),
                   partial_rows=len(ready & blocked), unique_products=len(groups), issues=len(issues),
                   changed_products=totals["created"] + totals["updated"], by_store=by_store,
                   issue_counts=dict(Counter(i["status"] for i in issues)),
                   **{k: totals[k] for k in ("created", "updated", "unchanged")})
    result = dict(summary=summary, changes=changes, issues=issues)
    revision = digest([str(state), source, spec, result])
    return dict(result, storage="preview", revision=revision), docs


def run(action, spec, state=None, file=None, confirm=None, accept_valid=False):
    require(isinstance(spec, dict), "请提供 JSON 对象")
    if action == "inspect":
        require(set(spec) <= INPUT | {"sample_from"}, "检查文件时只传读取参数或样本起始行")
        start = spec.get("sample_from", 1)
        require(type(start) is int and start >= 1, "样本起始行从 1 开始")
        rows, sheets, _ = read_table(file, spec, sample_from=start)
        return dict(sheets=sheets, sample=[dict(row=n, cells=row) for n, row in rows])
    require(state is not None and action in ("preview", "apply"), "请指定操作和私有连接目录")
    result, docs = plan(state, spec, file)
    if action == "preview":
        return result
    require(confirm == result["revision"], "缺少有效确认，文件、范围或本地资料可能已变化，请重新预览")
    require(not result["issues"] or accept_valid, "存在未解决行，请先确认是否仅保存有效项")
    pending = [sid for sid, changes in result["changes"].items()
               if any(c["status"] != "unchanged" for c in changes)]
    result.update(storage="unchanged", saved_stores=[])
    if not pending:
        return result
    with exclusive(state):
        for sid, doc in docs.items():
            require(load(state, sid, location(state, sid)[1]) == doc, "本地资料刚发生变化，请重新预览")
        for i, sid in enumerate(pending):
            try:
                persist(state, docs[sid], result["changes"][sid])
            except (OSError, ValueError) as exc:
                return dict(result, storage="incomplete", unverified_store=sid, error=type(exc).__name__,
                            pending_stores=pending[i+1:])
            result["saved_stores"].append(sid)
    return dict(result, storage="saved")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inspect", "preview", "apply"))
    parser.add_argument("--file", type=Path, help="可选。已有表格数据时省略此项，在标准输入中提供 rows")
    parser.add_argument("--state", type=Path)
    parser.add_argument("--confirm")
    parser.add_argument("--accept-valid", action="store_true")
    args = parser.parse_args()
    try:
        payload = json.loads(sys.stdin.buffer.read() or b"{}")
        response = run(args.action, payload, args.state, args.file, args.confirm, args.accept_valid)
    except ReaderUnavailable as exc:
        response = dict(storage="error", code="reader_unavailable", next_action="provide_rows", message=str(exc))
    except (OSError, ValueError) as exc:
        response = dict(storage="error", message=str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
    print(json.dumps(response))
    sys.exit(1 if response.get("storage") in ("error", "incomplete") else 0)
