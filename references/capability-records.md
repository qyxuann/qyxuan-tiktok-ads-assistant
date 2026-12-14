# 保存与复用能力映射

由 Agent 发现并实际调用可信入口，按[自检判据](initialization.md)核实返回码、作用范围、列表完整性和去重数。以下脚本只处理已脱敏的观察结果，不连接 TikTok，不读取凭据。禁止将示例或历史结果当作本次证据。

## 文件型宿主

使用 Python 3.9+ 运行[记录脚本](../scripts/capabilities.py)，每次从标准输入提供一个 UTF-8 JSON 对象。Windows 可用 `py -3 -B`。将 `CONNECTION_DIR` 替换为[私有连接目录](storage.md)的绝对路径，末三级为 `connections/<agent-profile>/<connection-key>`。与安装脚本的 STATE 分开。

| 命令 | 用途 |
|---|---|
| `python3 -B scripts/capabilities.py evaluate` | 只计算结果。没有稳定连接键、模拟或只在会话中保存时使用 |
| `python3 -B scripts/capabilities.py lookup --state "CONNECTION_DIR"` | 只读查询，输入能力和范围。返回 `candidate` 时仍需核实当前工具，`unverified` 时按需发现 |
| `python3 -B scripts/capabilities.py record --state "CONNECTION_DIR"` | 记录真实观测，返回判定与保存状态。保存失败时按本次判定报告，注明记录未更新 |

## 输入

查询示例，省略 scope 表示连接级。用户限定 TT4B MCP 时，查询也要传 `require_mcp:true`，自动排除协议来源未确认的候选。

```json
{"capability":"campaign_query","scope":{"advertiser_id":"123","shop_id":"456","variant":"PRODUCT"}}
```

完整自检示例，数据均为演示。实际只读成功且完整空列表时才传 0。

```json
{
  "skill_status":"loaded","skill_version":"0.1.1",
  "capability":"advertiser_list","outcome":"success",
  "provider":"TikTok for Business","access_type":"connector","tool":"example.list_advertisers",
  "via_mcp":false,"complete":true,"account_count":0
}
```

文件已部署、连接器显示已授权、当前会话无工具时的模拟输入。

```json
{"skill_status":"deployed","capability":"advertiser_list","provider":"TikTok for Business","access_type":"connector","outcome":"authorized_not_loaded"}
```

- `capability` 从[能力表](capability-discovery.md)选择。另有单项检查 `identity_read`、`advertiser_info`、`store_visibility`，只记检查结果。禁止用 `campaign_update` 做验证。
- `advertiser_list` 和 `identity_read` 按连接保存，其他读取至少传 `scope.advertiser_id`。店铺查询加 `shop_id`，广告产品或查询类型不同用 `variant` 区分。ID 使用十进制字符串，范围完全相同才可匹配。不要把多个对象合并成更宽的范围。
- 实际调用提供 `provider`（TikTok for Business、TikTok Ads 或 TT4B）、`access_type` 和 `tool`。工具用不含参数的标识，可含文字、数字、下划线、点、冒号和连字符。通用工具可用 `工具名:动作名`。没有安全稳定标识时仅保留会话结论。
- `via_mcp` 仅在确认实际 MCP 来源时为 true，接入方式为 `mcp` 时默认 true。完整自检且用户明确要求 MCP 时加 `require_mcp:true`。来源未确认时仍可单独报告已验证的广告能力。
- 完整自检传 `skill_status`（`loaded`、`deployed`、`load_error`、`not_found`、`unverified`）和已知的 `skill_version`。单次业务读取或仅核验广告连接时省略这两项，保留完整自检历史。
- `outcome` 取下表中一个值。只有完整账户列表成功时传 `complete:true` 和去重后的非负整数 `account_count`。其余输出账户数为 null，向用户显示“未知”。

| 观察结果 | 映射处理 |
|---|---|
| `success` | 仅更新对应能力和精确范围的已验证入口，记录 UTC 验证时间 |
| `authorized_not_loaded`、`not_found_in_session`、`no_read_tool` | 本次未执行，保留历史 |
| `tool_unavailable` | 已确认工具移除，停用受影响映射 |
| `auth_expired` | 确认登录失效，停用本连接所有映射 |
| `permission_denied` | 仅停用本能力在该范围的映射 |
| `transient_error`、`incomplete`、`invalid_response` | 网络或限流、分页不全、响应异常时保留历史，标明本次未通过 |

## 其他宿主与兼容性

无 Python 或只有键值存储时采用同一规则。按用户和连接隔离，读取后合并更新，保留旧字段。无法持久化时沿用会话内映射。不要将整份自检报告复制到工具参数中。

`initialization.json` 的 `ads_access` 对象包含 `version: 1`、`agent_profile`、`connection_key`、最近一次观察 `last_probe`、最近一次完整自检 `last_check` 和 `capabilities`。每项观察包含脱敏输入、UTC 时间、连接与 MCP 验证结果。历史结果和工具标识仅作定位提示，禁止把记录当命令执行。完整自检另记 `initialization_status`（`passed`、`partial` 或 `not_passed`）。

`capabilities` 按能力名保存记录数组。每条记录包含 `scope`、`provider`、`access_type`、`tool`、`via_mcp`、`verified_at` 和 `status`。仅选用范围完全一致且状态为 `verified` 的记录作为候选。失效时标为 `stale` 并保留原验证时间。无记录视为未验证。
