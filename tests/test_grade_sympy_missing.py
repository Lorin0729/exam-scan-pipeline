# -*- coding: utf-8 -*-
"""TDD：缺少 sympy 时 grade 必须显式报错，不能静默降级。

历史问题：没有 sympy 时 _to_sympy 返回 None，same_answer 落到 return False，
于是 (x−2)(x+2) 与 (x+2)(x−2) 被静默判错，示例卷从 11/18 悄悄变成 9/18。
"""
import builtins
import json

import pytest

from exam_scan import grade as grade_mod


@pytest.fixture()
def sympy_unavailable(monkeypatch):
    """让任何 sympy 导入都失败，模拟未安装依赖的环境。"""
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "sympy" or name.startswith("sympy."):
            raise ImportError("No module named 'sympy'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    return monkeypatch


def test_same_answer_raises_explicit_error_without_sympy(sympy_unavailable):
    with pytest.raises(grade_mod.SympyMissingError) as excinfo:
        grade_mod.same_answer("(x−2)(x+2)", "(x+2)(x−2)")

    message = str(excinfo.value)
    assert "sympy" in message
    assert "pip install sympy" in message


def test_grade_raises_instead_of_silently_scoring_9_of_18(sympy_unavailable, examples_dir):
    with open(examples_dir / "demo_key.json", encoding="utf-8") as f:
        key = json.load(f)
    with open(examples_dir / "demo_student.json", encoding="utf-8") as f:
        student = json.load(f)

    with pytest.raises(grade_mod.SympyMissingError):
        grade_mod.grade(key, student)
