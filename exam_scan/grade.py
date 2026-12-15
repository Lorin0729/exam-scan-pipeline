# -*- coding: utf-8 -*-
"""批改提速：标准答案 + 学生作答 → 逐题判定、得分与错题报告。

用法：
    python -m exam_scan.grade --key examples/demo_key.json \
                              --student examples/demo_student.json \
                              --out out/report.md --json out/report.json \
                              --pptx out/report.pptx
"""
import argparse
import json
import os
import platform
import re
import sys

from . import __version__
from .capabilities import CapabilityMissing, missing, require, versions

SUP = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5",
       "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9", "⁻": "-", "⁺": "+", "ⁿ": "n", "ᵐ": "m"}

PENDING_HINTS = ("略", "见", "证明", "待", "如图")


def normalize(s):
    """统一全角/半角、符号与上下标，便于比较。"""
    if s is None:
        return ""
    s = str(s).strip()
    s = s.replace("（", "(").replace("）", ")").replace("，", ",").replace("；", ";")
    s = s.replace("−", "-").replace("–", "-").replace("—", "-").replace("－", "-")
    s = s.replace("×", "*").replace("·", "*").replace("÷", "/")
    s = s.replace("＝", "=")
    # reader 的 prompt 要求模型输出 >= <=，标准答案库常用 ≥ ≤；不归一化会把等价写法判错
    s = s.replace("≥", ">=").replace("≤", "<=").replace("≠", "!=")
    for k, v in SUP.items():
        s = s.replace(k, "^" + v if k in "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺" else v)
    s = re.sub(r"\s+", "", s)
    return s


def _to_sympy(expr):
    """把常见中学写法转成 sympy 表达式。

    解析失败返回 None；缺 sympy 抛 CapabilityMissing——缺依赖不能伪装成"不合法"。
    """
    require("sympy")
    from sympy.parsing.sympy_parser import (convert_xor, implicit_multiplication_application,
                                            parse_expr, standard_transformations)

    e = normalize(expr)
    if not e or any(t in e for t in ("≠", "≤", "≥", "<", ">", "=")):
        return None
    e = e.replace("^", "**")
    e = re.sub(r"√\(([^()]*)\)", r"sqrt(\1)", e)
    e = re.sub(r"√([0-9a-zA-Z]+)", r"sqrt(\1)", e)
    try:
        return parse_expr(e, transformations=standard_transformations +
                          (implicit_multiplication_application, convert_xor), evaluate=True)
    except Exception:
        return None


def _numeric(s):
    try:
        from fractions import Fraction
        t = normalize(s).replace("^", "**")
        if re.fullmatch(r"-?\d+(\.\d+)?", t):
            return float(t)
        if re.fullmatch(r"-?\d+/\d+", t):
            return float(Fraction(t))
    except Exception:
        return None
    return None


def _parts(s):
    """多解拆分：先归一化再拆，全角逗号/顿号/分号/「或」都算分隔符。"""
    return [p for p in re.split(r"[,;、或]", normalize(s)) if p]


def same_answer(student, key, symbolic=True):
    """返回 True/False/None（None 表示需人工）。

    symbolic=False 时跳过符号等价（仅用于显式降级，调用方必须自行标记 degraded）；
    缺 sympy 且 symbolic=True 时抛 CapabilityMissing，不再静默返回 False。
    """
    s_raw, k_raw = str(student or ""), str(key or "")
    pending = any(h in k_raw for h in PENDING_HINTS)
    if not s_raw.strip():
        # 待人工题空着 = 无法判定；普通题空着 = 错
        return None if pending else False
    if pending:
        return None
    # 多解：按常见分隔符拆开比较（顺序无关）
    parts_s, parts_k = _parts(s_raw), _parts(k_raw)
    if len(parts_s) > 1 or len(parts_k) > 1:
        if len(parts_s) != len(parts_k):
            return False
        used = [False] * len(parts_k)
        for ps in parts_s:
            hit = False
            for i, pk in enumerate(parts_k):
                if not used[i] and same_answer(ps, pk, symbolic) is True:
                    used[i] = True
                    hit = True
                    break
            if not hit:
                return False
        return True
    if normalize(s_raw) == normalize(k_raw):
        return True
    ns, nk = _numeric(s_raw), _numeric(k_raw)
    if ns is not None and nk is not None:
        return abs(ns - nk) < 1e-9
    if not symbolic:
        return False
    es, ek = _to_sympy(s_raw), _to_sympy(k_raw)
    if es is not None and ek is not None:
        try:
            import sympy as sp
            return sp.simplify(es - ek) == 0
        except Exception:
            return None
    return False


def grade(key, student, symbolic=True):
    stu = {int(d["n"]): d for d in student["items"]}
    skipped = {int(d["n"]): d.get("reason", "") for d in student.get("skipped", [])}
    rows, earned, total = [], 0.0, 0.0
    for k in key["items"]:
        n = int(k["n"])
        pts = float(k.get("points", 2))
        total += pts
        s = stu.get(n)
        note = k.get("note", "")
        if s is None and n in skipped:
            # 读数 pending / 无 key：转人工，不判错
            verdict = None
            note = note or skipped[n]
        else:
            s = s or {}
            verdict = same_answer(s.get("a", ""), k.get("a", ""), symbolic)
        if verdict is True:
            earned += pts
            status = "正确"
        elif verdict is None:
            status = "待人工"
        else:
            status = "错误"
        rows.append(dict(n=n, q=k.get("q", ""), key=k.get("a", ""),
                         stu=(s or {}).get("a", ""), points=pts,
                         status=status, note=note))
    return dict(rows=rows, earned=earned, total=total,
                wrong=[r for r in rows if r["status"] == "错误"],
                pending=[r for r in rows if r["status"] == "待人工"])


def to_markdown(report, title="批改报告"):
    ok = len([r for r in report["rows"] if r["status"] == "正确"])
    meta = report.get("meta") or {}
    lines = [f"# {title}", ""]
    if meta.get("degraded"):
        reasons = "、".join(meta.get("degraded_reasons") or ["未知"])
        lines += [f"> **降级运行**：缺少 {reasons}，等价写法会被判错，本报告分数不可直接采用。", ""]
    lines += [f"- 得分：**{report['earned']:g} / {report['total']:g}**",
              f"- 正确：{ok} 题　错误：{len(report['wrong'])} 题　待人工：{len(report['pending'])} 题", "",
              "| 题号 | 结果 | 学生答案 | 标准答案 |", "|---|---|---|---|"]
    for r in report["rows"]:
        lines.append(f"| {r['n']} | {r['status']} | {r['stu'] or '—'} | {r['key']} |")
    if report["wrong"]:
        lines += ["", "## 错题清单", ""]
        for r in report["wrong"]:
            lines.append(f"- **第{r['n']}题**：学生答 `{r['stu'] or '空'}`，应为 `{r['key']}`")
            if r.get("note"):
                lines.append(f"  - 要点：{r['note']}")
    return "\n".join(lines) + "\n"


def build_report_pptx(report, out_path, title="批改报告"):
    from pptx.dml.color import RGBColor

    from .deck import DARK, GRAY, ORANGE, TEAL, Deck
    ok = len([r for r in report["rows"] if r["status"] == "正确"])
    deck = Deck()
    deck.cover(title, f"{report['earned']:g} / {report['total']:g} 分",
               f"正确 {ok} 题　｜　错误 {len(report['wrong'])} 题　｜　待人工 {len(report['pending'])} 题")
    status_color = {"正确": TEAL, "错误": RGBColor(0xC0, 0x39, 0x2B), "待人工": GRAY}
    # 逐题判定页：每页 8 题
    rows = report["rows"]
    for i in range(0, len(rows), 8):
        chunk = rows[i:i + 8]
        s = deck.prs.slides.add_slide(deck.blank)
        deck._bg(s)
        deck._header(s, "逐题判定", f"第 {chunk[0]['n']}–{chunk[-1]['n']} 题")
        y = 1.18
        for r in chunk:
            color = status_color[r["status"]]
            deck._text(s, 0.55, y + 0.10, 0.6, 0.4, f"{r['n']:02d}", 14, TEAL, True)
            deck._text(s, 1.15, y + 0.08, 6.2, 0.5, r["q"], 12, DARK)
            deck._text(s, 7.45, y + 0.08, 2.3, 0.5, r["stu"] or "—", 12, DARK)
            deck._text(s, 9.85, y + 0.08, 2.9, 0.5, r["key"], 12, ORANGE, True)
            deck._text(s, 12.55, y + 0.08, 0.75, 0.4, r["status"], 10, color, True)
            y += 0.68
            deck._rule(s, y - 0.02)
    # 错题页
    if report["wrong"]:
        s = deck.prs.slides.add_slide(deck.blank)
        deck._bg(s)
        deck._header(s, "错题与要点")
        y = 1.2
        for r in report["wrong"][:6]:
            deck._text(s, 0.6, y, 0.7, 0.4, f"{r['n']}", 16, TEAL, True)
            deck._text(s, 1.3, y, 5.4, 0.8, f"学生：{r['stu'] or '空'}　→　应为：{r['key']}", 12, DARK, spacing=1.1)
            if r.get("note"):
                deck._text(s, 6.9, y, 5.8, 0.8, r["note"], 10.5, GRAY, spacing=1.1)
            y += 0.95
            deck._rule(s, y - 0.05)
    return deck.save(out_path)


def _bool(v):
    return str(v).strip().lower() not in ("0", "false", "no", "off")


def main(argv=None):
    ap = argparse.ArgumentParser(description="批改提速：答案比对与报告生成")
    ap.add_argument("--key", required=True)
    ap.add_argument("--student", required=True)
    ap.add_argument("--out", default="out/report.md")
    ap.add_argument("--json", default="out/report.json")
    ap.add_argument("--pptx", default="")
    ap.add_argument("--strict", type=_bool, default=True,
                    help="缺依赖时直接失败（默认）；--strict=false 允许降级，但报告会写 degraded 标记")
    args = ap.parse_args(argv)

    needed = ["sympy"] + (["pptx"] if args.pptx else [])
    degraded = False
    try:
        require(*needed)
    except CapabilityMissing as exc:
        if args.strict:
            print(exc, file=sys.stderr)
            print("已中止：不产出任何报告（确需降级请加 --strict=false，报告会标记 degraded）",
                  file=sys.stderr)
            raise SystemExit(3)
        print(f"警告：降级运行（缺 {'、'.join(exc.names)}），等价写法会被判错", file=sys.stderr)
        degraded = True
        if args.pptx and "pptx" in exc.names:
            print("警告：缺 python-pptx，跳过 --pptx 输出", file=sys.stderr)
            args.pptx = ""

    with open(args.key, "r", encoding="utf-8") as f:
        key = json.load(f)
    with open(args.student, "r", encoding="utf-8") as f:
        student = json.load(f)

    report = grade(key, student, symbolic=not degraded)
    report["meta"] = {
        "tool": __version__,
        "python": platform.python_version(),
        "capabilities": versions("sympy", "pptx", "numpy", "cv2"),
        "degraded": degraded,
        "degraded_reasons": missing(*needed) if degraded else [],
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(to_markdown(report, key.get("title", "批改报告")))
    os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
    with open(args.json, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"得分 {report['earned']:g}/{report['total']:g}　错误 {len(report['wrong'])} 题　待人工 {len(report['pending'])} 题")
    if args.pptx:
        n = build_report_pptx(report, args.pptx, key.get("title", "批改报告"))
        print(f"pptx: {args.pptx} ({n} slides)")


if __name__ == "__main__":
    main()
