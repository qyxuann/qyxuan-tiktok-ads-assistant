---
name: qyxuan-tiktok-ads-assistant
description: 用于 TikTok 广告助手的安装、初始化和自检，发现 TikTok for Business（TT4B）广告连接器、插件、内置工具或 MCP，主动连接、发起 OAuth 授权、复验授权广告账户读取，排查已授权但无法调用等问题，按 GitHub main 的 manifest.json 检查更新、升级和回滚。
---

# qyxuan-tiktok-ads-assistant

## 入口

| 用户意图 | 读取的说明 |
|---|---|
| “装好了吗”“检查广告连接”“TT4B MCP 能用吗”“初始化”“上次检查结果” | [安装与连接自检](references/initialization.md) |
| 查找或复用广告工具、连接器已授权但找不到工具、确认某项能力 | [广告能力发现](references/capability-discovery.md) |
| 主动连接广告服务、发起 OAuth、恢复登录、授权后继续、添加或启用 TT4B MCP | [主动连接与授权](references/connection.md) |
| 安装广告助手、检查更新、升级或回滚 | [安装与版本管理](INSTALL.md) |
| 查找、保存或复用记录 | [运行数据存储](references/storage.md) |
| 编写新的广告操作说明 | [业务模块模板](references/module-template.md) |

只查 Skill 时核验加载情况。只查 MCP 时核实 MCP 来源和实际只读调用。完整初始化分别检查本助手和授权广告账户读取。仅询问方法、审阅或模拟时说明流程，不更改配置或记录。

## 版本检查

日常业务请求按当地每天首次使用执行[每日检查](INSTALL.md)。主动检查更新时立即查。安装、升级、回滚、只读历史查询和文档审阅按各自流程处理。比较本地与远端 [manifest.json](manifest.json) 的版本号，仅远端更高时提示升级、稍后提醒或跳过此版本。检查失败时继续原任务。

仅检查更新时报告结果。安装或升级并连接时，先完成版本处理，再按[主动连接与授权](references/connection.md)执行。已是最新版也继续用户要求的连接。已有明确配置许可时直接在对应范围内操作。发起登录后由用户在官方页面确认，随后自动只读复验。

## 业务模块扩展

按[模块模板](references/module-template.md)登记入口。模块声明能力名称和范围，按[广告能力发现](references/capability-discovery.md)复用当前环境的工具，按[存储约定](references/storage.md)留档。账户级任务按广告账户定位，涉及店铺时再定位店铺。能力清单仅用于接入与验证，具体策略和操作由各业务模块定义。
