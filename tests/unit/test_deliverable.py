from ple_agent.verify.deliverables import check_deliverables

def test_missing_file(tmp_path):
    r = check_deliverables(["memo.docx"], tmp_path)
    assert r["ok"] is False
    assert "missing deliverable: memo.docx" in r["defects"]


def test_empty_file(tmp_path):
    (tmp_path / "notes.txt").write_text("")
    r = check_deliverables(["notes.txt"], tmp_path)
    assert r["ok"] is False


def test_good_file(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")
    r = check_deliverables(["notes.txt"], tmp_path)
    assert r == {"ok": True, "defects": []}


def test_broken_xlsx(tmp_path):
    (tmp_path / "r.xlsx").write_text("not really excel")
    r = check_deliverables(["r.xlsx"], tmp_path)
    assert r["ok"] is False