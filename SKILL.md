---
name: qyxuan-tiktok-ads-assistant
description: 用于 TikTok for Business（TT4B）广告助手的安装自检、MCP 连接与授权排查，以及按 GitHub main 分支的 manifest.json 检查更新、安装、升级和回滚本 Skill。
---

# qyxuan-tiktok-ads-assistant

## 入口

| 用户意图 | 读取的说明 |
|---|---|
| “TikTok for Business MCP / Skill 装好了吗”“初始化”“自检一下”“上次检查结果” | [安装与连接自检](references/initialization.md) |
| 安装广告助手、配置 TT4B MCP、检查更新、升级或回滚 | [安装与版本管理](INSTALL.md) |
| 查找、保存或复用记录 | [运行数据存储](references/storage.md) |
| 编写新的广告操作说明 | [业务模块模板](references/module-template.md) |

用户只查 Skill 时只核验加载情况，只查 MCP 时只核验工具和只读连接。用户要求完整自检时，两项独立进行。若用户仅询问方法、查看模板或审阅草稿，直接说明流程。

## 版本检查

对日常业务请求，在当地每天首次使用时，按[安装与版本管理](INSTALL.md)运行每日检查。主动检查更新时立即查。安装、升级、回滚、只读历史查询和文档审阅按各自流程处理。比较本地与远端 [manifest.json](manifest.json) 的版本号，仅远端版本更高时提示升级、稍后提醒或跳过此版本。检查失败时继续用户原任务。

自检或检查更新只报告结果。用户同意安装或升级后，在授权范围内优先自动完成，再按自检流程验收。

## 业务模块扩展

后续按用户要完成的操作添加模块，在入口登记触发条件及相对链接。涉及具体广告产品时，由模块说明适用产品和必需参数。

账户级任务按广告账户定位。依赖店铺的任务再定位店铺。各模块共用初始化与存储约定，具体经营规则由对应模块定义。
