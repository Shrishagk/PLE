"""Member 4 tests: deliverables + numeric checks against a fake task container.
No model, no network, no bash: works on Windows, Linux and macOS."""
from __future__ import annotations

import asyncio
import io
import os
import re
import shutil
import tempfile
import unittest

import openpyxl

from harness.types import Deliverable, OutputContract
from harness.verify import deliverables, numeric

WORK = "/work"  # the fake container's working directory (a virtual path)


class FakeState:
    def __init__(self, paths):
        self.contract = OutputContract(deliverables=[Deliverable(path=p) for p in paths])


class FakeSession:
    """Plays the task container: virtual /work maps to a local temp folder."""

    def __init__(self, root):
        self.root, self.workdir = root, WORK

    def _local(self, path):
        assert path.startswith(WORK), path
        return os.path.join(self.root, *path[len(WORK):].strip("/").split("/"))

    async def exec(self, command, timeout_sec=120):
        # only the command deliverables.file_size sends:  [ -f 'P' ] && stat -c %s 'P'
        m = re.match(r"^\[ -f '(.*)' \] && stat -c %s '.*'$", command)
        assert m, f"unexpected command: {command}"
        p = self._local(m.group(1))
        if os.path.isfile(p):
            return {"exit_code": 0, "output": f"{os.path.getsize(p)}\n"}
        return {"exit_code": 1, "output": ""}

    async def read_file(self, path):
        return open(self._local(path), "rb").read()


def run(coro):
    return asyncio.run(coro)


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.s = FakeSession(self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def w(self, name, data=b"x"):
        p = os.path.join(self.root, *name.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(data if isinstance(data, bytes) else data.encode())

    def test_missing_and_empty(self):
        self.w("empty.txt", b"")
        r = run(deliverables.run(self.s, FakeState(["gone.xlsx", "empty.txt"])))
        self.assertFalse(r.ok)
        self.assertIn("missing deliverable: gone.xlsx", r.defects)
        self.assertIn("empty deliverable: empty.txt", r.defects)

    def test_good_and_absolute_path(self):
        self.w("out/notes.txt", "hello")
        r = run(deliverables.run(self.s, FakeState(["/work/out/notes.txt"])))
        self.assertTrue(r.ok, r.defects)

    def test_broken_xlsx(self):
        self.w("r.xlsx", "not excel")
        r = run(deliverables.run(self.s, FakeState(["r.xlsx"])))
        self.assertFalse(r.ok)
        self.assertTrue(any("cannot open r.xlsx" in d for d in r.defects))

    def test_no_contract_files_passes(self):
        self.assertTrue(run(deliverables.run(self.s, FakeState([]))).ok)

    def test_numeric_mixed_units(self):
        self.w("memo.md", "Bearing 150 kPa versus 30 psf")
        r = run(numeric.run(self.s, FakeState(["memo.md"])))
        self.assertFalse(r.ok)
        self.assertTrue(any("mixes" in d for d in r.defects))

    def test_numeric_xlsx_error_cells(self):
        wb = openpyxl.Workbook()
        wb.active["A1"], wb.active["A2"] = "#REF!", 5
        buf = io.BytesIO()
        wb.save(buf)
        self.w("calc.xlsx", buf.getvalue())
        r = run(numeric.run(self.s, FakeState(["calc.xlsx"])))
        self.assertFalse(r.ok)

    def test_numeric_clean(self):
        self.w("memo.md", "Bearing 150 kPa, width 2500 mm")
        self.assertTrue(run(numeric.run(self.s, FakeState(["memo.md"]))).ok)

    def test_limit_and_recompute_helpers(self):
        self.assertTrue(numeric.check_limit("settlement_mm", 31.0, 25))
        self.assertEqual(numeric.check_limit("settlement_mm", 20.0, 25), [])
        self.assertEqual(numeric.check_recomputed("a", 12.5, 12.6), [])
        self.assertTrue(numeric.check_recomputed("a", 12.5, 15.0))


if __name__ == "__main__":
    unittest.main()
