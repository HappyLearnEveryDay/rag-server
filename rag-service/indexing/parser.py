"""
文档解析模块：将 docx/xlsx 文件解析为纯文本。
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def parse_docx(path: str) -> str:
    """解析 docx 文件，提取段落和表格文本。"""
    from docx import Document

    doc = Document(path)
    parts: list[str] = []

    for element in doc.element.body:
        tag = element.tag.split("}")[-1]  # 去除命名空间

        if tag == "p":
            # 段落
            text = element.text.strip() if element.text else ""
            # 遍历子 run 拼接完整文本
            if not text:
                runs = element.findall(
                    ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
                )
                text = "".join(r.text or "" for r in runs).strip()
            if text:
                parts.append(text)

        elif tag == "tbl":
            # 表格：逐行提取单元格文本
            rows = element.findall(
                ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tr"
            )
            for row in rows:
                cells = row.findall(
                    ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tc"
                )
                cell_texts = []
                for cell in cells:
                    t_elements = cell.findall(
                        ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
                    )
                    cell_text = "".join(t.text or "" for t in t_elements).strip()
                    cell_texts.append(cell_text)
                row_text = " | ".join(cell_texts)
                if row_text.strip():
                    parts.append(row_text)

    return "\n\n".join(parts)


def parse_xlsx(path: str) -> str:
    """解析 xlsx 文件，将每行格式化为 '列名: 值' 文本。"""
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    parts: list[str] = []

    for sheet in wb.worksheets:
        rows = list(sheet.iter_rows(values_only=True))
        if not rows:
            continue

        # 第一行作为表头
        headers = [str(h) if h is not None else f"col_{i}" for i, h in enumerate(rows[0])]
        parts.append(f"[Sheet: {sheet.title}]")

        for row in rows[1:]:
            cells = []
            for header, value in zip(headers, row):
                if value is not None:
                    cells.append(f"{header}: {value}")
            if cells:
                parts.append(", ".join(cells))

    wb.close()
    return "\n\n".join(parts)


def parse_file(path: str) -> str:
    """根据文件扩展名分发到对应的解析器。"""
    ext = Path(path).suffix.lower()

    if ext == ".docx":
        return parse_docx(path)
    elif ext in (".xlsx", ".xls"):
        return parse_xlsx(path)
    else:
        logger.warning("Unsupported file type: %s, skipping %s", ext, path)
        return ""
