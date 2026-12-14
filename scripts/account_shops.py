"""Resolve authorized advertisers and reconcile selected shop observations offline."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

sys.dont_write_bytecode = True
from capabilities import require, storage
from update import NAME, exclusive, read_json, write_json

VARIANTS = ("GMV_MAX", "TIKTOK_SHOP")
ACCOUNT = ("advertiser_id", "advertiser_name", "currency", "timezone", "status")
SHOP = ("store_id", "store_name", "store_code", "targeting_region_codes", "store_status",
        "exclusive_advertiser_id", "is_gmv_max_available")
FILTERS = {"targets", "store", "region", "include_visible"}
# Only expand a requested range. Never assign a numbering scheme to a name.
SPAN = re.compile(r"([^\s0-9]+?)([0-9]+)\s*[-–—~至]\s*([^\s0-9]+?)?([0-9]+)")


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{1,40}", value), "平台 ID 须为十进制字符串")
    return value


def label(value):
    require(isinstance(value, str) and value.strip() and value.isprintable(), "名称或筛选值无效")
    return value.strip()


def literal_matches(accounts, term):
    if term.isascii() and term.isdigit():
        return [term] if term in accounts else []
    # Keep separators and zeroes. A segment must occur verbatim, not inside another word.
    segment = re.compile(r"(?<![^\W_])" + re.escape(term.casefold()) + r"(?![^\W_])")
    return [aid for aid, row in accounts.items() if segment.search(row["advertiser_name"].casefold())]


def requested_terms(accounts, items):
    require(isinstance(items, list) and items, "指定范围时 targets 须为非空数组")
    for item in items:
        item = label(item)
        matches = literal_matches(accounts, item)
        span = SPAN.fullmatch(item) if not matches else None
        if not span:
            yield item, matches
            continue
        prefix, start, end_prefix, end = span.groups()
        require(not end_prefix or end_prefix.casefold() == prefix.casefold(), "编号范围须为同一前缀")
        first, last = int(start), int(end)
        require(0 <= last - first < 1000, "编号范围须升序且每批不超过 1000 项")
        width = len(start) if start.startswith("0") else 0
        require(str(last).zfill(width) == end, "区间补零格式不一致，请使用实际名称或 ID 列表")
        for number in range(first, last + 1):
            term = prefix + str(number).zfill(width)
            yield term, literal_matches(accounts, term)


def account_index(rows):
    require(isinstance(rows, list), "缺少授权账户列表")
    accounts = {}
    for row in rows:
        require(isinstance(row, dict) and set(row) <= set(ACCOUNT), "请仅提供约定的账户字段")
        aid = identifier(row.get("advertiser_id"))
        clean = {k: label(v) for k, v in row.items() if v is not None}
        require(clean.get("advertiser_name"), "缺少广告账户名")
        require(aid not in accounts or accounts[aid] == clean, "同一账户 ID 的资料冲突")
        accounts[aid] = clean
    return accounts


def select(accounts, filters):
    if "targets" not in filters:
        return list(accounts), [], {}
    selected, missing, multiple = [], [], {}
    for term, matches in requested_terms(accounts, filters["targets"]):
        if not matches:
            missing.append(term)
        elif len(matches) > 1:
            multiple[term] = matches
        selected.extend(matches)
    return list(dict.fromkeys(selected)), missing, multiple


def clean_shop(row, variant):
    require(isinstance(row, dict) and set(row) <= set(SHOP), "请仅提供约定的店铺字段")
    item = {"store_id": identifier(row.get("store_id"))}
    for field in ("store_name", "store_code", "store_status"):
        if row.get(field) is not None:
            item[field] = label(row[field])
    regions = row.get("targeting_region_codes")
    if regions is None:
        regions = []
    require(isinstance(regions, list), "店铺地区须为数组")
    item["targeting_region_codes"] = sorted({label(code).upper() for code in regions})
    owner, available = row.get("exclusive_advertiser_id"), row.get("is_gmv_max_available")
    require(available is None or type(available) is bool, "可用状态须为布尔值或 null")
    if variant == "TIKTOK_SHOP":
        require(owner is None and available is None, "普通店铺清单不能证明 GMV Max 授权或可用")
    item["exclusive_advertiser_id"] = identifier(owner) if owner is not None else None
    item["is_gmv_max_available"] = available
    return item


def observations(rows, selected, variant):
    require(isinstance(rows, list), "缺少各账户店铺读取结果")
    results = {}
    for row in rows:
        require(isinstance(row, dict) and set(row) <= {"advertiser_id", "status", "stores"},
                "请按账户提供店铺结果")
        aid, status = identifier(row.get("advertiser_id")), row.get("status")
        require(aid in selected and aid not in results, "返回了范围外或重复的广告账户，请先按账户合并分页")
        require(status in ("ok", "denied", "failed", "incomplete", "not_queried"), "未知的读取状态")
        if status != "ok":
            require(not row.get("stores"), "只提交完整读取的店铺列表")
            results[aid] = {"status": status}
            continue
        stores = row.get("stores")
        require(isinstance(stores, list), "成功读取必须显式提供 stores 数组")
        unique, inconsistent = {}, set()
        for raw in stores:
            shop = clean_shop(raw, variant)
            sid = shop["store_id"]
            if sid in unique and unique[sid] != shop:
                inconsistent.add(sid)
            unique[sid] = shop
        if inconsistent:
            results[aid] = {"status": "conflict", "store_ids": sorted(inconsistent)}
        else:
            results[aid] = {"status": "ok", "stores": list(unique.values())}
    return results


def relation(aid, shop, conflicting):
    owner, available = shop["exclusive_advertiser_id"], shop["is_gmv_max_available"]
    if conflicting:
        return "conflict"
    if owner == aid:
        return "confirmed" if available else "assigned"
    if available:
        return "available_only"
    return "visible_only"


def summarize(accounts, selected, results, filters, variant):
    store = label(filters["store"]).casefold() if "store" in filters else None
    region = label(filters["region"]).upper() if "region" in filters else None
    visible = filters.get("include_visible", False)
    require(type(visible) is bool, "include_visible 须为布尔值")
    owners, available_for, matches, conflicts = {}, {}, set(), set()
    for aid in selected:
        result = results.get(aid, {})
        conflicts.update(result.get("store_ids", []))
        for shop in result.get("stores", []):
            sid = shop["store_id"]
            # Resolve a name or code to IDs before joining accounts with sparse metadata.
            if store and matches_store(sid, shop, store):
                matches.add(sid)
            if shop["exclusive_advertiser_id"]:
                owners.setdefault(sid, set()).add(shop["exclusive_advertiser_id"])
            if shop["is_gmv_max_available"]:
                available_for.setdefault(sid, set()).add(aid)
    # A direct response is necessary. An ID mentioned under another account is only a hint.
    conflicts.update(sid for sid, ids in owners.items() if len(ids | available_for.get(sid, set())) > 1)
    conflicts.update(sid for sid, ids in available_for.items() if len(ids) > 1)
    if store:
        conflicts.intersection_update(matches)
    pairs, summaries, stores, missing_regions = [], [], set(), set()
    for aid in selected:
        result = results.get(aid, {"status": "not_queried"})
        account = accounts[aid]
        summary = dict(account, read_status=result["status"])
        summaries.append(summary)
        if result["status"] != "ok":
            if result.get("store_ids"):
                summary["conflict_store_ids"] = result["store_ids"]
            continue
        counts = {"visible": 0, "confirmed": 0, "assigned": 0, "available_only": 0,
                  "visible_only": 0, "conflict": 0}
        for shop in result["stores"]:
            sid = shop["store_id"]
            if store and sid not in matches:
                continue
            if region and not shop["targeting_region_codes"]:
                missing_regions.add(sid)
            if region and region not in shop["targeting_region_codes"]:
                continue
            stores.add(sid)
            kind = relation(aid, shop, sid in conflicts)
            counts["visible"] += 1
            counts[kind] += 1
            if kind != "visible_only" or visible or store or variant == "TIKTOK_SHOP":
                pairs.append(dict(shop, advertiser_id=aid, relation=kind))
        summary["counts"] = counts
    completed = [a["counts"] for a in summaries if "counts" in a]
    return {"accounts": summaries, "pairs": pairs, "read_account_count": len(completed),
            "visible_pair_count": sum(c["visible"] for c in completed),
            "confirmed_pair_count": sum(c["confirmed"] for c in completed) if variant == "GMV_MAX" else None,
            "matched_store_count": len(stores),
            "ambiguous_store_ids": sorted(stores) if store and len(stores) > 1 else [],
            "conflicting_store_ids": sorted(conflicts), "region_unknown_store_ids": sorted(missing_regions)}


SHOP_LABELS = ("store_name", "store_code", "targeting_region_codes")
INVALIDATIONS = ("conflict", "assignment_changed", "not_confirmed", "denied", "no_longer_authorized")


def validate_bindings(bindings):
    require(isinstance(bindings, dict), "主账户映射无效")
    fields = {"advertiser_id", "advertiser_name", "verified_at", "stale_reason", *SHOP_LABELS}
    for sid, row in bindings.items():
        identifier(sid)
        require(isinstance(row, dict) and set(row) <= fields, "主账户映射字段无效")
        identifier(row.get("advertiser_id"))
        label(row.get("advertiser_name"))
        if "stale_reason" in row:
            require(row["stale_reason"] in INVALIDATIONS, "主账户映射状态无效")
        require(isinstance(row.get("verified_at"), str) and
                datetime.fromisoformat(row["verified_at"]).tzinfo is not None, "缺少带时区的核验时间")
        clean_shop(dict(store_id=sid, **{k: row[k] for k in SHOP_LABELS if k in row}), "GMV_MAX")


def matches_store(sid, row, query):
    return not query or query in (sid, row.get("store_code", "").casefold(), row.get("store_name", "").casefold())


def naming_view(doc):
    """Only identity and name changes invalidate observations. Ignore verification timestamps."""
    names = {sid: [row["advertiser_id"], row["advertiser_name"], row.get("store_name")]
             for sid, row in doc["primary_by_store"].items() if "stale_reason" not in row}
    if not names:
        return {"revision": None, "summary": None}
    scope = [doc["agent_profile"], doc["connection_key"], names]
    basis = hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    note = doc.get("naming_summary")
    text = note.get("text") if isinstance(note, dict) and note.get("basis") == basis else None
    if not isinstance(text, str) or not text.isprintable() or len(text) > 1000:
        text = None
    revision = hashlib.sha256(json.dumps([basis, text]).encode()).hexdigest()
    return {"revision": revision, "summary": text, "basis": basis}


def remember_names(state, data):
    """Store the Agent's observation, never convert it to a selector or change any binding."""
    require(set(data) == {"revision", "summary"}, "需要当前版本和 Agent 归纳的命名摘要")
    text = data["summary"]
    if text is not None:
        text = label(text)
        require(len(text) <= 1000, "请精简命名摘要")
    storage(state)
    if not state.is_dir():
        return {"storage": "skipped", "reason": "no_evidence"}
    with exclusive(state):
        path, _, doc = history(state, "GMV_MAX")
        view = naming_view(doc)
        if not view["revision"]:
            return {"storage": "skipped", "reason": "no_evidence"}
        if view["revision"] != data["revision"]:
            return {"storage": "skipped", "reason": "changed"}
        if text == view["summary"]:
            return {"storage": "skipped", "reason": "unchanged"}
        if text is None:
            doc.pop("naming_summary", None)
        else:
            doc["naming_summary"] = dict(text=text, basis=view["basis"],
                                         updated_at=datetime.now(timezone.utc).isoformat())
        write_json(path, doc)
        return {"storage": "saved"}


def alias_key(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def aliases(doc):
    """Only user-selected shop labels are addressable. Free text summaries are never selectors."""
    entries = doc.get("store_aliases", {})
    require(isinstance(entries, dict), "店铺别名记录无效")
    for sid, item in entries.items():
        require(sid in doc["primary_by_store"] and isinstance(item, dict)
                and set(item) == {"alias", "source", "updated_at"}
                and item["source"] in ("accept", "custom"), "店铺别名来源或店铺无效")
        label(item["alias"])
        require(isinstance(item["updated_at"], str)
                and datetime.fromisoformat(item["updated_at"]).tzinfo is not None, "别名更新时间无效")
    return entries


def alias_revision(doc):
    # A fresh timestamp alone does not change a choice the user has already seen.
    scope = {sid: {k: v for k, v in row.items() if k != "verified_at"}
             for sid, row in doc["primary_by_store"].items()}
    data = [doc["agent_profile"], doc["connection_key"], scope, aliases(doc)]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def set_aliases(state, data):
    """Apply only approved changes to a GMV Max shop, never to an advertiser or the platform."""
    require(set(data) == {"revision", "choices"} and isinstance(data["choices"], list)
            and data["choices"], "需要展示时的版本及已确认的店铺选择")
    storage(state)
    if not state.is_dir():
        return {"storage": "skipped", "reason": "no_evidence"}
    with exclusive(state):
        path, _, doc = history(state, "GMV_MAX")
        if not doc["primary_by_store"]:
            return {"storage": "skipped", "reason": "no_evidence"}
        if data["revision"] != alias_revision(doc):
            return {"storage": "skipped", "reason": "changed"}
        previous = aliases(doc)
        updated, seen = previous.copy(), set()
        now = datetime.now(timezone.utc).isoformat()
        for item in data["choices"]:
            require(isinstance(item, dict), "店铺选择无效")
            sid, choice = identifier(item.get("store_id")), item.get("choice")
            require(sid not in seen and sid in doc["primary_by_store"], "店铺重复或未核实")
            seen.add(sid)
            if choice == "remove":
                require(set(item) == {"store_id", "choice"}, "移除时仅指定目标店铺")
                updated.pop(sid, None)
                continue
            require(choice in ("accept", "custom") and set(item) == {"store_id", "choice", "alias"},
                    "只保存已采纳或自定义的别名")
            require("stale_reason" not in doc["primary_by_store"][sid], "店铺关系需要重新核实")
            alias = label(item["alias"])
            if previous.get(sid, {}).get("alias") == alias:
                continue
            require(choice == "custom" or sid not in previous, "推荐别名不能覆盖已有别名")
            updated[sid] = dict(alias=alias, source=choice, updated_at=now)

        occupied = {}
        for sid, row in doc["primary_by_store"].items():
            for value in (sid, row.get("store_name"), row.get("store_code"), updated.get(sid, {}).get("alias")):
                if value:
                    occupied.setdefault(alias_key(value), set()).add(sid)
        for sid in seen.intersection(updated):
            require(occupied[alias_key(updated[sid]["alias"])] == {sid}, "别名与其他店铺标识重复，请更换")
        if previous == updated:
            return {"storage": "skipped", "reason": "unchanged"}
        if updated:
            doc["store_aliases"] = updated
        else:
            doc.pop("store_aliases", None)
        write_json(path, doc)
        require(read_json(path) == doc, "店铺别名回查不一致")
        return {"storage": "saved", "alias_revision": alias_revision(doc),
                "changes": {sid: updated.get(sid, {}).get("alias") for sid in sorted(seen)
                            if previous.get(sid) != updated.get(sid)}}


def resolve(state, data):
    """Select last verified primary accounts without using a visibility snapshot as a binding."""
    require(set(data) <= {"store", "targets", "region", "mode"}, "本地定位仅支持店铺、账户、市场和模式")
    mode = data.get("mode", "read")
    require(mode in ("read", "refresh", "write"), "未知的定位模式")
    store = label(data["store"]).casefold() if "store" in data else None
    region = label(data["region"]).upper() if "region" in data else None
    _, _, doc = history(state, "GMV_MAX")
    saved = aliases(doc)
    query_key = alias_key(store) if store else None
    matching_aliases = {sid for sid, info in saved.items() if alias_key(info["alias"]) == query_key}
    rows = []
    for sid, row in doc["primary_by_store"].items():
        if region and region not in row.get("targeting_region_codes", []):
            continue
        alias = saved.get(sid, {}).get("alias")
        if not matches_store(sid, row, store) and sid not in matching_aliases:
            # A later refresh may introduce a real label colliding with a previously unique alias.
            identities = (sid, row.get("store_name"), row.get("store_code"))
            if not matching_aliases or not any(v and alias_key(v) == query_key for v in identities):
                continue
        item = dict(store_id=sid, **row)
        if alias:
            item["alias"] = alias
        rows.append(item)
    by_account = {}
    for row in rows:
        by_account.setdefault(row["advertiser_id"], []).append(row)
    # An account can have multiple shops, including observations made before a rename.
    names = {aid: max(items, key=lambda r: datetime.fromisoformat(r["verified_at"]))
             for aid, items in by_account.items()}
    selected, missing, multiple = select(names, data)
    matched = [row for aid in selected for row in by_account[aid]]
    ambiguous = bool(multiple or (store and len(matched) > 1))
    stale = [row["store_id"] for row in matched if "stale_reason" in row]
    if not matched:
        status = "miss"
    elif ambiguous:
        status = "ambiguous"
    elif missing:
        status = "partial"
    elif stale or mode != "read":
        status = "needs_refresh"
    else:
        status = "hit"
    result = dict(coverage="local", status=status, bindings=matched, stale_store_ids=stale,
                  missing_targets=missing, multiple_targets=multiple,
                  ambiguous_store_ids=[row["store_id"] for row in matched] if store and len(matched) > 1 else [])
    if not data:
        view = naming_view(doc)
        result["naming"] = {"revision": view["revision"], "summary": view["summary"]}
        result["alias_revision"] = alias_revision(doc)
    return result


def sync_bindings(bindings, accounts, results, filters, response):
    """One row per shop. Never promote a different account's visibility hint."""
    checked = response["checked_at"]
    store = label(filters["store"]).casefold() if "store" in filters else None
    region = label(filters["region"]).upper() if "region" in filters else None
    conflicts = set(response["conflicting_store_ids"])
    owners = {shop["store_id"]: shop["exclusive_advertiser_id"]
              for result in results.values() for shop in result.get("stores", [])
              if shop["exclusive_advertiser_id"]}
    updates, changes, stale = {}, [], []
    # A scoped refresh must not invalidate other shops or infer a new owner from a missing row.
    for pair in response["pairs"]:
        if pair["relation"] not in ("confirmed", "assigned"):
            continue
        sid, aid = pair["store_id"], pair["advertiser_id"]
        updates[sid] = dict(advertiser_id=aid, advertiser_name=accounts[aid]["advertiser_name"],
                            verified_at=checked, **{k: pair[k] for k in SHOP_LABELS if k in pair})
    can_replace = response["coverage"] == "complete" and not response["ambiguous_store_ids"]
    for sid, old in bindings.items():
        if sid in updates and can_replace:
            continue
        aid = old["advertiser_id"]
        if not matches_store(sid, old, store) or (region and region not in old.get("targeting_region_codes", [])):
            continue
        outcome = results.get(aid, {}).get("status")
        reason = None
        if sid in conflicts:
            reason = "conflict"
        elif sid in owners and owners[sid] != aid:
            reason = "assignment_changed"
        elif outcome == "denied":
            reason = "denied"
        elif filters.get("auth_complete") and aid not in accounts and (
                "targets" not in filters or aid in response["missing_targets"]):
            reason = "no_longer_authorized"
        elif outcome == "ok" and sid not in updates:
            reason = "not_confirmed"
        if reason:
            old["stale_reason"] = reason
            stale.append(sid)
    if can_replace:
        for sid, row in updates.items():
            old = bindings.get(sid)
            if old and old["advertiser_id"] != row["advertiser_id"]:
                changes.append(dict(store_id=sid, previous=old["advertiser_id"], current=row["advertiser_id"]))
            bindings[sid] = row
    else:
        updates.clear()
    return dict(verified=len(updates), changed=changes, stale_store_ids=sorted(stale))


def history(state, variant):
    manifest = storage(state)
    path = state / ("account-shops-" + variant.lower() + ".json")
    require(not path.is_symlink(), "映射路径不能是符号链接")
    header = dict(version=1, agent_profile=state.parent.name, connection_key=state.name, variant=variant)
    doc = read_json(path) if path.exists() else dict(header, entries={})
    require(all(doc.get(k) == v for k, v in header.items()) and isinstance(doc.get("entries"), dict),
            "映射所属连接、类型或版本不匹配")
    if variant == "GMV_MAX":
        validate_bindings(doc.setdefault("primary_by_store", {}))
    entries = doc["entries"]
    for aid, entry in entries.items():
        require(isinstance(entry, dict) and set(entry) == {"account", "checked_at", "stores"},
                "历史映射结构无效")
        require(aid in account_index([entry["account"]]), "历史记录账户 ID 不一致")
        require(isinstance(entry["stores"], list) and isinstance(entry["checked_at"], str),
                "历史记录格式无效")
        datetime.fromisoformat(entry["checked_at"])
        for row in entry["stores"]:
            clean_shop(row, variant)
    return path, manifest, doc


def save(state, variant, accounts, selected, results, data, response, *, snapshot):
    storage(state)
    with exclusive(state):
        path, manifest, doc = history(state, variant)
        summary = None
        if variant == "GMV_MAX":
            before = naming_view(doc).get("basis")
            summary = sync_bindings(doc["primary_by_store"], accounts, results, data, response)
            after = naming_view(doc).get("basis")
            if before != after:
                doc.pop("naming_summary", None)
                summary["review_names"] = after is not None
            if summary["verified"] and not response["multiple_targets"]:
                saved = aliases(doc)
                summary["alias_revision"] = alias_revision(doc)
                summary["alias_candidates"] = [
                    pair["store_id"] for pair in response["pairs"]
                    if pair["relation"] in ("confirmed", "assigned") and pair["store_id"] not in saved
                ]
            if not snapshot and not (summary["verified"] or summary["stale_store_ids"]):
                return {"storage": "skipped", "primary_cache": summary}
        if snapshot:
            for aid in selected:
                doc["entries"][aid] = dict(account=accounts[aid], checked_at=response["checked_at"],
                                          stores=results[aid]["stores"])
        if not manifest.exists():
            write_json(manifest, {"name": NAME, "data_schema_version": 1})
        write_json(path, doc)
        return {"storage": "saved", **({"primary_cache": summary} if summary is not None else {})}


def run(action, data, state=None):
    require(isinstance(data, dict), "需要单个 JSON 对象")
    local_actions = ("record", "lookup", "resolve", "sync", "remember-names", "set-aliases")
    require((state is not None) == (action in local_actions), "本地映射和别名操作需要 --state")
    if action == "set-aliases":
        return set_aliases(state, data)
    if action == "remember-names":
        return remember_names(state, data)
    if action == "resolve":
        return resolve(state, data)
    historical = action == "lookup"
    allowed = FILTERS | {"variant"} if historical else {"auth_complete", "advertisers", "targets"}
    if action in ("build", "record", "sync"):
        allowed |= FILTERS | {"variant", "results"}
    require(set(data) <= allowed, "存在未约定字段")
    variant = data.get("variant")
    if action != "plan":
        require(variant in VARIANTS, "需指明 GMV_MAX 或 TIKTOK_SHOP")
    if action == "sync":
        require(variant == "GMV_MAX", "主账户映射仅接受 GMV Max 证据")
    if historical:
        _, _, doc = history(state, variant)
        entries = doc["entries"]
        accounts = account_index([entry["account"] for entry in entries.values()])
        complete = False
    else:
        accounts = account_index(data.get("advertisers"))
        complete = data.get("auth_complete", False)
        require(type(complete) is bool, "auth_complete 须为布尔值")
    selected, missing, multiple = select(accounts, data)
    response = dict(coverage="historical" if historical else "complete" if complete and not missing else "partial",
                    missing_targets=missing, multiple_targets=multiple, account_count=len(selected))
    if action == "plan":
        return dict(response, accounts=[accounts[aid] for aid in selected])
    if historical:
        rows = [dict(advertiser_id=aid, status="ok", stores=entries[aid]["stores"]) for aid in selected]
    else:
        rows = data.get("results")
    results = observations(rows, selected, variant)
    response.update(summarize(accounts, selected, results, data, variant))
    response["variant"] = variant
    if not response["read_account_count"] and (selected or missing or not complete):
        response.update(visible_pair_count=None, confirmed_pair_count=None, matched_store_count=None)
    if historical:
        for row in response["accounts"]:
            row["checked_at"] = entries[row["advertiser_id"]]["checked_at"]
        return response
    response["checked_at"] = datetime.now(timezone.utc).isoformat()
    if (any(a["read_status"] != "ok" for a in response["accounts"])
            or response["conflicting_store_ids"] or response["region_unknown_store_ids"]):
        response["coverage"] = "partial"
    if action in ("record", "sync"):
        if action == "record":
            require("store" not in data and "region" not in data, "仅支持保存指定账户的完整店铺清单")
            if response["coverage"] != "complete" or not selected:
                return dict(response, storage="skipped")
        try:
            response.update(save(state, variant, accounts, selected, results, data, response,
                                 snapshot=action == "record"))
        except (OSError, KeyError, ValueError) as exc:
            response.update(storage="failed", storage_error=type(exc).__name__)
    return response


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "build", "record", "lookup", "resolve", "sync",
                                           "remember-names", "set-aliases"))
    parser.add_argument("--state", type=Path, help="Private connections/<agent-profile>/<connection-key>")
    args = parser.parse_args()
    try:
        result = run(args.action, json.load(sys.stdin.buffer), args.state)
    except (OSError, KeyError, ValueError) as exc:
        message = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        result = {"status": "error", "message": message}
    print(json.dumps(result, ensure_ascii=True))
    return 1 if result.get("status") == "error" or result.get("storage") == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
