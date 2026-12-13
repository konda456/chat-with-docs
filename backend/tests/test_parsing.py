from ingestion.blocks import TableBlock, TextBlock
from ingestion.chunker import TABLE_TARGET, chunk_blocks
from ingestion.parsers import parse_csv, parse_markdown, parse_pdf

from .pdfgen import Page, build_pdf

MD = """# Handbook

Intro paragraph.

## Leave policy

Employees get 25 days of annual leave.

| Grade | Days | Carry over |
|-------|------|-----------|
| A     | 25   | 5         |
| B     | 28   | 10        |

## Expenses

Meals are capped at 40 EUR per day.
"""


def test_markdown_sections_and_tables():
    blocks = parse_markdown(MD)
    tables = [b for b in blocks if isinstance(b, TableBlock)]
    assert len(tables) == 1
    t = tables[0]
    assert t.header == ["Grade", "Days", "Carry over"]
    assert t.rows[1] == ["B", "28", "10"]
    assert t.section == "Handbook > Leave policy"
    texts = [b for b in blocks if isinstance(b, TextBlock)]
    assert texts[-1].section == "Handbook > Expenses"


def test_csv_becomes_one_table():
    blocks = parse_csv("sku;name;price\nA-1;Widget;9.99\nB-2;Gadget;19.50\n", caption="prices.csv")
    assert len(blocks) == 1 and blocks[0].header == ["sku", "name", "price"]
    assert blocks[0].rows[1] == ["B-2", "Gadget", "19.50"]


def test_large_table_chunks_repeat_header():
    rows = [[f"row{i}", str(i * 3), "x" * 40] for i in range(200)]
    chunks = chunk_blocks([TableBlock(["Name", "Value", "Note"], rows, 3, 4, "Data", caption="Big table")])
    assert len(chunks) > 3
    for c in chunks:
        assert c.kind == "table"
        assert "| Name | Value | Note |" in c.content
        assert c.content.startswith("Table: Big table (pages 3-4) - rows ")
        assert len(c.content) < TABLE_TARGET + 200
    # every row lands in exactly one chunk
    joined = "\n".join(c.content for c in chunks)
    assert all(joined.count(f"| row{i} |") == 1 for i in range(200))


def test_text_chunks_respect_sections_and_size():
    blocks = [TextBlock("Sentence about apples. " * 40, 1, "A"), TextBlock("Pears are green. " * 10, 2, "B")]
    chunks = chunk_blocks(blocks)
    assert {c.section for c in chunks} == {"A", "B"}
    assert all(len(c.content) <= 2200 for c in chunks)
    assert not any("apples" in c.content and "Pears" in c.content for c in chunks)


def test_pdf_table_keeps_rows_columns_and_pages(tmp_path):
    p1 = Page().text(72, 60, "Annual Report", size=20).text(72, 100, "Revenue grew in every quarter of the year.")
    p1.table(72, 140, [120, 120, 120], [["Quarter", "Revenue ($M)", "Margin"], ["Q1", "3.1", "12%"], ["Q2", "3.8", "14%"]])
    p2 = Page().table(72, 60, [120, 120, 120], [["Q3", "4.2", "15%"], ["Q4", "4.9", "17%"]])
    p2.text(72, 200, "Outlook", size=20).text(72, 240, "We expect further growth next year.")
    path = tmp_path / "report.pdf"
    path.write_bytes(build_pdf([p1, p2]))

    blocks, pages = parse_pdf(path)
    assert pages == 2
    tables = [b for b in blocks if isinstance(b, TableBlock)]
    assert len(tables) == 1, "table continued on page 2 should be merged"
    t = tables[0]
    assert t.header == ["Quarter", "Revenue ($M)", "Margin"]
    assert t.rows == [["Q1", "3.1", "12%"], ["Q2", "3.8", "14%"], ["Q3", "4.2", "15%"], ["Q4", "4.9", "17%"]]
    assert (t.page_start, t.page_end) == (1, 2)
    assert t.section == "Annual Report"
    outlook = [b for b in blocks if isinstance(b, TextBlock) and "further growth" in b.text][0]
    assert outlook.page == 2 and outlook.section == "Outlook"
