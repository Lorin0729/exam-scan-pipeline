# -*- coding: utf-8 -*-
"""examples 双层回归基线。

L1：纯 JSON 样例（grade / verify / recover / reader --case / answer_grid --selftest）；
L2：纯几何图元合成的 A4 PDF（layout / roles / read --dump / grid / strips）。

    python -m exam_scan.selftest              # 两层都跑
    python -m exam_scan.selftest --layer l1

设计见 ARCHITECTURE.md 第 5 章：baseline 不依赖外网、不依赖 Key、不含真实试卷。
退出码 0 = 全绿；1 = 有断言失败。
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_ENV = {k: v for k, v in os.environ.items()
            if not k.startswith(("QWEN_", "DOUBAO_"))}


class Checker:
    def __init__(self):
        self.rows = []

    def check(self, name, cond, detail=""):
        self.rows.append((name, bool(cond), str(detail)))
        return bool(cond)

    def report(self):
        width = max((len(n) for n, _, _ in self.rows), default=10)
        for name, ok, detail in self.rows:
            print(f"[{'PASS' if ok else 'FAIL'}] {name.ljust(width)}  {detail}")
        bad = [r for r in self.rows if not r[1]]
        print(f"\n通过 {len(self.rows) - len(bad)}　失败 {len(bad)}")
        return 0 if not bad else 1


def run(args, extra_env=None, timeout=300):
    env = dict(BASE_ENV)
    if extra_env:
        env.update(extra_env)
    return subprocess.run([sys.executable, "-m", *args], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=timeout)


def _tail(text, n=120):
    return " | ".join(line for line in (text or "").strip().splitlines()[-2:])[:n]


def _load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- L1
def layer1(c, tmp):
    report_json = tmp / "l1_report.json"
    p = run(["exam_scan.grade", "--key", "examples/demo_key.json",
             "--student", "examples/demo_student.json",
             "--out", str(tmp / "l1_report.md"), "--json", str(report_json)])
    c.check("L1 grade 退出码 0", p.returncode == 0, _tail(p.stderr))
    report = _load(report_json)
    c.check("L1 grade 得分 11/18", report["earned"] == 11 and report["total"] == 18,
            f"{report['earned']}/{report['total']}")
    c.check("L1 grade 错题 [1,6]", [r["n"] for r in report["wrong"]] == [1, 6],
            [r["n"] for r in report["wrong"]])
    meta = report.get("meta") or {}
    c.check("L1 产物留痕：meta 含依赖版本且未降级",
            meta.get("degraded") is False and "sympy" in (meta.get("capabilities") or {}),
            meta.get("capabilities"))

    from exam_scan.grade import same_answer
    c.check("P0-1 等价因式分解判对", same_answer("(x−2)(x+2)", "(x+2)(x−2)") is True)
    c.check("P0-5 ≥ 与 >= 等价", same_answer("x>=3", "x≥3") is True)
    c.check("P0-5 全角逗号多解乱序", same_answer("1，−6，8", "8，1，−6") is True)
    c.check("P0-5 「或」多解乱序", same_answer("5或−7", "−7或5") is True)
    c.check("P0-5 空答案+待人工题 → 待人工", same_answer("", "证明：略") is None)
    c.check("P0-5 空答案+普通题 → 判错", same_answer("", "x=3") is False)

    p = run(["exam_scan.verify", "--bank", "examples/demo_bank.json"])
    c.check("L1 verify 6 条断言全过", p.returncode == 0 and "失败: 0" in p.stdout, _tail(p.stdout))

    p = run(["exam_scan.recover", "--case", "examples/demo_recover.json",
             "--out", str(tmp / "l1_recover.json")])
    rec = _load(tmp / "l1_recover.json") if (tmp / "l1_recover.json").exists() else {}
    c.check("L1 recover unique/match",
            p.returncode == 0 and rec.get("status") == "unique" and rec.get("verdict") == "match",
            f"{rec.get('status')}/{rec.get('verdict')}")

    p = run(["exam_scan.reader", "--case", "examples/demo_crosscheck.json"])
    c.check("L1 两路裁决 resolved=x>=3",
            p.returncode == 0 and "resolved" in p.stdout and "x>=3" in p.stdout,
            _tail(p.stdout))

    p = run(["exam_scan.answer_grid", "--selftest"])
    c.check("L1 answer_grid 自测", p.returncode == 0 and "自测通过" in p.stdout, _tail(p.stdout))


# ---------------------------------------------------------------- L2
def layer2(c, tmp):
    fx = tmp / "fixtures"
    gen = subprocess.run([sys.executable, str(ROOT / "examples/fixtures/make_fixture.py"), str(fx)],
                         cwd=ROOT, capture_output=True, text=True, timeout=300)
    if not c.check("L2 合成 fixture 生成", gen.returncode == 0, _tail(gen.stderr)):
        return
    page, grid = fx / "page.pdf", fx / "grid.pdf"
    layout_json, layout_png = tmp / "layout.json", tmp / "layout.png"

    p = run(["exam_scan.layout", "--pdf", str(page), "--page", "1", "--dpi", "300",
             "--out", str(layout_json), "--overlay", str(layout_png)])
    layout = _load(layout_json) if layout_json.exists() else {}
    c.check("L2 layout 退出码 0", p.returncode == 0, _tail(p.stderr))
    c.check("L2 layout 页号与 dpi 落盘",
            layout.get("page") == 1 and layout.get("dpi") == 300,
            f"page={layout.get('page')} dpi={layout.get('dpi')}")
    c.check("L2 layout 10 个锚点", len(layout.get("questions") or []) == 10,
            len(layout.get("questions") or []))
    c.check("L2 layout 2 个答案槽且归属第 3/7 题",
            [s.get("question") for s in layout.get("slots") or []] == [3, 7],
            [s.get("question") for s in layout.get("slots") or []])

    # P0-2：layout 与渲染 dpi 不一致必须显式失败
    layout200 = tmp / "layout200.json"
    run(["exam_scan.layout", "--pdf", str(page), "--page", "1", "--dpi", "200",
         "--out", str(layout200), "--overlay", str(tmp / "layout200.png")])
    p = run(["exam_scan.reader", "--pdf", str(page), "--layout", str(layout200),
             "--dump", str(tmp / "crops200"), "--out", str(tmp / "r200.json"),
             "--report", str(tmp / "c200.json"), "--dpi", "300"])
    c.check("P0-2 reader dpi 不一致 → 退出码 4", p.returncode == 4, f"rc={p.returncode} {_tail(p.stderr)}")
    p = run(["exam_scan.roles", "--pdf", str(page), "--layout", str(layout_json),
             "--dpi", "200", "--out", str(tmp / "bad_roles.json")])
    c.check("P0-2 roles dpi 不一致 → 退出码 4", p.returncode == 4, f"rc={p.returncode} {_tail(p.stderr)}")

    p = run(["exam_scan.roles", "--pdf", str(page), "--layout", str(layout200),
             "--out", str(tmp / "roles200.json")])
    r200 = _load(tmp / "roles200.json") if (tmp / "roles200.json").exists() else {}
    c.check("P0-2 跟随 layout 的 200dpi 仍定位正确",
            p.returncode == 0 and (r200.get("summary") or {}).get("answer") == 2,
            f"rc={p.returncode} {r200.get('summary')}")

    p = run(["exam_scan.roles", "--pdf", str(page), "--layout", str(layout_json),
             "--out", str(tmp / "roles.json"), "--overlay", str(tmp / "roles.png")])
    roles = _load(tmp / "roles.json") if (tmp / "roles.json").exists() else {}
    c.check("L2 roles 退出码 0", p.returncode == 0, _tail(p.stderr))
    c.check("L2 roles 识别 2 处答案笔迹",
            (roles.get("summary") or {}).get("answer") == 2,
            roles.get("summary"))

    cost = tmp / "cost.json"
    p = run(["exam_scan.reader", "--pdf", str(page), "--layout", str(layout_json),
             "--dump", str(tmp / "crops"), "--out", str(tmp / "readings.json"),
             "--report", str(cost)])
    meter = _load(cost) if cost.exists() else {}
    stems = list((tmp / "crops").glob("*_stem.png")) if (tmp / "crops").exists() else []
    c.check("L2 read --dump 导出 2 组裁图", p.returncode == 0 and len(stems) == 2,
            f"rc={p.returncode} stems={len(stems)}")
    c.check("L2 无 Key 时成本报表为 dry_run",
            meter.get("mode") == "dry_run" and meter.get("assumption"),
            f"{meter.get('mode')} {meter.get('assumption')}")

    p = run(["exam_scan.answer_grid", "--pdf", str(grid), "--page", "1",
             "--out", str(tmp / "grid.json"), "--overlay", str(tmp / "grid.png")])
    gridj = _load(tmp / "grid.json") if (tmp / "grid.json").exists() else {}
    sources = [col.get("source") for col in gridj.get("columns") or []]
    c.check("L2 grid 四态齐全",
            sources == ["empty", "in", "out", "out", "pending", "empty"], sources)

    # P0-3：strips 正名 + 旧 --layout 别名
    p = run(["exam_scan.sheets", "--pdf", str(page), "--strips", str(fx / "strips.json"),
             "--out", str(tmp / "sheets")])
    made = list((tmp / "sheets").glob("*.jpg")) if (tmp / "sheets").exists() else []
    c.check("L2 sheets --strips", p.returncode == 0 and len(made) >= 1, f"rc={p.returncode} {len(made)}")
    p = run(["exam_scan.sheets", "--pdf", str(page), "--layout", str(fx / "strips.json"),
             "--out", str(tmp / "sheets_old")])
    c.check("P0-3 旧 --layout 别名可用并告警",
            p.returncode == 0 and "已弃用" in p.stderr, _tail(p.stderr))

    p = run(["exam_scan.sheets", "--pdf", str(page), "--strips", "examples/strips.json",
             "--out", str(tmp / "sheets_badpage")])
    c.check("P0-3 strips 页数越界 → 退出码 4",
            p.returncode == 4 and "契约校验失败" in p.stderr, f"rc={p.returncode}")

    # P0-1：缺 sympy 必须退出码 3 且不产出报告
    miss = {"EXAM_SCAN_FORCE_MISSING": "sympy"}
    out_md, out_json = tmp / "ff.md", tmp / "ff.json"
    p = run(["exam_scan.grade", "--key", "examples/demo_key.json",
             "--student", "examples/demo_student.json",
             "--out", str(out_md), "--json", str(out_json)], extra_env=miss)
    c.check("P0-1 缺 sympy → 退出码 3",
            p.returncode == 3 and "缺少依赖" in p.stderr, f"rc={p.returncode}")
    c.check("P0-1 缺 sympy 不产出报告", not out_md.exists() and not out_json.exists())

    p = run(["exam_scan.grade", "--key", "examples/demo_key.json",
             "--student", "examples/demo_student.json",
             "--out", str(tmp / "deg.md"), "--json", str(tmp / "deg.json"),
             "--strict=false"], extra_env=miss)
    deg = _load(tmp / "deg.json") if (tmp / "deg.json").exists() else {}
    md = (tmp / "deg.md").read_text(encoding="utf-8") if (tmp / "deg.md").exists() else ""
    c.check("P0-1 显式降级留痕 degraded",
            p.returncode == 0 and (deg.get("meta") or {}).get("degraded") is True
            and "降级运行" in md,
            f"rc={p.returncode} degraded={(deg.get('meta') or {}).get('degraded')}")

    # P0-4：join 回填题号 + pending 转人工
    readings = [
        {"question": 1, "page": 1, "verdict": "agree", "value": "x"},
        {"question": 2, "page": 1, "verdict": "single", "value": "y"},
        {"question": 3, "page": 1, "verdict": "pending", "value": "", "reason": "两路都读不出"},
        {"question": 2, "page": 2, "verdict": "resolved", "value": "z"},
    ]
    (tmp / "readings.json").write_text(json.dumps(readings, ensure_ascii=False), encoding="utf-8")
    index_map = {"pages": {"1": {"offset": 0}, "2": {"offset": 10}},
                 "labels": {"1": {"2": 5}}}
    (tmp / "index_map.json").write_text(json.dumps(index_map, ensure_ascii=False), encoding="utf-8")
    p = run(["exam_scan.join", "--readings", str(tmp / "readings.json"),
             "--index-map", str(tmp / "index_map.json"), "--out", str(tmp / "student.json")])
    stu = _load(tmp / "student.json") if (tmp / "student.json").exists() else {}
    got = {(d["n"], d["a"]) for d in stu.get("items") or []}
    c.check("P0-4 join index 回填（含 labels 覆盖与分页 offset）",
            p.returncode == 0 and got == {(1, "x"), (5, "y"), (12, "z")},
            f"rc={p.returncode} {sorted(got)}")
    c.check("P0-4 join pending 进 skipped",
            [d["n"] for d in stu.get("skipped") or []] == [3], stu.get("skipped"))

    (tmp / "no_page.json").write_text(
        json.dumps([{"question": 1, "verdict": "agree", "value": "x"}]), encoding="utf-8")
    p = run(["exam_scan.join", "--readings", str(tmp / "no_page.json"),
             "--out", str(tmp / "no_page_student.json")])
    c.check("P0-4 读数缺 page 且未指定 → 退出码 4", p.returncode == 4, f"rc={p.returncode}")

    key = {"title": "回填链路", "items": [
        {"n": 1, "q": "q1", "a": "x", "points": 2},
        {"n": 3, "q": "q3", "a": "z", "points": 2},
        {"n": 5, "q": "q5", "a": "y", "points": 2},
        {"n": 12, "q": "q12", "a": "z", "points": 2},
    ]}
    (tmp / "key.json").write_text(json.dumps(key, ensure_ascii=False), encoding="utf-8")
    p = run(["exam_scan.grade", "--key", str(tmp / "key.json"),
             "--student", str(tmp / "student.json"),
             "--out", str(tmp / "j.md"), "--json", str(tmp / "j.json")])
    jr = _load(tmp / "j.json") if (tmp / "j.json").exists() else {}
    c.check("P0-4 pending 在 grade 里转「待人工」而非判错",
            p.returncode == 0 and jr.get("earned") == 6
            and [r["n"] for r in jr.get("pending") or []] == [3],
            f"earned={jr.get('earned')} pending={[r['n'] for r in jr.get('pending') or []]}")

    # 契约：strips 交给 layout 消费者应报 4，而不是 KeyError
    p = run(["exam_scan.roles", "--pdf", str(page), "--layout", str(fx / "strips.json"),
             "--out", str(tmp / "never.json")])
    c.check("P0-3 错用 strips 当 layout → 退出码 4",
            p.returncode == 4 and "契约校验失败" in p.stderr, f"rc={p.returncode}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="examples 双层回归基线")
    ap.add_argument("--layer", choices=("l1", "l2", "all"), default="all")
    ap.add_argument("--keep", action="store_true", help="保留临时目录，便于排查")
    args = ap.parse_args(argv)

    c = Checker()
    with tempfile.TemporaryDirectory(prefix="exam_scan_selftest_") as tmpdir:
        tmp = Path(tmpdir)
        if args.layer in ("l1", "all"):
            layer1(c, tmp)
        if args.layer in ("l2", "all"):
            layer2(c, tmp)
        if args.keep:
            import shutil

            keep = ROOT / "out" / "selftest"
            keep.parent.mkdir(parents=True, exist_ok=True)
            if keep.exists():
                shutil.rmtree(keep)
            shutil.copytree(tmp, keep)
            print(f"临时目录保留在 {keep}")
    return c.report()


if __name__ == "__main__":
    raise SystemExit(main())
