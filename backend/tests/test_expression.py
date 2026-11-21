"""표현식(파생) 태그 테스트 — 미니 파서 + API 통합.

실행: cd backend && . .venv/bin/activate && python -m unittest tests.test_expression -v
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("FIELDMON_DATA_DIR", tempfile.mkdtemp(prefix="fieldmon-expr-test-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import expression as expr_mod  # noqa: E402
from app.main import app  # noqa: E402


class TestParser(unittest.TestCase):
    def test_basic_arithmetic(self):
        ast = expr_mod.parse("1 + 2 * 3")
        self.assertEqual(expr_mod.eval_ast(ast, lambda n: 0.0), 7.0)

    def test_parentheses_and_unary(self):
        ast = expr_mod.parse("-(3 + 4) * 2")
        self.assertEqual(expr_mod.eval_ast(ast, lambda n: 0.0), -14.0)

    def test_comparison_and_if(self):
        ast = expr_mod.parse("if({온도} > 80, 1, 0)")
        self.assertEqual(expr_mod.eval_ast(ast, lambda n: 90.0), 1.0)
        self.assertEqual(expr_mod.eval_ast(ast, lambda n: 10.0), 0.0)

    def test_functions(self):
        for src, expect in [("abs(0 - 5)", 5.0), ("sqrt(16)", 4.0), ("floor(3.7)", 3.0),
                            ("ceil(3.2)", 4.0), ("round(3.5)", 4.0), ("pow(2, 10)", 1024.0),
                            ("clamp(15, 0, 10)", 10.0), ("min(3, 1, 2)", 1.0),
                            ("max(3, 1, 2)", 3.0), ("avg(1, 2, 3, 4)", 2.5),
                            ("mod(10, 3)", None)]:
            if expect is None:
                continue
            self.assertEqual(expr_mod.eval_ast(expr_mod.parse(src), lambda n: 0.0), expect, src)

    def test_mod_operator(self):
        self.assertEqual(expr_mod.eval_ast(expr_mod.parse("10 % 3"), lambda n: 0.0), 1.0)

    def test_tag_reference_with_korean_and_space(self):
        ast = expr_mod.parse("{펌프A 베어링 온도} * 2")
        self.assertEqual(expr_mod.eval_ast(ast, lambda n: 21.5 if n == "펌프A 베어링 온도" else 0), 43.0)

    def test_div_by_zero_is_inf_not_exception(self):
        import math
        v = expr_mod.eval_ast(expr_mod.parse("1 / 0"), lambda n: 0.0)
        self.assertTrue(math.isinf(v))

    def test_syntax_error(self):
        with self.assertRaises(expr_mod.ExprError):
            expr_mod.parse("1 +")

    def test_unknown_name_rejected(self):
        with self.assertRaises(expr_mod.ExprError):
            expr_mod.parse("foo + 1")

    def test_length_limit(self):
        with self.assertRaises(expr_mod.ExprError):
            expr_mod.parse("1+" * 400 + "1")


class TestExpressionTagsApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()
        cls.client.post("/api/serial/simulator", json={"enabled": False})

    @classmethod
    def tearDownClass(cls):
        cls.client.post("/api/db/load-dataset", json={"name": "factory", "confirm": True})
        cls.client.__exit__(None, None, None)

    def _make_manual(self, name, value=None):
        r = self.client.post("/api/tags", json={"name": name, "source": "manual", "kind": "analog"})
        self.assertEqual(r.status_code, 200, r.text)
        tid = r.json()["id"]
        if value is not None:
            r = self.client.post(f"/api/tags/{tid}/value", json={"value": value})
            self.assertEqual(r.status_code, 200, r.text)
        return tid

    def test_expression_tag_evaluates_on_manual_update(self):
        src = self._make_manual("expr 입력 A", 21.0)
        r = self.client.post("/api/tags", json={
            "name": "expr 두배", "source": "expression",
            "expression": "{expr 입력 A} * 2", "kind": "analog",
        })
        self.assertEqual(r.status_code, 200, r.text)
        eid = r.json()["id"]
        self.assertEqual(r.json()["source"], "expression")
        self.assertEqual(r.json()["expression"], "{expr 입력 A} * 2")

        # 매뉴얼 입력이 표현식을 다시 계산시켜야 한다
        self.client.post(f"/api/tags/{src}/value", json={"value": 30.0})
        tags = {t["name"]: t for t in self.client.get("/api/tags").json()["tags"]}
        self.assertEqual(tags["expr 두배"]["value"], 60.0)
        self.assertEqual(tags["expr 두배"]["quality"], "good")
        self.assertIsNone(tags["expr 두배"]["expression_error"])

    def test_expression_divide_by_zero_marks_bad(self):
        self._make_manual("expr 영입력", 0.0)
        r = self.client.post("/api/tags", json={
            "name": "expr 나누기", "source": "expression",
            "expression": "100 / {expr 영입력}", "kind": "analog",
        })
        self.assertEqual(r.status_code, 200, r.text)
        tags = {t["name"]: t for t in self.client.get("/api/tags").json()["tags"]}
        self.assertEqual(tags["expr 나누기"]["quality"], "bad")

    def test_expression_syntax_error_rejected(self):
        r = self.client.post("/api/tags", json={
            "name": "expr 문법오류", "source": "expression", "expression": "{expr 입력 A} +",
        })
        self.assertEqual(r.status_code, 400)

    def test_unknown_reference_rejected(self):
        r = self.client.post("/api/tags", json={
            "name": "expr 미참조", "source": "expression", "expression": "{없는태그XYZ} + 1",
        })
        self.assertEqual(r.status_code, 400)

    def test_cycle_rejected(self):
        # A → B → A 순환은 저장 단계에서 거부되어야 한다
        r = self.client.post("/api/tags", json={
            "name": "expr 순환A", "source": "expression", "expression": "1",
        })
        self.assertEqual(r.status_code, 200, r.text)
        a_id = r.json()["id"]
        r = self.client.post("/api/tags", json={
            "name": "expr 순환B", "source": "expression",
            "expression": "{expr 순환A} + 1",
        })
        self.assertEqual(r.status_code, 200, r.text)
        # A 를 B 참조로 바꾸면 A↔B 순환 → 400
        r = self.client.patch(f"/api/tags/{a_id}", json={"expression": "{expr 순환B} + 1"})
        self.assertEqual(r.status_code, 400)
        # 자기 참조도 400
        r = self.client.patch(f"/api/tags/{a_id}", json={"expression": "{expr 순환A} + 1"})
        self.assertEqual(r.status_code, 400)

    def test_expression_history_recorded(self):
        src = self._make_manual("expr 이력입력", 2.0)
        r = self.client.post("/api/tags", json={
            "name": "expr 이력", "source": "expression",
            "expression": "{expr 이력입력} * 10",
        })
        self.assertEqual(r.status_code, 200, r.text)
        eid = r.json()["id"]
        self.client.post(f"/api/tags/{src}/value", json={"value": 7.0})
        h = self.client.get(f"/api/tags/{eid}/history").json()
        self.assertTrue(any(p["value"] == 70.0 for p in h["points"]))

    def test_expression_alarm_threshold_applies(self):
        self._make_manual("expr 경보입력", 5.0)
        r = self.client.post("/api/tags", json={
            "name": "expr 경보", "source": "expression",
            "expression": "{expr 경보입력} * 20", "alarm_high": 90, "warn_high": 50,
        })
        self.assertEqual(r.status_code, 200, r.text)
        # 5*20 = 100 ≥ alarm_high → alarm
        tags = {t["name"]: t for t in self.client.get("/api/tags").json()["tags"]}
        self.assertEqual(tags["expr 경보"]["alarm"], "alarm")


if __name__ == "__main__":
    unittest.main()
