from rag.answer import NOT_FOUND_MESSAGE, _renumber

from .conftest import ask, upload
from .pdfgen import Page, build_pdf

PRICES = "sku,product,price_eur,stock\nA-100,Blue widget,9.99,120\nB-200,Red gadget,24.50,8\nC-300,Green gizmo,3.75,0\n"


def test_answer_has_verifiable_citations(alice):
    upload(alice, "handbook.md", "# Leave\n\nEmployees receive 25 days of annual leave per year.\n")
    r = ask(alice, "How many days of annual leave do employees receive?")
    assert r.status_code == 201
    msg = r.json()["assistant_message"]
    assert msg["grounded"] and "[1]" in msg["content"]
    c = msg["citations"][0]
    assert c["number"] == 1 and c["document_title"] == "handbook" and c["version_no"] == 1
    assert "25 days" in c["content"] and c["section"] == "Leave"


def test_unanswerable_question_says_so(alice):
    upload(alice, "handbook.md", "# Leave\n\nEmployees receive 25 days of annual leave per year.\n")
    msg = ask(alice, "Who won the 1998 football world cup final?").json()["assistant_message"]
    assert msg["content"] == NOT_FOUND_MESSAGE and not msg["grounded"] and msg["citations"] == []


def test_no_documents_says_so(alice):
    msg = ask(alice, "What is our refund policy?").json()["assistant_message"]
    assert msg["content"] == NOT_FOUND_MESSAGE


def test_empty_question_rejected(alice):
    assert ask(alice, "   ").status_code == 400


def test_table_lookup_csv(alice):
    upload(alice, "prices.csv", PRICES)
    msg = ask(alice, "What is the price of the Red gadget B-200?").json()["assistant_message"]
    assert msg["grounded"]
    src = msg["citations"][0]
    assert src["kind"] == "table"
    assert src["content"].startswith("Table: prices.csv")
    assert "| sku | product | price_eur | stock |" in src["content"]
    assert "| B-200 | Red gadget | 24.50 | 8 |" in src["content"]


def test_table_lookup_pdf_page_number(alice):
    p1 = Page().text(72, 60, "Intro", size=20).text(72, 100, "This report covers regional sales.")
    p2 = Page().text(72, 60, "Regional sales", size=20)
    p2.table(72, 100, [150, 150], [["Region", "Sales units"], ["North", "1200"], ["South", "870"]])
    upload(alice, "sales.pdf", build_pdf([p1, p2]))
    msg = ask(alice, "How many sales units in the South region?").json()["assistant_message"]
    src = msg["citations"][0]
    assert src["page_start"] == 2 and "| South | 870 |" in src["content"] and "| Region | Sales units |" in src["content"]


def test_document_filter(alice):
    a = upload(alice, "a.md", "# A\n\nThe office opens at 9am.\n").json()["document"]
    b = upload(alice, "b.md", "# B\n\nThe office opens at 10am on Fridays.\n").json()["document"]
    msg = ask(alice, "When does the office open?", document_ids=[b["id"]]).json()["assistant_message"]
    assert {c["document_id"] for c in msg["citations"]} == {b["id"]}
    assert a["id"] != b["id"]


def test_thread_history_and_title(alice):
    upload(alice, "handbook.md", "# Leave\n\nEmployees receive 25 days of annual leave per year.\n")
    tid = alice.post("/api/threads").json()["id"]
    ask(alice, "How many days of annual leave?", thread_id=tid)
    t = alice.get(f"/api/threads/{tid}").json()
    assert t["title"].startswith("How many days") and len(t["messages"]) == 2
    assert alice.delete(f"/api/threads/{tid}").status_code == 204
    assert alice.get(f"/api/threads/{tid}").status_code == 404


def test_renumber_citations():
    text, order = _renumber("A [3]. B [1][3]. C [9]. D [2, 3].", 3)
    assert order == [3, 1, 2]
    assert text == "A [1]. B [2][1]. C . D [3][1]."


def test_renumber_accepts_lenticular_citations():
    text, order = _renumber("Name【2】【1†L1-L3】. Skills［2］.", 2)
    assert order == [2, 1]
    assert text == "Name[1][2]. Skills[1]."


def test_provider_failures_return_502(alice, monkeypatch):
    from rag import answer, retrieval
    from rag.embeddings import EmbeddingError
    from rag.llm import LLMError

    upload(alice, "handbook.md", "# Leave\n\nEmployees receive 25 days of annual leave per year.\n")

    def broken_embedder():
        raise EmbeddingError("model blocked")

    monkeypatch.setattr(retrieval, "get_embedder", broken_embedder)
    r = ask(alice, "How many days of annual leave?")
    assert r.status_code == 502 and "model blocked" in r.json()["error"]
    monkeypatch.undo()

    class BrokenLLM:
        def complete(self, *a):
            raise LLMError("rate limited")

    monkeypatch.setattr(answer, "get_llm", lambda: BrokenLLM())
    r = ask(alice, "How many days of annual leave?")
    assert r.status_code == 502 and "rate limited" in r.json()["error"]
