# TikTok 广告助手

把对应的一句话发给能读取本仓库、支持安装 Skill 的 Agent。

## 首次安装

> 请按 https://github.com/qyxuann/qyxuan-tiktok-ads-assistant/blob/main/INSTALL.md 安装 TikTok 广告助手并主动连接 TikTok for Business。复用已有连接，允许启用已停用的连接或在确认缺失时自动配置官方连接器或 TT4B MCP。需要登录时请主动发起官方授权，由我确认。完成后只读查询授权广告账户，报告助手加载状态、接入方式和去重账户数，保存自检结果。不要修改广告。

## 更新并连接

> 请按 https://github.com/qyxuann/qyxuan-tiktok-ads-assistant/blob/main/INSTALL.md 立即检查并升级 qyxuan-tiktok-ads-assistant 到 main 最新版，自动备份并保留运行记录。即使已是最新版，也请主动连接 TikTok for Business。优先复用已有连接，允许启用原连接或在确认缺失时自动配置官方连接器或 TT4B MCP。需要登录时请主动发起官方授权，由我确认。授权后自动只读复验，报告版本、助手加载状态、接入方式和去重账户数，保存结果。不要修改广告。

新版按客户端提供的能力发起连接。若客户端只能手动登录，Agent 会给出当前环境可用的入口。若需要重载，在新会话说“继续复验 TikTok 广告助手和原连接，只读查询授权广告账户，不要重复配置”。

## 版本管理

说“检查更新”可随时查看新版本，日常使用当天首次检查。说“升级到最新版”授权自动备份和升级，说“回滚到上一版”恢复本地备份。仅检查或升级程序时，不会自动新增广告连接。

维护者在功能验证后更新 main 上 [manifest.json](manifest.json) 的 `version`、`updated_at` 和 `changelog`。同版本的提交不触发升级提醒。新安装会取得当时的 main 快照。

[安装与升级](INSTALL.md) · [主动连接与授权](references/connection.md) · [自检标准](references/initialization.md) · [广告能力发现](references/capability-discovery.md) · [数据存储](references/storage.md)
