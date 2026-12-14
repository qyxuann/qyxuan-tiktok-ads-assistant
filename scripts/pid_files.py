"""Local table readers for pid_import. Never evaluate workbook formulas or coerce long IDs."""
import csv
import hashlib
import io
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
from capabilities import require


class ReaderUnavailable(ValueError):
    """Another reader may provide the same table through rows."""


class InvalidCell(str):
    """Preserve a row-level problem without exposing a formula or a rounded number."""


def cell(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict) and "error" in value:
        return InvalidCell("原始单元格无法核实，请检查公式、精度或错误值")
    if type(value) is int and 0 <= value < 10**15:
        return str(value)
    return InvalidCell("数值精度或类型不可靠，请使用原始文本")


def xlsx_cell(value):
    if value.data_type in ("f", "e"):
        return InvalidCell("公式或错误单元格，请提供原始值")
    if value.data_type == "n" and value.value is not None and value.number_format not in ("General", "0", "@"):
        return InvalidCell("带显示格式的数字，请核对原始文本")
    return cell(value.value)


def workbook(content, sheet, sample_from):
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ReaderUnavailable("直接读取 XLSX 的可选组件不可用，请由 Agent 另行读表并传入 rows") from exc
    try:
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
        try:
            sheets = [w.title for w in book.worksheets]
            if not sheet and len(sheets) != 1:
                require(sample_from, "请指定一个工作表并确认本次范围")
                return [], sheets
            sheet = sheet or sheets[0]
            require(sheet in sheets, "找不到指定的工作表")
            ws = book[sheet]
            ws.reset_dimensions()
            rows = []
            for n, row in enumerate(ws.iter_rows(), 1):
                if n >= sample_from:
                    rows.append((n, [xlsx_cell(v) for v in row]))
                if sample_from and len(rows) == 8:
                    break
            return rows, sheets
        finally:
            book.close()
    except (KeyError, BadZipFile, IndexError, TypeError, OSError, SyntaxError) as exc:
        raise ReaderUnavailable("当前方式无法解析工作簿，请由 Agent 换用可靠的读表方式") from exc


def delimited(content, suffix, options, sample_from):
    delimiter = options.get("delimiter", "," if suffix == ".csv" else "\t")
    require(delimiter in (",", ";", "\t", "|"), "请核对文件分隔符")
    encoding = options.get("encoding", "utf-16" if content.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    require(encoding in ("utf-8-sig", "utf-8", "utf-16", "gb18030"), "不支持的文本编码")
    try:
        reader = csv.reader(io.StringIO(content.decode(encoding), newline=""), delimiter=delimiter, strict=True)
        rows, start = [], 1
        for row in reader:
            if start >= sample_from:
                rows.append((start, [cell(v) for v in row]))
            start = reader.line_num + 1
            if sample_from and len(rows) == 8:
                break
        return rows
    except (csv.Error, UnicodeError) as exc:
        raise ValueError("无法准确读取文本，请核对编码、引号和分隔符") from exc


def read_table(file, options, sample_from=0):
    """Rows are indexed by original line number, including header and blank rows."""
    if file is None:
        values = options.get("rows")
        require(isinstance(values, list) and values and all(isinstance(r, list) for r in values),
                "请提供原文件或宿主读取的二维行数组")
        require(not {"delimiter", "encoding"}.intersection(options), "行数组无需指定文件编码或分隔符")
        sheet = options.get("sheet")
        if "sheet" in options:
            require(isinstance(sheet, str) and sheet.strip(), "工作表名无效")
        indexed = enumerate(values, 1)
        rows = [(i, [cell(v) for v in row]) for i, row in indexed
                if not sample_from or sample_from <= i < sample_from + 8]
        return rows, [sheet] if sheet else [], None
    require("rows" not in options, "原文件与行数组不能同时提供")
    file = Path(file)
    suffix = file.suffix.lower()
    if suffix not in (".csv", ".tsv", ".txt", ".xlsx"):
        raise ReaderUnavailable("当前脚本无法直接读取该格式，请由 Agent 另行读表并传入 rows")
    require(file.is_file(), "找不到输入文件")
    content = file.read_bytes()
    if suffix == ".xlsx":
        require(not {"delimiter", "encoding"}.intersection(options), "工作簿不需要分隔符或编码")
        rows, sheets = workbook(content, options.get("sheet"), sample_from)
    else:
        require("sheet" not in options, "文本表格没有工作表")
        rows, sheets = delimited(content, suffix, options, sample_from), []
    return rows, sheets, [suffix, hashlib.sha256(content).hexdigest()]
