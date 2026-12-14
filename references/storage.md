# 运行数据存储约定

## 定位与复用

用户指定位置时按其要求和当前权限使用。否则由 Agent 选择当前用户私有、获准读写、跨会话能稳定找回的存储。已有记录沿用原位置。首次保存采用宿主可重复解析的定位方式。键值存储使用相同的层级作为键前缀。

仅支持会话存储或持久化失败时，在本次会话保留结果，说明保存情况和下次需重新验证的范围。自检成功与保存成功分别判断。

## 目录

以下路径相对于用户私有存储根目录，按实际产生的数据创建。

```text
qyxuan-tiktok-ads-assistant/
├── manifest.json
├── installations/<agent-profile>/<installation-id>/
│   ├── release.json
│   ├── updates.json
│   ├── update.lock
│   └── backups/<backup-id>/
├── connections/<agent-profile>/<connection-key>/
│   ├── initialization.json
│   └── update.lock
├── advertisers/<advertiser-id>/
│   ├── runs/<run-id>.json
│   └── checks/<check-id>.json
└── shops/<shop-id>/
    ├── products/pid-tags.json
    └── advertisers/<advertiser-id>/
        ├── runs/<run-id>.json
        └── checks/<check-id>.json
```

## 连接记录

`agent-profile` 区分客户端、配置和工作区。`connection-key` 使用宿主中跨会话稳定、能区分授权身份的非敏感标识。只用目录安全的短标识。展示名、服务别名或自行猜测的 `tt4b` 不能区分连接时，仅保留本会话结果。只核验 Skill 不创建连接目录。

按[能力记录格式](capability-records.md)保存最小证据。连接内的 update.lock 用于串行更新初始化记录。旧版已有的其他字段保留，尚无映射的能力视为未验证。仅保存必要的授权状态和时间。禁止保存登录链接、回调地址、授权码、令牌、Cookie、个人资料、账户名单、原始工具结果或完整命令行。本次用户许可和待执行动作仅对本次请求有效。

## 版本记录的边界

安装脚本的 STATE 指向 `installations/<agent-profile>/<installation-id>/`，同一安装路径使用固定、可重复找到的实例标识。用户私有根目录下的 manifest.json 使用 `name` 和整数 `data_schema_version`（初始为 1），只描述用户数据结构。程序目录的 [manifest.json](../manifest.json) 记录程序版本和兼容的数据结构版本。升级和回滚仅操作该安装实例及其程序目录。已有用户数据结构与目标版本不兼容时，先确定迁移方案。

## 选择记录位置

| 数据 | 归属与更新方式 |
|---|---|
| 初始化 | 首次持久化时写入 manifest.json，记录 Skill 名称和存储结构版本。按 Agent 配置及连接写入 initialization.json，更新本次验证范围并保留其他范围的记录。 |
| 能力映射 | 在同一份 initialization.json 的 `ads_access` 下维护，只更新已核验的能力及其范围。按[能力记录格式](capability-records.md)读写。 |
| Skill 版本 | 按 Agent 配置和安装路径区分实例。release.json 记录部署版本、来源、完整 commit_sha、内容摘要、部署时间及备份指针。宿主加载验收见独立自检结果。 |
| 更新检查 | updates.json 记录当地检查日期、本地版本、可用版本、提交号和用户跳过的版本。update.lock 用于串行化本实例的操作。 |
| 程序备份 | backups 下按备份 ID 保存原 Skill 文件与原 release.json。回滚前核对内容摘要。 |
| 账户级任务 | 以广告账户为查询或操作对象时，使用根目录下的 advertisers 分支。即使已知关联店铺，账户级记录仍归账户。 |
| 店铺和账户联合任务 | 同时以店铺和广告账户为范围时，使用 shops 下对应的 advertisers 分支。每份记录只存一处。 |
| PID 标签 | 按店铺和 PID 维护 products/pid-tags.json，记录标签、来源和更新时间。 |

账户、店铺、PID 等平台 ID 使用字符串。一个业务模块可以处理不同范围的任务，记录归属由本次实际范围决定。

- 业务检查在 checks 下按 check-id 保存检查范围、检查类型、时间及发现。
- 执行操作在 runs 下按 run-id 保存操作范围、执行结果及回查结果。中断续跑沿用原 run-id。由检查引发的操作引用相应的 check-id。
- 跨账户或跨店铺的同一批任务，在各自范围下保存各自的结果，共用本批的 run-id 或 check-id。
