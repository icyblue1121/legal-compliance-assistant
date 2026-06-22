"""文件解析：PDF / DOCX / XLSX → 纯文本"""
import io
from pathlib import Path


def parse_file(file_path: str) -> str:
    path = Path(file_path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _parse_pdf(file_path)
    elif suffix in (".docx", ".doc"):
        return _parse_docx(file_path)
    elif suffix in (".xlsx", ".xls"):
        return _parse_xlsx(file_path)
    elif suffix in (".md", ".txt"):
        return _parse_text(file_path)
    else:
        raise ValueError(f"不支持的文件类型: {suffix}")


def _parse_pdf(path: str) -> str:
    import fitz  # pymupdf
    doc = fitz.open(path)
    texts = []
    for page in doc:
        texts.append(page.get_text())
    doc.close()
    return "\n".join(texts)


def _parse_docx(path: str) -> str:
    from docx import Document
    doc = Document(path)
    parts = []
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells)
            if row_text.strip():
                parts.append(row_text)
    return "\n".join(parts)


def _parse_xlsx(path: str) -> str:
    import pandas as pd
    parts = []
    xl = pd.ExcelFile(path)
    for sheet_name in xl.sheet_names:
        df = xl.parse(sheet_name).fillna("")
        parts.append(f"【工作表：{sheet_name}】")
        for _, row in df.iterrows():
            row_text = " | ".join(str(v) for v in row.values if str(v).strip())
            if row_text.strip():
                parts.append(row_text)
    return "\n".join(parts)


def _parse_text(path: str) -> str:
    data = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")
