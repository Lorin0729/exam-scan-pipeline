# -*- coding: utf-8 -*-
"""批量验算示例：对题库中的计算/方程题做符号或数值复核。

运行：
    python -m exam_scan.verify --bank examples/demo_bank.json

真实卷子使用时，把 CHECKS 里的用例替换成自己的题目即可；
几何题建议用坐标/特殊值做数值验证（见 README 的“验算策略”）。
"""
import argparse
import json

import sympy as sp

x = sp.symbols("x")


def check_demo():
    ok, fail = [], []

    def chk(no, cond, msg=""):
        (ok if cond else fail).append((no, msg))

    # 1. a³·a² = a⁵
    a = sp.symbols("a")
    chk(1, sp.simplify(a**3 * a**2 - a**5) == 0)
    # 2. x²−4 = (x+2)(x−2)
    chk(2, sp.expand((x + 2) * (x - 2) - (x**2 - 4)) == 0)
    # 3. 3/(x−2) 在 x=2 无意义
    chk(3, sp.denom(3 / (x - 2)).subs(x, 2) == 0)
    # 4. √48−√27 = √3
    chk(4, sp.simplify(sp.sqrt(48) - sp.sqrt(27) - sp.sqrt(3)) == 0)
    # 5. 1/(x−1)=2 → x=3/2，且 x≠1
    sol = sp.solve(sp.Eq(1 / (x - 1), 2), x)
    chk(5, sol == [sp.Rational(3, 2)])
    # 6. x²−2x−2=0 时 x³−x²−4x+2024 = 2026
    poly = x**3 - x**2 - 4 * x + 2024
    r = sp.rem(poly, x**2 - 2 * x - 2, x)
    chk(6, r == 2026)
    return ok, fail


def main():
    ap = argparse.ArgumentParser(description="题库批量验算（示例）")
    ap.add_argument("--bank", help="题库 JSON（示例中仅用于提示，不复用其内容）")
    args = ap.parse_args()
    if args.bank:
        with open(args.bank, "r", encoding="utf-8") as f:
            data = json.load(f)
        print(f"bank: {args.bank} ({len(data.get('items', []))} items)")
    ok, fail = check_demo()
    print(f"通过: {len(ok)}　失败: {len(fail)}")
    for no, msg in fail:
        print(f"  FAIL -> {no} {msg}")
    raise SystemExit(1 if fail else 0)


if __name__ == "__main__":
    main()
