"""scikit-learn 1.10 replaced LogisticRegression's C by alpha = 1 / C, and 1.14 removes C.

A call that still passes C works with a warning until then and stops the live next-rate shadow after.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def calls_with_c(source: str) -> list[int]:
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", getattr(node.func, "attr", "")) == "LogisticRegression"
        and any(k.arg == "C" for k in node.keywords)
    ]


def test_no_logistic_regression_is_given_c() -> None:
    files = [p for d in ("ml", "scripts") for p in (ROOT / d).rglob("*.py")]
    assert any("LogisticRegression(" in p.read_text(encoding="utf-8") for p in files)
    found = {
        str(p.relative_to(ROOT)): lines
        for p in files
        if (lines := calls_with_c(p.read_text(encoding="utf-8")))
    }
    assert found == {}


@pytest.mark.parametrize("call", ["LogisticRegression(C=1.0)", "lm.LogisticRegression(C=c, tol=1)"])
def test_the_check_sees_a_c(call: str) -> None:
    assert calls_with_c(call) == [1]
    assert calls_with_c(call.replace("C=", "alpha=")) == []
