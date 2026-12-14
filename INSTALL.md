# TikTok 广告助手安装与更新

默认来源是 [qyxuann/qyxuan-tiktok-ads-assistant 的 main 分支](https://github.com/qyxuann/qyxuan-tiktok-ads-assistant/tree/main)。本地和远端都以 Skill 根目录的 [manifest.json](manifest.json) 为准。只看 `version` 判断新旧，使用完整提交 SHA 锁定具体文件。

## 选择操作

用户只问方法、查看草稿或检查更新时，保留现有安装。用户明确要求安装、升级或回滚时，优先在本次授权范围内自动完成。分别核对 Skill 和 TT4B MCP，复用已启用的组件。涉及用户登录或授权时，引导用户在官方页面操作。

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

## 加载验收和 MCP

刷新宿主技能清单，按[自检说明](references/initialization.md)核实加载来源和实际版本。需要新会话时报告“已部署，待加载验证”。确认升级导致 Skill 加载失败时，按本次升级的恢复流程还原备份并再次验证。TT4B 登录失败单独处理。

用户允许配置 MCP 后，优先使用当前 Agent 的官方连接器。支持远程 MCP 的宿主可按[官方接入说明](https://ads.tiktok.com/resources/help/article/about-tiktok-for-business-mcp-server?lang=zh)使用渐进式端点 `https://business-api.tiktok.com/open_mcp/tt-ads-mcp-layer`。按请求报告部署版本、加载状态、只读验证及记录保存情况。
