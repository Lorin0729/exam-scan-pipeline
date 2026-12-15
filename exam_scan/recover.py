"""反向验证：题目被笔迹遮住时，用可读部分反解未知量，再拿结果与学生的书写对照。

正向是"读题干 → 推答案"，遮住一个字就卡住。
反向是"假设答案 → 回代检查"：把被遮挡处设成符号，用可读部分列条件，
解出符号；解唯一就能确定遮挡内容，多解或无解则放弃并标待核。

数学卷能做这件事是因为题目可验算——这是它相对语文英语的结构性优势。
"""
import json
import os
import re
import sys

from .capabilities import CapabilityMissing, require
from .grade import normalize

STATUS = ("unique", "multiple", "interval", "none", "error")


_REL = (">=", "<=", ">", "<", "=")


def _sympy():
    """惰性导入 sympy：缺依赖时抛 CapabilityMissing，而不是让 reader 导入期就崩。"""
    require("sympy")
    import sympy
    return sympy


def _expr(s: str, sym: str):
    """把中学写法转成 sympy 表达式。"""
    sp = _sympy()
    from sympy.parsing.sympy_parser import (convert_xor, implicit_multiplication_application,
                                            parse_expr, standard_transformations)

    e = normalize(s).replace("^", "**")
    e = re.sub(r"√\(([^()]*)\)", r"sqrt(\1)", e)
    e = re.sub(r"√([0-9a-zA-Z]+)", r"sqrt(\1)", e)
    return parse_expr(e, local_dict={sym: sp.Symbol(sym)},
                      transformations=standard_transformations +
                      (implicit_multiplication_application, convert_xor), evaluate=True)


def _split(constraint: str, sym: str):
    """返回 (关系符, 左式, 右式)；没有关系符时右式为 0。"""
    sp = _sympy()
    e = normalize(constraint)
    for op in _REL:
        idx = e.find(op)
        if idx > 0:
            return op, _expr(e[:idx], sym), _expr(e[idx + len(op):], sym)
    return None, _expr(e, sym), sp.Integer(0)


def _interval_text(sol) -> str:
    """把 sympy 区间转成 "x>=3" 这种可读形式，方便与书写直接比对。"""
    sp = _sympy()
    if isinstance(sol, sp.Interval):
        lo, hi = sol.start, sol.end
        left = "x>=" if not sol.left_open else "x>"
        right = "x<=" if not sol.right_open else "x<"
        if lo is sp.S.NegativeInfinity:
            return f"{right}{hi}"
        if hi is sp.S.Infinity:
            return f"{left}{lo}"
        return f"{left}{lo}且{right}{hi}"
    return str(sol)


def solve(constraints, sym: str = "s"):
    """解一组条件，返回 (status, 解列表)。解统一用中性变量 x 表示。"""
    sp = _sympy()
    x = sp.Symbol("x")
    rels, exprs = [], []
    try:
        for c in constraints:
            op, lhs, rhs = _split(c, sym)
            lhs, rhs = lhs.subs(sp.Symbol(sym), x), rhs.subs(sp.Symbol(sym), x)
            if op in ("=", None):
                exprs.append(sp.expand(lhs - rhs))
            else:
                rels.append({">=": sp.Ge, "<=": sp.Le, ">": sp.Gt, "<": sp.Lt}[op](lhs, rhs))

        if rels:
            r = rels[0]
            for extra in rels[1:]:
                r = sp.And(r, extra)
            return "interval", [_interval_text(sp.solve_univariate_inequality(r, x, relational=False))]

        if not exprs:
            return "none", []

        raw = sp.solve(exprs, x)
        if isinstance(raw, dict):
            raw = list(raw.values())
        elif not isinstance(raw, list):
            raw = [raw]

        uniq = []
        for s in raw:
            if isinstance(s, (tuple, list)) and len(s) == 1:
                s = s[0]
            try:
                s = sp.nsimplify(sp.simplify(s))
            except Exception:
                continue
            if getattr(s, "is_real", None) is False:
                continue
            if s not in uniq:
                uniq.append(s)
        if not uniq:
            return "none", []
        if len(uniq) == 1:
            return "unique", [str(uniq[0]).replace("**", "^")]
        return "multiple", [str(s).replace("**", "^") for s in sorted(uniq, key=str)]
    except Exception as exc:
        return "error", [str(exc)[:120]]


def _canon_ineq(s: str) -> str:
    s = normalize(s).replace("≥", ">=").replace("≤", "<=").replace(">", ">").replace("<", "<")
    s = s.replace("X", "x").replace(" ", "")
    return s


def compare(status: str, solutions, candidate: str):
    """把反解结果与学生书写对照，返回 match / conflict / ambiguous / unknown。"""
    sp = _sympy()
    if status in ("none", "error") or candidate is None:
        return "unknown"
    if status == "multiple":
        return "ambiguous"
    target = _canon_ineq(str(solutions[0]))
    got = _canon_ineq(str(candidate))
    if status == "interval":
        return "match" if got == target or got.replace("x", "") == target.replace("x", "") else "conflict"
    try:
        return "match" if sp.simplify(sp.sympify(got) - sp.sympify(target)) == 0 else "conflict"
    except Exception:
        return "match" if got == target else "unknown"


def recover(constraints, candidate=None, sym: str = "s"):
    status, solutions = solve(constraints, sym)
    verdict = compare(status, solutions, candidate)
    return {
        "status": status,
        "solutions": solutions,
        "candidate": candidate,
        "verdict": verdict,
        "note": {
            "unique": "可读部分能唯一确定被遮挡内容",
            "multiple": "多解，不能据此判定，转人工",
            "interval": "解为区间，可直接与书写对照",
            "none": "条件矛盾，多半是识别错了，回原图放大",
            "error": "无法建立方程，转人工",
        }[status],
    }


def _main():
    import argparse

    p = argparse.ArgumentParser(description="反向验证：解出被遮挡的未知量并与书写对照")
    p.add_argument("--case", required=True, help="JSON：{constraints, candidate, symbol}")
    p.add_argument("--out", default="")
    a = p.parse_args()

    with open(a.case, encoding="utf-8") as f:
        case = json.load(f)
    try:
        res = recover(case["constraints"], case.get("candidate"), case.get("symbol", "s"))
    except CapabilityMissing as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(3)

    print(f"状态：{res['status']}　结论：{res['verdict']}　{res['note']}")
    print(f"解：{res['solutions']}　学生写：{res['candidate']}")
    if a.out:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
        print("->", a.out)


if __name__ == "__main__":
    _main()
