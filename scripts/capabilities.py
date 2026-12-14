"""Evaluate sanitized host observations and cache scoped routes. No network calls."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

# Keep the deployed file fingerprint intact even if the caller omits -B.
sys.dont_write_bytecode = True
from update import NAME, VERSION, exclusive, read_json, write_json

CAPABILITIES = ("advertiser_list", "advertiser_info", "store_list",
                "balance_query", "campaign_query", "campaign_update",
                "report_query", "product_query", "creative_query")
PROBES = ("identity_read", "store_visibility")
ACCESS = ("connector", "plugin", "extension", "app", "skill", "mcp", "native_tool", "cli")
CONNECTION_EVENTS = ("connection_missing", "connection_disabled", "read_ready", "auth_required",
                     "auth_pending", "auth_granted", "auth_cancelled", "auth_failed", "manual_required")
NO_CALL = ("authorized_not_loaded", "not_found_in_session", "no_read_tool", "tool_unavailable") + CONNECTION_EVENTS
OUTCOMES = NO_CALL + ("success", "auth_expired", "permission_denied", "transient_error",
                      "incomplete", "invalid_response")
FIELDS = {"capability", "scope", "outcome", "provider", "access_type", "tool", "via_mcp",
          "complete", "account_count", "skill_status", "skill_version", "require_mcp"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def target(data):
    cap, scope = data.get("capability"), data.get("scope", {})
    require(cap in CAPABILITIES + PROBES, "未知能力")
    require(isinstance(scope, dict) and set(scope) <= {"advertiser_id", "shop_id", "variant"},
            "范围字段无效")
    for key, value in scope.items():
        pattern = r"[a-zA-Z0-9_.-]{1,64}" if key == "variant" else r"[0-9]{1,40}"
        require(isinstance(value, str) and re.fullmatch(pattern, value), "范围标识必须为规范字符串")
    if cap in ("advertiser_list", "identity_read"):
        require(not scope, "连接级验证不接受对象范围")
    else:
        require("advertiser_id" in scope, "需要广告账户 ID")
        if cap == "advertiser_info":
            require(set(scope) == {"advertiser_id"}, "账户资料按单个广告账户验证")
        if cap == "store_list":
            require(set(scope) == {"advertiser_id", "variant"} and
                    scope["variant"] in ("GMV_MAX", "TIKTOK_SHOP"), "需要广告账户及店铺列表类型")
        if cap == "store_visibility":
            require("shop_id" in scope, "需要店铺 ID")
    return cap, scope


def validate_route(data, *, require_source):
    access, provider, tool = (data.get(k) for k in ("access_type", "provider", "tool"))
    require(access is None or access in ACCESS, "未知接入方式")
    require(provider in (None, "TikTok for Business", "TikTok Ads", "TT4B"), "未知广告服务")
    if tool is not None:
        require(isinstance(tool, str) and re.fullmatch(r"[\w.:-]{1,180}", tool), "仅保存无参数的工具标识")
    if require_source:
        require(access and provider and tool, "实际调用需要来源、接入方式和工具标识")
    via_mcp = data.get("via_mcp", access == "mcp")
    require(type(via_mcp) is bool and (access != "mcp" or via_mcp), "MCP 入口与来源标记矛盾")
    return via_mcp


def next_action(data, result):
    """Advise the host for this request only. Never execute or persist user consent."""
    mode = data.get("mode", "check")
    attempted = data.get("attempted", [])
    require(mode in ("check", "connect", "configure"), "未知连接模式")
    require(isinstance(attempted, list) and all(
        action in ("configure", "refresh", "authorize", "verify") for action in attempted
    ), "只接受本次请求的已尝试步骤")
    outcome = result["outcome"]
    if outcome in ("auth_cancelled", "auth_failed", "manual_required"):
        return "report"
    if outcome == "auth_pending":
        return "wait_for_user"
    if outcome in ("not_found_in_session", "no_read_tool", "tool_unavailable"):
        return "report" if "refresh" in attempted else "refresh_tools"
    if outcome != "connection_missing" and result.get("require_mcp") and not result["via_mcp"]:
        return "verify_source"
    if outcome in ("connection_missing", "connection_disabled"):
        if "configure" in attempted or mode == "check":
            return "report"
        if mode != "configure":
            return "ask_configuration"
        return "add_connection" if outcome == "connection_missing" else "enable_connection"
    if outcome == "authorized_not_loaded":
        if "refresh" in attempted:
            return "report"
        return "refresh_tools" if mode == "check" else "activate_and_refresh"
    if outcome in ("auth_required", "auth_expired"):
        if mode == "check" or "authorize" in attempted:
            return "report"
        return "start_authorization"
    if outcome == "auth_granted":
        return "report" if "verify" in attempted else "refresh_and_read"
    if outcome == "read_ready":
        return "report" if "verify" in attempted else "read_advertisers"
    return "report"


def evaluate(data):
    require(set(data) <= FIELDS | {"mode", "attempted"}, "只接受约定的脱敏字段")
    cap, scope = target(data)
    require(cap != "campaign_update", "自检不验证写入权限")
    outcome = data.get("outcome")
    require(outcome in OUTCOMES, "需提供实际验证结果")
    if outcome in CONNECTION_EVENTS or "mode" in data or "attempted" in data:
        require(cap == "advertiser_list", "连接流程仅适用于授权广告账户读取")
    needs_tool = outcome == "read_ready" or (outcome not in NO_CALL and outcome != "auth_expired")
    via_mcp = validate_route(data, require_source=needs_tool)
    known_service = outcome in CONNECTION_EVENTS + ("auth_expired",) and outcome not in (
        "connection_missing", "manual_required")
    if known_service or (outcome == "authorized_not_loaded" and data.get("mode", "check") != "check"):
        require(data.get("provider") and data.get("access_type"), "连接事件需要已确认的提供方和接入方式")
    for key in ("require_mcp", "complete"):
        require(key not in data or type(data[key]) is bool, "标记必须为布尔值")
    success = outcome == "success"
    list_read = success and cap == "advertiser_list"
    count = data.get("account_count")
    if list_read:
        require(data.get("complete") and type(count) is int and count >= 0, "需提供完整列表的去重总数")
    else:
        require(count is None and not data.get("complete"), "只有完整读取授权账户才能记录总数")
    result = {k: v for k, v in data.items() if k in FIELDS}
    result.update(scope=scope, account_count=count, via_mcp=via_mcp,
                  checked_at=datetime.now(timezone.utc).isoformat())
    result["connection_status"] = "available" if success else outcome
    no_read = outcome in NO_CALL or (outcome == "auth_expired" and not data.get("tool"))
    result["mcp_status"] = ("not_executed" if no_read else
                            "unconfirmed" if not via_mcp else "verified" if success else "failed")
    if "skill_version" in data:
        version = data["skill_version"]
        require("skill_status" in data and isinstance(version, str) and VERSION.fullmatch(version),
                "需要已核实的 Skill 状态和版本号")
    if "skill_status" in data:
        result["skill_name"] = NAME
        skill = data["skill_status"]
        require(skill in ("loaded", "deployed", "load_error", "not_found", "unverified"),
                "未知 Skill 加载状态")
        passed = skill == "loaded" and list_read and (via_mcp or not data.get("require_mcp"))
        partial = skill in ("loaded", "deployed", "load_error") or success or data.get("access_type") is not None
        result["initialization_status"] = "passed" if passed else "partial" if partial else "not_passed"
    return result


def storage(state):
    require(state.is_absolute() and ".." not in state.parts, "请使用连接记录目录的绝对路径")
    require(state.parent.parent.name == "connections", "需要 connections/<agent-profile>/<connection-key>")
    root = state.parent.parent.parent
    require(Path(__file__).resolve().parents[1] not in state.resolve().parents, "数据目录须位于 Skill 外")
    for path in (state.parent.parent, state.parent, state, root / "manifest.json",
                 state / "initialization.json", state / "update.lock"):
        require(not path.is_symlink(), "记录路径不能是符号链接")
    manifest = root / "manifest.json"
    if manifest.exists():
        meta = read_json(manifest)
        require(meta.get("name") == NAME and type(meta.get("data_schema_version")) is int
                and meta["data_schema_version"] == 1 and "repository" not in meta, "用户数据清单不兼容")
    return manifest


def load(state):
    path = state / "initialization.json"
    doc = read_json(path) if path.exists() else {}
    expected = {"version": 1, "agent_profile": state.parent.name, "connection_key": state.name}
    block = doc.setdefault("ads_access", dict(expected, capabilities={}))
    require(isinstance(block, dict) and all(block.get(k) == v for k, v in expected.items()),
            "连接标识或记录版本不匹配")
    routes = block.get("capabilities")
    require(isinstance(routes, dict) and all(isinstance(rows, list) and
            all(isinstance(row, dict) and isinstance(row.get("scope"), dict) for row in rows)
            for rows in routes.values()), "能力映射损坏")
    return doc, block


def lookup(state, data):
    require(set(data) <= {"capability", "scope", "require_mcp"}, "查询仅接受能力、范围和 MCP 限制")
    require(type(data.get("require_mcp", False)) is bool, "MCP 限制必须为布尔值")
    cap, scope = target(data)
    storage(state)
    _, block = load(state)
    if cap in CAPABILITIES and cap != "campaign_update":
        for row in block["capabilities"].get(cap, []):
            if row["scope"] != scope or row.get("status") != "verified":
                continue
            via_mcp = validate_route(row, require_source=True)
            if data.get("require_mcp") and not via_mcp:
                continue
            route = {k: row[k] for k in ("scope", "provider", "access_type", "tool", "verified_at")}
            return dict(route, status="candidate", capability=cap, via_mcp=via_mcp)
    return {"status": "unverified", "capability": cap, "scope": scope}


def record(state, result):
    manifest = storage(state)
    with exclusive(state):
        doc, block = load(state)
        if not manifest.exists():
            write_json(manifest, {"name": NAME, "data_schema_version": 1})
        block["last_probe"] = result
        if "initialization_status" in result:
            block["last_check"] = result
        cap, scope, outcome = (result[k] for k in ("capability", "scope", "outcome"))
        routes = block["capabilities"]
        if outcome == "success" and cap in CAPABILITIES:
            rows = [r for r in routes.get(cap, []) if r["scope"] != scope]
            route = {key: result[key] for key in ("scope", "provider", "access_type", "tool", "via_mcp")}
            rows.append(dict(route, status="verified", verified_at=result["checked_at"]))
            routes[cap] = rows
        elif outcome in ("auth_expired", "permission_denied", "tool_unavailable"):
            for name, rows in routes.items():
                for row in rows:
                    same = name == cap and row["scope"] == scope
                    if outcome == "tool_unavailable" and result.get("tool"):
                        same = (result["tool"] == row["tool"] and
                                result.get("access_type", row["access_type"]) == row["access_type"])
                    if outcome == "auth_expired" or same:
                        row.update(status="stale", reason=outcome, invalidated_at=result["checked_at"])
        write_json(state / "initialization.json", doc)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("evaluate", "lookup", "record"))
    parser.add_argument("--state", type=Path, help="Private connections/<agent-profile>/<connection-key>")
    args = parser.parse_args()
    if (args.action == "evaluate") != (args.state is None):
        parser.error("Only lookup and record require --state")
    try:
        data = json.load(sys.stdin.buffer)
        require(isinstance(data, dict), "需要单个 JSON 对象")
        result = lookup(args.state, data) if args.action == "lookup" else evaluate(data)
        action = None
        if args.action != "lookup" and result["capability"] == "advertiser_list":
            action = next_action(data, result)
        if args.action == "record":
            try:
                record(args.state, result)
                result["storage"] = "saved"
            except (OSError, KeyError, ValueError) as exc:
                result["storage"] = "failed"
                result["storage_error"] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        if action:
            result["next_action"] = action
        print(json.dumps(result, ensure_ascii=True))
        return 1 if result.get("storage") == "failed" else 0
    except (OSError, KeyError, ValueError) as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=True))
        return 1


if __name__ == "__main__":
    sys.exit(main())
