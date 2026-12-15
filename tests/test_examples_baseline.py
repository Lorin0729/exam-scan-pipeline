# -*- coding: utf-8 -*-
"""回归基线：examples/ 下 6 个样例的真实运行结果。

所有断言值均来自当前代码的实际运行输出（2026-12-15，venv + requirements.txt），
不是照 README 抄的估计值。改动 EXAMPLES 或判定逻辑后，若数值变化，这里会先失败。
"""
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation

from exam_scan import deck as deck_mod
from exam_scan import grade as grade_mod
from exam_scan import reader, recover, sheets, verify


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------- demo_key.json + demo_student.json：批改 ----------

def test_grade_example_matches_real_output(examples_dir):
    report = grade_mod.grade(_load(examples_dir / "demo_key.json"),
                             _load(examples_dir / "demo_student.json"))

    # 实际输出：11 / 18 分，正确 4 题、错误 2 题、待人工 0 题
    assert report["earned"] == 11
    assert report["total"] == 18
    assert {r["n"]: r["status"] for r in report["rows"]} == {
        1: "错误", 2: "正确", 3: "正确", 4: "正确", 5: "正确", 6: "错误"}
    assert [r["n"] for r in report["wrong"]] == [1, 6]
    assert report["pending"] == []

    md = grade_mod.to_markdown(report, "示例练习 · 批改报告")
    assert "- 得分：**11 / 18**" in md
    assert "- 正确：4 题　错误：2 题　待人工：0 题" in md
    assert "- **第1题**：学生答 `a⁶`，应为 `a⁵`" in md
    assert "- **第6题**：学生答 `2024`，应为 `2026`" in md


def test_grade_cli_writes_md_json_pptx(repo_root, examples_dir, tmp_path):
    out_md = tmp_path / "report.md"
    out_json = tmp_path / "report.json"
    out_pptx = tmp_path / "report.pptx"
    proc = subprocess.run(
        [sys.executable, "-m", "exam_scan.grade",
         "--key", str(examples_dir / "demo_key.json"),
         "--student", str(examples_dir / "demo_student.json"),
         "--out", str(out_md), "--json", str(out_json), "--pptx", str(out_pptx)],
        cwd=str(repo_root), capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "得分 11/18" in proc.stdout
    assert "错误 2 题" in proc.stdout

    assert out_md.is_file() and out_md.stat().st_size > 0
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["earned"] == 11 and len(report["rows"]) == 6
    # 封面 + 逐题判定 + 错题页 = 3 页
    assert len(Presentation(str(out_pptx)).slides._sldIdLst) == 3


# ---------- demo_recover.json：反向验证 ----------

def test_recover_example_is_unique_and_matches(examples_dir):
    case = _load(examples_dir / "demo_recover.json")
    res = recover.recover(case["constraints"], case.get("candidate"), case.get("symbol", "s"))

    # 3s-4=7s+4 → s=-2，与学生书写一致
    assert res["status"] == "unique"
    assert res["solutions"] == ["-2"]
    assert res["verdict"] == "match"


# ---------- demo_crosscheck.json：两路读数裁决 ----------

def test_reader_crosscheck_example_resolves_to_secondary(examples_dir):
    case = _load(examples_dir / "demo_crosscheck.json")
    primary = reader.Reading(value=case["primary"]["value"], kind=case["primary"]["type"],
                             confidence=case["primary"]["confidence"], model="primary")
    secondary = reader.Reading(value=case["secondary"]["value"], kind=case["secondary"]["type"],
                               confidence=case["secondary"]["confidence"], model="secondary")

    res = reader.arbitrate(primary, secondary, case["constraints"])

    # 主路 x>=8 与副路 x>=3 冲突，反解只支持副路
    assert res["verdict"] == "resolved"
    assert res["value"] == "x>=3"
    assert res["reason"] == "反解支持 secondary，驳回 x>=8"


# ---------- demo_bank.json：答案册与验算 ----------

def test_deck_example_builds_five_slides(examples_dir, tmp_path):
    out = tmp_path / "answers.pptx"
    n = deck_mod.build(str(examples_dir / "demo_bank.json"), str(out))

    # 封面 + 填空 1 页 + 解答 2 页 + 说明 1 页 = 5 页
    assert n == 5
    prs = Presentation(str(out))
    assert len(prs.slides._sldIdLst) == 5
    cover_texts = [sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame]
    assert "示例练习 · 答案与要点" in cover_texts


def test_verify_example_all_six_checks_pass():
    ok, fail = verify.check_demo()
    assert len(ok) == 6
    assert fail == []


# ---------- layout.json：切条拼图 ----------

def test_sheets_layout_example_crops_two_pages(examples_dir, synthetic_pdf, tmp_path):
    made = sheets.build_sheets(str(synthetic_pdf), str(examples_dir / "layout.json"),
                               str(tmp_path / "sheets"), per_sheet=3)

    # 每页 5 条，3 条一张 → 每页 2 张，共 4 张
    assert [Path(p).name for p in made] == [
        "p1_sheet1.jpg", "p1_sheet2.jpg", "p2_sheet1.jpg", "p2_sheet2.jpg"]
    sizes = [Image.open(p).size for p in made]
    # 高度由 layout 的 200dpi 纵向坐标决定：3×704+2×8=2128；2×704+1×8=1416
    assert sizes[0] == (2333, 2128)
    assert sizes[1] == (2333, 1416)
    # 第 2 页 x1 更靠右（0.84 > 0.75），拼图更宽
    assert sizes[2] == (2631, 2128)
    assert sizes[3] == (2631, 1416)
