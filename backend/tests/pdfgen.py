"""Minimal PDF writer for tests: text lines and ruled tables, no dependencies.

Coordinates use a top-left origin (y grows downward) and are flipped for PDF.
"""
from __future__ import annotations

PAGE_W, PAGE_H = 612, 792


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class Page:
    def __init__(self):
        self.ops: list[str] = []

    def text(self, x: float, y: float, s: str, size: float = 11, bold: bool = False):
        font = "F2" if bold else "F1"
        self.ops.append(f"BT /{font} {size} Tf {x} {PAGE_H - y} Td ({_esc(s)}) Tj ET")
        return self

    def table(self, x: float, y: float, col_w: list[float], rows: list[list[str]], row_h: float = 20, size: float = 10):
        width = sum(col_w)
        for r in range(len(rows) + 1):
            yy = PAGE_H - (y + r * row_h)
            self.ops.append(f"{x} {yy} m {x + width} {yy} l S")
        cx = x
        for w in [0, *col_w]:
            cx += w
            self.ops.append(f"{cx} {PAGE_H - y} m {cx} {PAGE_H - (y + len(rows) * row_h)} l S")
        for r, row in enumerate(rows):
            cx = x
            for c, cell in enumerate(row):
                self.text(cx + 4, y + r * row_h + row_h * 0.7, cell, size=size, bold=(r == 0))
                cx += col_w[c]
        return self


def build_pdf(pages: list[Page]) -> bytes:
    objs: list[bytes] = []

    def add(body: str | bytes) -> int:
        objs.append(body.encode("latin-1") if isinstance(body, str) else body)
        return len(objs)

    catalog = add("")  # placeholder
    pages_id = add("")
    f1 = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    f2 = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
    kids = []
    for p in pages:
        stream = "\n".join(["0.5 w", *p.ops]).encode("latin-1")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        kids.append(
            add(
                f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
                f"/Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> >> /Contents {content} 0 R >>"
            )
        )
    objs[catalog - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
    objs[pages_id - 1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
