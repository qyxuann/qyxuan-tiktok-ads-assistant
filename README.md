# TikTok 广告助手

把下面这句话发给支持 Skill 安装、能读取本仓库的 Agent。

> 请按 https://github.com/qyxuann/qyxuan-tiktok-ads-assistant/blob/main/INSTALL.md 安装 TikTok 广告助手，优先复用已有的 TikTok for Business 广告连接。确认缺少连接时允许自动配置 TT4B MCP。请验证助手加载，实际只读查询授权广告账户，告诉我接入方式、去重账户数和自检结果。

需要登录时按官方页面提示完成授权。若客户端需要重载，请在新会话中说“复验 TikTok 广告助手加载和授权广告账户读取，保留原有连接”。

## 更新

说“检查更新”可随时查看新版本，日常使用当天首次检查。说“升级到最新版”授权自动备份和升级，说“回滚到上一版”恢复本地备份。

维护者在功能验证后更新 main 上 [manifest.json](manifest.json) 的 `version`、`updated_at` 和 `changelog`。同版本的提交不触发升级提醒。新安装会取得当时的 main 快照，建议在独立分支开发，合并时同步更新版本号。

[安装与升级](INSTALL.md) · [自检标准](references/initialization.md) · [广告能力发现](references/capability-discovery.md) · [数据存储](references/storage.md)
