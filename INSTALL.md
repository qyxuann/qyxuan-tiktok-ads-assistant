# TikTok 广告助手安装与更新

默认来源是 [qyxuann/qyxuan-tiktok-ads-assistant 的 main 分支](https://github.com/qyxuann/qyxuan-tiktok-ads-assistant/tree/main)。安装、检查更新、升级和回滚均可在没有 Git 的电脑上完成。默认走 HTTPS，无需安装 Git、配置镜像或等待 Release。比较程序根目录 [manifest.json](manifest.json) 的 `version` 判断新旧，按完整提交 SHA 锁定文件。

## 选择操作

用户只问方法、查看草稿或检查更新时，保留现有安装。用户明确要求安装、升级或回滚时，优先在本次授权范围内自动完成。分别核对 Skill 加载和广告账户读取。用户要求连接时执行[主动连接与授权](references/connection.md)，在宿主支持时主动发起 OAuth，登录和同意由用户完成。

- **首次安装**时按下方方式取得同一提交的说明和脚本。只安装根目录的 `SKILL.md`、`INSTALL.md`、`manifest.json`、`references/` 和 `scripts/`。同名目录已有内容时先核实来源，按升级流程处理。
- **日常检查**：在用户当地自然日首次实际使用本 Skill 时执行一次 `check --daily`。检查失败时照常执行原任务。用户主动说“检查更新”时直接运行 `check`，忽略日缓存和跳过标记。仅讨论说明、审阅或模拟时无需联网检查版本。
- **有新版本**：显示本地版本、远端版本、变更级别和远端 `changelog`。提供“立即升级、稍后提醒、跳过此版本”。稍后提醒沿用当天缓存，下一自然日再查。跳过仅对该版本的日常提醒生效。用户直接要求升级时，检查后可继续执行。
- **升级**：按刚确认的 SHA 安装。如果 main 在此期间移动，重新比较并核对用户确认的版本和更新说明。相同版本即使提交变化也跳过，远端较低时保留本地。遇到迁移需求，先说明数据兼容性，等待对应迁移方案。
- **回滚**：用户要求回滚时使用本地已校验的上一版备份，无需联网。回滚只恢复程序文件和对应的安装版本。

## 首次下载或从旧版升级

1. 用宿主工具或 HTTPS 获取官方 [main ZIP](https://github.com/qyxuann/qyxuan-tiktok-ads-assistant/archive/refs/heads/main.zip)。只在临时目录处理。GitHub 生成的 ZIP 注释包含本次快照的完整 40 位提交号，可用 Python 标准库 `zipfile.ZipFile(...).comment` 读取。也可通过 [GitHub 分支信息](https://api.github.com/repos/qyxuann/qyxuan-tiktok-ads-assistant/git/ref/heads/main) 取得 `object.sha` 后读取该提交的文件。只信任官方仓库，拒绝来源不明的附件、越界路径和链接。
2. 从同一提交读取 `INSTALL.md`、`manifest.json` 和 `scripts/update.py`。核对仓库、分支、版本和 SHA。安装或升级时传入该 SHA。若无法核实提交，停止部署并说明原因。
3. **从 v0.2.0 或更早版本升级且没有 Git 时**，直接用临时目录里的新版脚本执行 `check` 和 `upgrade`，沿用原 TARGET 和 STATE。保留原安装，避免手工替换脚本导致指纹不符。后续用已安装的新脚本即可。

## 支持本地脚本的 Agent

脚本使用 Python 3.9+ 标准库，Windows 可用 `py -3`。在安装目录之外执行。没有 Python 时直接使用下方宿主方式，不要求用户安装开发工具。

默认通过 HTTPS 读取 GitHub 的 main ZIP，从同一份快照取得 SHA、清单和文件。一次检查只请求一个快照。回滚直接读取本地备份。下载失败时优先用已授权的宿主工具。确认环境已有可用 Git 且确实需要时，可在安装、检查或升级命令后追加 `--transport git`。不要关闭 TLS 校验、改写全局配置或反复重试已失败的路径。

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

脚本返回的 JSON 状态决定程序更新步骤。

| 状态 | 处理 |
|---|---|
| current / local_newer | 版本相同或本地更高，保留本地。若同时要求连接，继续连接流程 |
| already_checked / skipped | 本次无需提醒 |
| update_available | 显示版本与更新说明，旧版缺少清单时注明“本地版本未知” |
| source_changed | 本次检查后的远端提交已变，重新检查 |
| migration_required | 数据结构版本不兼容，保留当前安装 |
| installed / upgraded / rolled_back | 文件校验通过，继续核验宿主加载 |
| error | 说明未完成的步骤及原因，联网失败时保留本地能力 |

## 仅支持宿主工具的 Agent

使用当前 Agent 已授权的 GitHub 工具或 HTTPS 获取 main 的 SHA，再按该 SHA 读取清单和文件。可将上方分支信息中的完整 SHA 代入 `https://github.com/qyxuann/qyxuan-tiktok-ads-assistant/archive/SHA.zip`。按语义版本规则逐段比较主、次、修订号，预发布低于同号正式版，构建元数据不影响排序。按上方流程复用缓存、提醒和征得同意。升级前核对本地来源和数据结构版本，备份程序及原版本记录。用宿主原生导入能力部署上方指定的文件集。核对入口、引用和文件内容，记录版本及提交号。缺少写权限时给出用户需手动完成的步骤。只有会话存储时，在本会话中复用检查结果，说明跨会话限制。

## 验证 Skill 加载与广告服务

刷新宿主技能清单，按[自检说明](references/initialization.md)核实加载来源和实际版本。需要新会话时报告“已部署，待加载验证”。确认升级导致 Skill 加载失败时，按本次升级的恢复流程还原备份并再次验证。广告连接或登录失败单独处理。

程序更新完成后读取已安装版本的说明并按[广告能力发现](references/capability-discovery.md)核对已有入口。安装或升级同时要求连接时，按[主动连接流程](references/connection.md)执行。即使未替换程序，也要处理本次明确提出的连接请求。当前版本缺少对应说明时，使用本次已核实的目标提交中的流程。仅检查更新时不启动连接。

## 配置 TikTok for Business MCP

本节由当前 Agent 执行，适用于添加、启用或修复服务。能通过现有入口执行只读查询时直接复用。用户明确指定 TT4B MCP 时，先确认动作来源再调用。

### 识别当前环境

1. 从当前会话和宿主提供的工具确认客户端名称、版本、运行方式（桌面、CLI、网页或远程）及配置生效范围。区分执行环境与最终生效的客户端。远程沙箱的文件、网络和服务清单只代表该环境。未确认宿主时，保留客户端原配置。
2. 优先查看宿主的连接器目录、MCP 管理工具或本机 CLI 帮助。查明如何列出连接、添加远程服务、完成 OAuth 和重新加载。若信息不足，查阅该客户端对应版本的官方文档。仅在无法识别且会影响操作时询问用户。
3. 检查已配置的服务及按需加载的工具。根据提供方、服务地址和工具描述识别已有连接，兼顾自定义名称。多个候选无法区分时请用户指定。

### 按现状处理

| 当前状态 | 操作 |
|---|---|
| 已可用 | 复用该连接，本次会话已完成的相同范围读取可作为验收依据。 |
| 连接器或插件显示已授权，当前会话没有可用工具 | 按[已授权连接的复验步骤](references/capability-discovery.md)检查会话范围、按需加载和工具别名。获准连接时优先激活当前会话，保留原配置。 |
| 已配置但停用 | 在授权范围内启用原连接并刷新工具列表。 |
| 首次需要登录或登录已失效 | 按[主动连接流程](references/connection.md)发起一次官方授权，已有授权窗口则沿用。仅检查时报告状态。 |
| 已授权或授权待确认 | 待确认时由用户完成登录，收到成功回执后自动复验。 |
| 单个账户缺少权限 | 核对该对象和授权范围，保留原连接。 |
| 工具暂不可见、超时或限流 | 检查延迟加载、宿主状态和权限，按错误提示复查后再决定是否需要添加。 |
| 确认缺少连接 | 按下方顺序选择当前环境能完成的配置方式。 |

### 获得许可后优先自动配置

用户明确要求“配置或复用 TT4B MCP”或已同意本次配置时，在对应客户端和作用范围内直接执行。若仅要求检查、安装、升级或登录而需额外添加或启用服务，先说明拟改动的连接和范围，获得同意后再修改。

1. 优先使用宿主原生的 TikTok for Business 官方连接器。若用户指定 TT4B MCP，先确认该入口实际提供对应 MCP 服务。
2. 宿主支持自定义远程 MCP 时，优先通过其管理工具或 CLI 添加服务。默认使用 TikTok 官方渐进式端点 `https://business-api.tiktok.com/open_mcp/tt-ads-mcp-layer`，按客户端文档配置远程 HTTP 和授权方式。[TikTok 官方接入说明](https://ads.tiktok.com/resources/help/article/about-tiktok-for-business-mcp-server?lang=zh)
3. 若需写配置文件，按当前版本文档定位配置并备份，只合并本次授权的服务项，保留其他配置。写入后核对解析结果。添加结果不明时先重查已有连接，避免重复创建。
4. 新增或启用后立即回读，继续[主动连接与授权](references/connection.md)。优先调用宿主的连接、登录或只读动作。若宿主只允许手动操作，给出已核实的客户端入口和必要步骤。

### 验收

新配置生效或授权完成后，复用宿主自动续跑的完整结果，或重新发现工具并按[只读自检](references/initialization.md)验证一次。报告所用客户端、连接是新增还是复用、实际验证的能力和保存结果。只生成供用户导入的文件时标明“已准备配置，尚未应用”。确认目标客户端已写入配置时标明“已配置，待验证”。身份授权或读取失败时保留已配置的连接，针对失败环节继续排查。若本会话无法加载新技能或新工具，合并给出一次新会话复验指令，避免反复安装。
