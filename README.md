# exam-scan-pipeline · 阅卷提速工具

把**扫描版数学试卷**变成「标准答案 → 逐题比对 → 得分与错题报告」的一套小工具，目标是让批改一份 60 题的卷子从"逐题放大核对"变成"批量读题 + 机器判定"。

它解决的不是"识别一张图"，而是"整份卷子每道题都不能看错一个符号"的批处理问题。

## 核心场景

```
扫描试卷（无文字层）
  └─ ① 切条拼图 ──→ 一张图覆盖 6–11 题 ──→ 批量读题，减少反复放大
        └─ ② 标准答案库 JSON（题干 / 答案 / 分值 / 要点）
              └─ ③ 学生作答转写 JSON（题号 → 学生答案）
                    └─ ④ 自动比对（字符串归一 / 数值 / 符号等价）
                          └─ ⑤ 批改报告：得分 · 错题 · 要点（Markdown / JSON / PPT）
```

## 实测效果

一份 4 页、58 题（52 填空 + 6 解答）的初二数学练习卷：

| 指标 | 逐题看图 | 本工具 |
|---|---|---|
| 图像读取次数 | 50+ 次 | 约 13 次（8 张拼图 + 5 处定点放大） |
| 答案校验 | 手工逐题 | 59 条断言，0 失败 |
| 批改输出 | 手写标记 | 得分 + 错题清单 + 报告 PPT，一键生成 |

## 安装

```bash
pip install -r requirements.txt
```

依赖：`pypdfium2`（PDF 渲染）、`Pillow`（拼图）、`sympy`（符号判定）、`python-pptx`（出报告/答案册）。

## 快速开始（批改）

```bash
# 1) 建标准答案库：examples/demo_key.json
# 2) 转写学生作答：examples/demo_student.json（题号 → 答案）
# 3) 批改并出报告
python -m exam_scan.grade --key examples/demo_key.json \
                          --student examples/demo_student.json \
                          --out out/report.md --json out/report.json \
                          --pptx out/report.pptx
```

输出：`report.md`（得分、逐题判定表、错题清单）、`report.json`（结构化结果）、`report.pptx`（逐题判定 + 错题页）。

示例数据跑出的结果：`11 / 18 分，正确 4 题，错误 2 题`。

## 判定规则

| 情况 | 处理 |
|---|---|
| 写法不同但等价（如 `(x+2)(x−2)` 与 `(x−2)(x+2)`） | sympy 化简后判对 |
| 数值等价（`1/2` 与 `0.5`） | 数值比较，容差 1e-9 |
| 多解（`5或−7`、`1，−6，8`） | 拆分后集合比较，顺序无关 |
| 符号/上下标/全角半角差异 | 归一化后比较 |
| 证明题、作图题、答案含"略" | 标记为「待人工」，不计错 |
| 空白 | 判错 |

## 读取扫描件（切条拼图）

```bash
python -m exam_scan.sheets --pdf paper.pdf --layout examples/layout.json --out out/sheets
```

`examples/layout.json` 用 200dpi 坐标标定每页纵向切条与右边界。建议每张拼图放 3 条、每条覆盖 5–7 题；相邻切条留 2%–4% 重叠，切偏也能读全。

## 生成答案册（出答案用）

```bash
python -m exam_scan.deck --bank examples/demo_bank.json --out out/answers.pptx
```

产出 16:9 答案册：封面 → 填空页（6 题/页）→ 解答页（答案框 + 关键步骤）→ 说明页。

## 验算答案（批改前自查）

```bash
python -m exam_scan.verify --bank examples/demo_bank.json
```

`sympy` 符号化简比对；几何题用坐标/特殊值做数值验证。经验：**答案"不漂亮"不等于读错**，先做代数一致性检查，再决定是否回原图放大。

## 目录结构

```
exam_scan/
  sheets.py   # PDF → 切条拼图
  grade.py    # 标准答案 + 学生作答 → 判定/得分/报告
  deck.py     # 题库 JSON → 答案 PPTX
  verify.py   # 批量验算示例
examples/
  layout.json        # 切条坐标示例
  demo_bank.json     # 自编示例题库（出答案）
  demo_key.json      # 自编示例答案库（批改）
  demo_student.json  # 自编示例学生作答
tools/
  export_preview.ps1 # 用 PowerPoint 导出 PNG，检查排版溢出
  publish.ps1        # 首次发布：安装 gh → 登录 → 建库 → 推送
```

## 使用边界

- 只做「客观题 + 可判定的填空/计算」自动判定；证明题、作图题自动标记为待人工。
- 学生作答需要先转写成 JSON（可用本工具的拼图批量读题，再由人工/模型转写）。
- 仓库不含任何真实试卷、学生作答或个人信息；`examples/` 均为自编题。

## License

MIT
