# TikTok 广告助手安装与更新

默认来源是 [qyxuann/qyxuan-tiktok-ads-assistant 的 main 分支](https://github.com/qyxuann/qyxuan-tiktok-ads-assistant/tree/main)。本地和远端都以 Skill 根目录的 [manifest.json](manifest.json) 为准。只看 `version` 判断新旧，使用完整提交 SHA 锁定具体文件。

## 选择操作

用户只问方法、查看草稿或检查更新时，保留现有安装。用户明确要求安装、升级或回滚时，优先在本次授权范围内自动完成。分别核对 Skill 加载和广告账户读取。优先复用已启用的广告服务。涉及用户登录或授权时，引导用户在官方页面操作。

- **首次安装**：从可信仓库解析 main 的完整 SHA，获取该提交的安装说明和脚本。只安装根目录的 `SKILL.md`、`INSTALL.md`、`manifest.json`、`references/` 和 `scripts/`。同名目录已有内容时先核实来源，按升级流程处理。
- **日常检查**：在用户当地自然日首次实际使用本 Skill 时执行一次 `check --daily`。检查失败时照常执行原任务。用户主动说“检查更新”时直接运行 `check`，忽略日缓存和跳过标记。仅讨论说明、审阅或模拟时无需联网检查版本。
- **有新版本**：显示本地版本、远端版本、变更级别和远端 `changelog`。提供“立即升级、稍后提醒、跳过此版本”。稍后提醒沿用当天缓存，下一自然日再查。跳过仅对该版本的日常提醒生效。用户直接要求升级时，检查后可继续执行。
- **升级**：按刚确认的 SHA 安装。如果 main 在此期间移动，重新比较并核对用户确认的版本和更新说明。相同版本即使提交变化也跳过，远端较低时保留本地。遇到迁移需求，先说明数据兼容性，等待对应迁移方案。
- **回滚**：用户要求回滚时使用本地已校验的上一版备份，无需联网。回滚只恢复程序文件和对应的安装版本。

## 支持本地脚本的 Agent

使用 Python 3.9+ 标准库和 Git。私有仓库沿用已配置的 GitHub 读取权限。将以下示例中的路径和参数替换成实际值，在安装目录之外执行。Windows 可用 `py -3` 启动。首次安装从临时检出的可信提交运行脚本，后续使用已安装版本的脚本。

- `TARGET` 是宿主识别的完整 Skill 目录，末级目录名为 `qyxuan-tiktok-ads-assistant`。开发仓库和安装目录分开。
- `STATE` 是该安装实例独享的[私有记录目录](references/storage.md)，每次沿用同一路径。
- `SHA` 是本次确认的完整提交号，`VERSION` 是提示的具体版本。仅在用户已授权对应操作时使用 `--approved`。

```text
python3 scripts/update.py install --target TARGET --state STATE --sha SHA --approved
python3 scripts/update.py check --target TARGET --state STATE --daily
python3 scripts/update.py check --target TARGET --state STATE
python3 scripts/update.py skip --target TARGET --state STATE --version VERSION
python3 scripts/update.py upgrade --target TARGET --state STATE --sha SHA --approved
python3 scripts/update.py rollback --target TARGET --state STATE --approved
```

脚本输出 JSON。按返回状态处理：

| 状态 | 处理 |
|---|---|
| current / local_newer | 版本相同或本地更高，保留本地 |
| already_checked / skipped | 本次无需提醒 |
| update_available | 显示版本与更新说明，旧版缺少清单时注明“本地版本未知” |
| source_changed | 本次检查后的远端提交已变，重新检查 |
| migration_required | 数据结构版本不兼容，保留当前安装 |
| installed / upgraded / rolled_back | 文件校验通过，继续核验宿主加载 |
| error | 说明未完成的步骤及原因，联网失败时保留本地能力 |

## 仅支持宿主工具的 Agent

使用当前 Agent 已授权的 GitHub 工具解析 main 的 SHA，通过该 SHA 读取清单和文件。按语义版本规则逐段比较主、次、修订号，预发布低于同号正式版，构建元数据不影响排序。按上方流程复用缓存、提醒和征得同意。升级前核对本地来源和数据结构版本，备份程序及原版本记录。使用宿主原生导入能力部署同一提交的完整文件集。缺少写权限时给出用户需手动完成的步骤。只有会话存储时，在本会话中复用检查结果，说明跨会话限制。

## 验证 Skill 加载与广告服务

刷新宿主技能清单，按[自检说明](references/initialization.md)核实加载来源和实际版本。需要新会话时报告“已部署，待加载验证”。确认升级导致 Skill 加载失败时，按本次升级的恢复流程还原备份并再次验证。广告连接或登录失败单独处理。

安装后按[广告能力发现](references/capability-discovery.md)核对当前 Agent 的连接器、插件、内置工具等入口并验证授权账户读取。已有入口通过验证时直接复用，标明真实接入方式。仅当用户明确指定 MCP 时，另行核实协议和服务来源。找不到工具时先核对连接是否已授权但未加载。确认缺少连接且已获相应许可后，按下节自动配置。

## 配置 TikTok for Business MCP

本节由当前 Agent 执行。用户只要求配置 MCP 时，可直接从此处开始。

### 识别当前环境

1. 从当前会话和宿主提供的工具确认客户端名称、版本、运行方式（桌面、CLI、网页或远程）及配置生效范围。区分执行环境与最终生效的客户端。远程沙箱的文件、网络和服务清单只代表该环境。未确认宿主时，保留客户端原配置。
2. 优先查看宿主的连接器目录、MCP 管理工具或本机 CLI 帮助。查明如何列出连接、添加远程服务、完成 OAuth 和重新加载。若信息不足，查阅该客户端对应版本的官方文档。仅在无法识别且会影响操作时询问用户。
3. 检查已配置的服务及按需加载的工具。根据提供方、服务地址和工具描述识别已有连接，兼顾自定义名称。多个候选无法区分时请用户指定。

### 按现状处理

| 当前状态 | 操作 |
|---|---|
| 已可用 | 复用该连接，已有符合本次范围的成功查询可直接作为验收依据。 |
| 连接器或插件显示已授权，当前会话没有可用工具 | 按[已授权连接的复验步骤](references/capability-discovery.md)检查会话范围、按需加载和工具别名。保留原连接，只有明确的身份失效证据才引导重新授权。 |
| 已配置但停用 | 在授权范围内启用原连接并刷新工具列表。 |
| 登录失效或账户缺少权限 | 沿用原连接。确认登录失效时引导重新登录。单个账户无权限时核对目标账户的授权范围。 |
| 工具暂不可见、超时或限流 | 检查延迟加载、宿主状态和权限，按错误提示复查后再决定是否需要添加。 |
| 确认缺少连接 | 按下方顺序选择当前环境能完成的配置方式。 |

### 获得许可后优先自动配置

用户明确要求“配置或复用 TT4B MCP”或已同意本次配置时，直接继续。只要求检查或安装 Skill 时，先说明拟添加或启用的连接、客户端与生效范围，征得同意后再改动。

1. 优先使用宿主原生的 TikTok for Business 官方连接器。若用户指定 TT4B MCP，先确认该入口实际提供对应 MCP 服务。
2. 宿主支持自定义远程 MCP 时，优先通过其管理工具或 CLI 添加服务。默认使用 TikTok 官方渐进式端点 `https://business-api.tiktok.com/open_mcp/tt-ads-mcp-layer`，按客户端文档配置远程 HTTP 和授权方式。[TikTok 官方接入说明](https://ads.tiktok.com/resources/help/article/about-tiktok-for-business-mcp-server?lang=zh)
3. 若需写配置文件，按当前版本文档定位配置并备份，只合并本次授权的服务项，保留其他配置。写入后核对解析结果。添加结果不明时先重查已有连接，避免重复创建。
4. 需要登录或 OAuth 同意时，由用户在官方页面完成。若宿主只允许手动操作，给出当前客户端的具体入口、需要填的值和授权步骤。若宿主缺少远程 MCP 能力，说明受限环节与可行的接入方式。

### 验收

重新发现工具并按[只读自检](references/initialization.md)验证。报告所用客户端、连接是新增还是复用、实际验证的能力和保存结果。只生成供用户导入的文件时标明“已准备配置，尚未应用”。确认目标客户端已写入配置时标明“已配置，待验证”。身份授权或读取失败时保留已配置的连接，针对失败环节继续排查。若本会话无法加载新技能或新工具，合并给出一次新会话复验指令，避免反复安装。
