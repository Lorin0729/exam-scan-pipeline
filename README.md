# exam-scan-pipeline

把**扫描版数学试卷**变成「结构化题库 + 机器验算 + 答案 PPT」的小型流水线。

它解决的不是“识别一张图”，而是“一整份卷子 60 道题、每题都不能看错一个符号”的批处理问题。

## 背景

扫描件通常没有文字层，公式 OCR 不可靠；而试卷题目密集、符号相近（`·` 与 `+`、`÷` 与 `+`、`a²−1` 与 `a²−4`），逐题放大查看会非常慢。

本项目把流程拆成四步，让“看图”只发生在必要处：

```
扫描 PDF
  └─ ① 版面切条 ──→ 拼图（一张图覆盖 6–11 题）──→ 批量读题
        └─ ② 结构化题库 JSON（题干/答案/要点）
              └─ ③ 批量验算（sympy 符号化简 + 坐标/数值复核）
                    └─ ④ 模板化生成答案 PPTX
```

## 实测效果

以一份 4 页、58 题（52 填空 + 6 解答）的初二数学练习卷为例：

| 指标 | 逐题看图 | 本流水线 |
|---|---|---|
| 图像读取次数 | 50+ 次 | 约 13 次（8 张拼图 + 5 处定点放大） |
| 答案校验 | 手工逐题 | 59 条断言，0 失败 |
| 版面返工 | 反复重裁 | 拼图 + 重叠切条，切偏也可读全 |

## 安装

```bash
pip install -r requirements.txt
```

依赖：`pypdfium2`（PDF 渲染）、`Pillow`（拼图）、`sympy`（验算）、`python-pptx`（出 PPT）。

## 用法

### 1. 切条拼图

```bash
python -m exam_scan.sheets --pdf paper.pdf --layout examples/layout.json --out out/sheets
```

`examples/layout.json` 用 200dpi 坐标标定每页的纵向切条与右边界，直接照着页面上的位置填即可；`x0_ratio` 控制左边界比例。

建议每张拼图放 3 条、每条覆盖 5–7 题：文字足够大，又能明显减少读图次数。相邻切条保留 2%–4% 重叠，避免题目被切断。

### 2. 建题库

复制 `examples/demo_bank.json` 的结构，把题干与答案填进去：

```json
{
  "title": "初二（上）数学练习 10",
  "subtitle": "全卷答案与要点",
  "meta": "填空题 1–52　｜　解答题 53–58",
  "per_slide": 6,
  "items": [
    {"n": 1, "type": "fill", "q": "计算：a²·a⁴+(−a)³", "a": "a⁶−a³"},
    {"n": 53, "type": "solution", "q": "计算：…", "a": "√5", "note": "原式=−1−1+4+(√5−2)"}
  ],
  "notes": [["第 24 题", "按卷面字面计算，结果不能再约分"]]
}
```

### 3. 批量验算

```bash
python -m exam_scan.verify --bank examples/demo_bank.json
```

`exam_scan/verify.py` 里的 `CHECKS` 是按题目逐条写的断言，替换成自己的题即可。

### 4. 生成答案 PPT

```bash
python -m exam_scan.deck --bank examples/demo_bank.json --out answers.pptx
```

产出 16:9 的答案册：封面 → 填空页（每页 6 题，题干/答案对照）→ 解答页（答案框 + 关键步骤）→ 阅卷说明页。

需要预览检查排版时（Windows + PowerPoint）：

```powershell
powershell -ExecutionPolicy Bypass -File tools/export_preview.ps1 -Pptx answers.pptx -OutDir out/preview
```

## 验算策略

不是所有题都能“一键验算”，按题型分工：

| 题型 | 方法 |
|---|---|
| 整式、因式分解、分式、根式 | `sympy.simplify(差值) == 0` 或 `expand(答案 − 原式) == 0` |
| 方程、不等式 | `sympy.solve` 后回代，并检查增根/定义域 |
| 几何证明与最值 | 取特殊坐标或参数网格，数值验证结论（如角度、线段关系） |
| 应用题 | 解出后回代题设条件（数量相等、时间差等） |

经验：**答案“不漂亮”不等于读错了**。先做代数一致性检查，再决定是否回到原图放大确认。

## 目录结构

```
exam_scan/
  sheets.py   # PDF → 切条拼图
  deck.py     # 题库 JSON → 答案 PPTX
  verify.py   # 批量验算示例
examples/
  layout.json     # 切条坐标示例
  demo_bank.json  # 自编示例题库
tools/
  export_preview.ps1  # 用 PowerPoint 导出幻灯片 PNG，检查溢出
```

## 免责声明

- 仓库不包含任何真实试卷、学生作答或个人信息；`examples/` 中的题目均为自编。
- 处理自己的扫描件时，请确认你拥有相应使用权，并不要把含个人信息的材料提交到公开仓库。

## License

MIT
