# 可选批量脚本

按[导入流程](pid-import.md)确定范围并读取表格。若使用 [pid_import.py](../scripts/pid_import.py) 做校验和保存，使用 Python 3.9+，Windows 可用 `py -3 -B`。由 Agent 提供 UTF-8 JSON 标准输入，复用当前连接的[私有目录](storage.md)。

- **已有表格数据**。传 `rows` 二维数组，可附原工作表名 `sheet`。保留原行列和空行占位，长 PID 用字符串。已知公式或错误单元格可用 `{"error":"unverified"}` 占位，使涉及该值的行进入异常清单。不要将其替换为空值。保存时重新核对并传入整份数据。
- **按需直接读文件**。在下列命令后加 `--file "FILE"`，不传 `rows`。若返回 `reader_unavailable`，Agent 改用可用方式读取，去掉 `--file` 后以 `rows` 继续。切换读取方式后先重新预览，不能沿用另一种输入的确认版本。

| 命令 | 用途 |
|---|---|
| `python3 -B scripts/pid_import.py inspect` | 可选。输入 `rows` 或直读文件时输入 `{}`，查看工作表和前 8 行。多工作表时指定 `sheet`，需要查看后续行时用 `sample_from` 指定样本起始行 |
| `python3 -B scripts/pid_import.py preview --state "CONNECTION_DIR"` | 输入本次解析参数。仅读取，输出 `summary`、逐店 `changes`、`issues` 和本次 `revision` |
| `python3 -B scripts/pid_import.py apply --state "CONNECTION_DIR" --confirm "REVISION"` | 用户确认后用相同输入和预览返回的版本。仅当用户确认跳过异常时追加 `--accept-valid`。文件或预览结果有变化时拒绝旧版本 |

以下是 Agent 已读出一张表后传给预览的虚构示例，工作表名和行数据也参与版本校验。

```json
{
  "sheet": "清单",
  "rows": [
    ["店铺", "PID", "中文名", "分类", "标签"],
    ["甲店", "9007199254740993001", "折叠桌", "露营", "便携、折叠"],
    ["乙店", "9007199254740993002", "", "庭院", "遮阳"]
  ],
  "first_row": 2,
  "columns": {"store": 1, "pid": 2, "name_zh": 3, "tags": [4, 5]},
  "stores": {"甲店": "501", "乙店": "502"},
  "tag_separator": "、"
}
```

- 表头和列号从 1 开始。`first_row` 为第一条数据的原始行号，`last_row` 可选。`header_row` 默认前一行，无表头填 0。CSV 引号内跨行时按记录起始行标注。多表逐表选择，不隐含合并。选中行范围包括隐藏行，如只需可见部分，用宿主按原行号筛选，其他行保留空行占位。
- `columns` 只映射涉及的列。标签列可为单列或多列。只有已明确单元格内分隔符时才设置 `tag_separator`。单店无表头 PID 清单加统一标签可传 `{"first_row":1,"columns":{"pid":1},"store_id":"501","tags":["清仓品"]}`。
- 按中文名跨店处理可传 `{"first_row":2,"columns":{"name_zh":1,"tags":2},"store_ids":["501","502"]}`。有店铺列则用 `stores` 将原文映射到明确的店铺 ID，中文名模式允许映射到明确的 ID 列表。每个 PID 行只能对应一个店铺。`all_matches:true` 表示本批所有同名匹配都展开，`replace_names:true` 表示本批允许覆盖已有中文名。只在用户明确要求相应范围时使用，重新预览。手工移除过的标签需要明确恢复时单独按[商品纠正流程](pid-tags.md)处理。
- CSV 默认逗号，TSV 和 TXT 默认制表符。可用 `delimiter` 指定逗号、制表符、分号或竖线。默认 UTF-8，支持带 BOM 的 UTF-16，必要时指定 `encoding` 为 `gb18030`。[文件读取脚本](../scripts/pid_files.py)以只读方式调用已有的 openpyxl 解析 XLSX，仅此可选入口需要该库。
- `input_rows` 等于全部有效的 `ready_rows`、部分匹配的 `partial_rows`、整行未处理的 `blocked_rows` 之和。`unique_products` 包含有明确 PID 的冲突项，实际待写入数量看 `changed_products`，逐店统计看 `by_store`。异常按原行号回看，`store_input`、`pid_input` 只表示原始输入，不代表已核实身份。`storage=saved` 才表示变动已回查，`unchanged` 无变更，`incomplete` 检查 `saved_stores`、`unverified_store`、`pending_stores`。
