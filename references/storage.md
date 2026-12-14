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
│   ├── account-shops-gmv_max.json
│   ├── account-shops-tiktok_shop.json
│   ├── shops/<store-id>/products/pid-tags.json
│   └── update.lock
├── advertisers/<advertiser-id>/
│   ├── runs/<run-id>.json
│   └── checks/<check-id>.json
└── shops/<shop-id>/advertisers/<advertiser-id>/
    ├── runs/<run-id>.json
    └── checks/<check-id>.json
```

## 连接记录

`agent-profile` 区分客户端、配置和工作区。`connection-key` 使用宿主中跨会话稳定、能区分授权身份的非敏感标识。只用目录安全的短标识。展示名、服务别名或自行猜测的 `tt4b` 不能区分连接时，仅保留本会话结果。只核验 Skill 不创建连接目录。

按[能力记录格式](capability-records.md)保存最小证据。连接内的 update.lock 用于串行更新初始化记录和业务映射。旧版已有的其他字段保留，尚无映射的能力视为未验证。初始化记录只保存必要的授权状态、能力证据和时间，不保存账户名单。所有记录均禁止保存登录链接、回调地址、授权码、令牌、Cookie、个人资料、原始工具结果或完整命令行。本次用户许可和待执行动作仅对本次请求有效。

## 广告账户与店铺映射

在当前私有连接目录 `CONNECTION_DIR` 下，按[业务映射流程](account-shops.md)区分 GMV Max 主账户和可见性快照。文件含 `version: 1`、`agent_profile`、`connection_key`、`variant`、`entries`，键值存储遵循相同隔离规则。不得将业务数据写入 Skill 仓库。

- **GMV Max 主账户**使用 `account-shops-gmv_max.json` 内的 `primary_by_store`。以 `store_id` 为唯一键，值含 `advertiser_id`、`advertiser_name`、可用的店铺名称、编码、地区和 UTC 核验时间 `verified_at`。按需合并，核实换绑后原子替换该店的一条记录。原核验时间不代表绑定生效时间。可用标志、账户状态、权限、余额与消耗不作为本地长期结论。
- 完整查询且无冲突时仅同步已核对范围。缺页、超时保留旧值，发现换绑线索、冲突、失去权限或完整读取不再证实时保留原记录并设 `stale_reason`，复核通过才恢复。切换身份隔离，不能复用其他身份的记录。没有主账户索引的旧文件须重新核验，禁止从旧可见性快照猜测主账户。
- **完整可见性快照**仅在明确要求时写入相应文件的 `entries`，按广告账户 ID 保存 `account`、`stores`、`checked_at`。全批完整且无冲突才替换选中账户，包含确认后的空列表。普通店铺清单与 GMV Max 结果分文件存放。保留未选账户的原时间和内容。

### 命名习惯

Agent 的自由文字总结保存在同一连接的 `account-shops-gmv_max.json` 可选字段 `naming_summary`，与 `primary_by_store` 分开。只记录简短观察 `text`、依据摘要 `basis` 和更新时间 `updated_at`。依据来自当前连接及有效店铺和账户的 ID、原名。依据变化时停用旧总结，重新归纳。宿主使用键值存储时同样隔离身份并核对依据。总结不参与绑定判定或授权，旧文件缺少此字段时照常使用。

### GMV Max 店铺别名

在同一连接的 `account-shops-gmv_max.json` 中按店铺 ID 维护可选的 `store_aliases`。只保存[用户已采纳或自定义的别名](gmv-max-setup.md)、来源和更新时间，不写入 `initialization.json` 或其他广告产品。用户拒绝或未选择时不写入。旧文件没有该字段时直接沿用。拒绝推荐不等于删除已存别名。刷新时保留已确认的别名，不会因店铺更换主广告账户而转移到其他店铺。关系或别名发生变化时必须重新核对待保存的选择。

### 存储位置

由运行 Skill 的 Agent 解析当前使用者的本地私有存储位置。已有初始化记录时，复用同一工作区、同一授权身份的连接目录。首次实际查询核实关系后，按需创建映射文件。无法稳定定位私有存储或区分授权身份时，仅在当前会话复用并说明未持久化。

Skill 源码和分发包只携带映射规则与脚本，禁止附带真实映射或开发者的本机路径。开发测试仅使用虚构数据和隔离的临时目录。

## 商品资料

使用当前连接私有目录下的 `shops/<store-id>/products/pid-tags.json`。以店铺 ID 和 PID 定位，[商品中文名与标签](pid-tags.md)独立于广告账户。因此同一授权身份下店铺更换主账户后仍能复用。不同工作区或授权身份不共用文件，不自动导入来源不明的旧资料。

文件头含 `version: 1`、`agent_profile`、`connection_key` 和 `store_id`。`products` 以 PID 字符串为键，记录 `name_zh`、`name_source`、标签到来源的映射 `tags`、手工移除的 `excluded_tags` 和 UTC 时间 `updated_at`。来源为 `user` 或 `agent`。名称来源为空时可补全，用户明确清空则保留用户来源。写入复用连接锁，整批校验后原子替换并回读。禁止存储原始商品响应和对话全文。

[跨店反查](pid-tags.md#只读反查)只读取当前连接下的商品资料。直接从各店最新记录按需汇总，不另存全局名称表或标签表。没有 GMV Max 主账户映射的店铺也可以通过店铺 ID 查已保存的资料。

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
| PID 中文名与标签 | 在当前连接下按店铺和 PID 隔离，只维护商品资料，不修改广告账户映射。 |

账户、店铺、PID 等平台 ID 使用字符串。一个业务模块可以处理不同范围的任务，记录归属由本次实际范围决定。

- 业务检查在 checks 下按 check-id 保存检查范围、检查类型、时间及发现。
- 执行操作在 runs 下按 run-id 保存操作范围、执行结果及回查结果。中断续跑沿用原 run-id。由检查引发的操作引用相应的 check-id。
- 跨账户或跨店铺的同一批任务，在各自范围下保存各自的结果，共用本批的 run-id 或 check-id。
