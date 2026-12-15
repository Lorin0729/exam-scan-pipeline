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

系统 Python 受 PEP 668 保护（`externally-managed-environment`），必须用 venv：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m exam_scan.doctor     # 依赖/配置自检
```

依赖：`pypdfium2`（PDF 渲染）、`Pillow`（拼图）、`sympy`（符号判定）、`python-pptx`（出报告/答案册），新版版面模块另需 `numpy`、`opencv-python-headless`。

缺 `sympy` 时 `grade` 会以**退出码 3** 中止且不产出报告——不再静默降级出错分（确需降级用 `--strict=false`，报告会标 `degraded`）。

## 快速开始（批改）

```bash
# 1) 建标准答案库：examples/demo_key.json
# 2) 转写学生作答：examples/demo_student.json（题号 → 答案）
# 3) 批改并出报告
.venv/bin/python -m exam_scan.grade --key examples/demo_key.json \
                          --student examples/demo_student.json \
                          --out out/report.md --json out/report.json \
                          --pptx out/report.pptx
```

输出：`report.md`（得分、逐题判定表、错题清单）、`report.json`（结构化结果，含 `meta` 依赖版本与 `degraded` 标记）、`report.pptx`（逐题判定 + 错题页）。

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

## 没有空白卷，怎么把学生笔迹挑出来

先说做不到的：**单张黑白扫描、又没有空白卷时，逐像素区分"印刷"和"手写"不可靠。** 两个实测结论：

- 彩色墨迹分离不成立。整页非白像素里偏红（R−G>15）只有 0.73%，学生笔迹与印刷体同为黑色。
- 笔画宽度也分不开。印刷体笔画宽均值 7.03px、非印刷 6.77px，直接按阈值分类会把整页染成一片（实测 1000+ 组件里仅 1/3 判对）。

所以不要走"先分离再识别"，改走**版式骨架 + 区域受限读取**：

**① 版式只解析一次。** 同一份卷子印 40 份，版式完全一致。第一份用视觉模型解析出题号、题干框、答案槽、选项框，存成 `layout.json`；其余各份用相位相关/ORB 对齐后直接套用。空白模板可以由 `layout.json` 反推，不需要原件。

**② 答案槽靠结构定位。** 见 `exam_scan/slots.py`。同一页上有三种长得很像的横线，必须按顺序排除：

| 类型 | 线上方 | 线下方 | 左端下方 |
|---|---|---|---|
| 答案横线 | 有字 | 空白 | 无 |
| 分数线 | 有（分子） | 有（分母） | 无 |
| 根号横线 | 无 | 有（被开方数） | 有斜钩 |

漏掉根号这一步，实测会把 6 条根号横线全部当成答案横线。一页 19 条结构线经分型后，得到答案横线 3 条、分数线 10 条、根号 6 条。

**③ 只把答案槽裁图交给模型读。** 输入是"题干 + 该槽位的裁图"，输出 `{转写, 类型, 置信度}`。模型天然分得清印刷题干和手写，比人手写特征分类器稳。转写结果再进 `grade.py` 做等价判定。

**④ 四类笔迹用规则判定，不用模型猜：**

| 位置 | 内容特征 | 判定 |
|---|---|---|
| 槽内 | 可解析为表达式 | 答案，与标准答案比等价 |
| 槽内 | 同一槽多次涂改 | 取最后一次；无法确认则标「重写待核」 |
| 槽内 | 不成形、笔画粘连 | 记为空白，标「无法辨认」 |
| 槽外但在题块内 | 多行、含 `=`/`∵`/`∴`/`解:` | 解题过程，不判分，只作错因证据 |
| 题块外、页边 | 无题号归属 | 草稿，忽略 |
| 任意位置 | 笔画密度远高于正文、反复描 | 涂鸦，标「无法辨认」 |
| 槽旁 | 勾 / 叉 / 半勾 / 圈 | 批改符号，形态模板匹配，不依赖颜色 |

**⑤ 要根治就攒卷子。** 同一场考试收 3–5 份作答卷，对齐后逐像素取众数：印刷内容在所有卷里一致，手写不一致，于是空白模板自动重建出来。之后新卷直接做差分，手写像素就是差集。这是"没有空白卷"最彻底的解法，代价只是先攒几份。

## 选择题答案表：划掉与框外重写

选择题的答案写在表格里，学生写错会划掉，再在表格横线下方重写一遍。**只读格内会把作废的答案当成有效答案**——一张真实卷子上连续判错三题。

`exam_scan/answer_grid.py` 先决定"该读哪一块"，读数交给 `reader.py`：

| 格内 | 划掉 | 框外 | 判定 |
|---|---|---|---|
| 有墨 | 是 | 有墨 | 取框外重写 |
| 有墨 | 是 | 空白 | 取格内，标「已划掉但无重写」 |
| 有墨 | 否 | 有墨 | **pending**，不自动判 |
| 有墨 | 否 | 空白 | 取格内 |
| 空白 | — | 有墨 | 取框外 |

两个判据都要先做归一化，否则完全不成立：

- **划掉看「高出同行的部分」。** 划线会冲出字母原有的高度，用同一行 10 格的高度中位数做基准，超过 15% 判为已划。绝对值不可用：行高固定，字母高低差别又大。
- **框外要排除印刷文字。** 表格下方紧跟着「二、填空题」和下一题题干，整块区域都是墨。判据是形状而不是留白：印刷文字是又扁又长的一条（宽高比常超过 6），手写字母接近方形。用"两侧留白"会失败——学生的字常常顶着列线写。

真实一页（10 题）的实测输出：

```text
第 1–6 题  格内未划，取格内
第 7 题    格内已划掉，取框外重写      C
第 8 题    格内已划掉，取框外重写      A
第 9 题    pending（格内与框外都有墨，均未划掉）→ 转人工
第10 题    格内未划，取格内            D
```

第 9 题没有误判成"取格内"，而是停在 pending——**划掉判定的召回不足时，结果是转人工，不是错判**。这条比提高召回更重要：批改系统宁可少判，不可错判。

自测用合成表覆盖四种情形，不依赖真实试卷：

```bash
python -m exam_scan.answer_grid --selftest
python -m exam_scan.answer_grid --pdf 卷子.pdf --page 2 --overlay out/grid.png
```

## 只有一份答卷时：多数恢复少数

一份卷子里，印刷内容占绝大多数，学生书写只覆盖很小一部分。实测一页 300dpi 黑白扫描：78.3% 的墨迹落在按行距拟合出的印刷格线上（行距 94px、左边距标准差 6.4px），格线外的 21.7% 里还混着选项行和分数线，真正属于学生的更少。

所以不需要"先把手写分离出来"。**批改需要的是标准答案，不是被笔迹盖住的印刷内容**：标准答案由未覆盖的 95% 题干算出，只有题干关键信息被盖住时才需要补全。

补全有三个来源，按可靠性排序：

| 来源 | 条件 | 说明 |
|---|---|---|
| 已建题库 | 这份卷子读过一次 | 直接查 JSON，最可靠 |
| 同题其他卷子 | ≥3 份 | 对齐后逐像素取众数，印刷一致、手写不一致 |
| 数学语义约束 | 单份卷 | 需要交叉验证 |

第三条用**反向验证**，比正向 OCR 补全更稳：

```
把遮挡区的未知量设成符号 s
用可读部分列方程 → sympy 解出 s
|解集| == 1 且与可读部分不矛盾 → 采用该重建
否则 → 放弃重建，标「待核」
```

数学卷的优势是题目可验算：唯一解约束能把大部分"推不出来"变成"可以反推"。语文学科没有这个性质，数学有。

识别不了时的处置规则：

| 情况 | 处置 |
|---|---|
| 槽内不可读，过程区能推出唯一结果 | 按过程结果判定，标「据过程判定」 |
| 槽内不可读，无过程区 | 待核，**不判错** |
| 题干关键信息不可读 | 反推补全 + 交叉验证，冲突则待核 |
| 大面积涂改 | 只看最终结论，不以涂改判错 |

## 三层结构：版面骨架 → 角色 → 反向验证

三个命令可以单独跑，也可以串起来：

```bash
# ① 版面骨架：题号锚点、题干框、答案槽 → layout.json
python -m exam_scan.layout --pdf paper.pdf --page 1 \
       --out out/layout.json --overlay out/layout.png

# ② 笔迹角色：答案 / 过程 / 草稿 / 涂鸦 / 疑似批改符号
python -m exam_scan.roles --pdf paper.pdf --page 1 --layout out/layout.json \
       --out out/roles.json --overlay out/roles.png

# ③ 反向验证：解出被遮挡的未知量，和书写对照
python -m exam_scan.recover --case examples/demo_recover.json
```

`layout.json` 里每题一个 `block_box`（题块）和若干 `slots`（答案槽）。题号不做 OCR，按位置顺序给 `index`，真实题号由读题步骤回填。

实测一页 10 题：锚点 10 个全部对上，答案槽 2 个（第 9、10 题填空）全部归到正确题号；印刷公式不再被误判成手写。已知限制：选择题的 `（ ）` 槽识别不了——学生字母写在括号里，和括号连成一个连通域，这类题改用题干行整行裁图。

## 读数层：两路交叉

答案槽裁图交给视觉模型转写，**接两家、交叉验**。任何 OpenAI 兼容端点都能用（qwen-vl / doubao-vision / glm-v / 本地 vLLM），换供应商只改环境变量：

```bash
# 主路：阿里云百炼
QWEN_API_KEY=sk-xxx
QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
QWEN_MODEL=qwen-vl-max

# 副路：火山方舟
DOUBAO_API_KEY=xxx
DOUBAO_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
DOUBAO_MODEL=doubao-1.5-vision-pro
```

```bash
# 先导出裁图看边界对不对（不联网）
python -m exam_scan.reader --pdf paper.pdf --layout out/layout.json --dump out/crops

# 有 Key 时直接跑读数
python -m exam_scan.reader --pdf paper.pdf --layout out/layout.json --out out/readings.json

# 只验裁决逻辑
python -m exam_scan.reader --case examples/demo_crosscheck.json
```

裁决只有四种结局：

| 结论 | 条件 | 处理 |
|---|---|---|
| `agree` | 两路读数等价 | 采信 |
| `resolved` | 不一致，但反解支持其中一路 | 采信被支持的，另一路驳回 |
| `single` | 只有一路读得出 | 采信并标记，批改时降权 |
| `pending` | 都读不出，或都不被反解支持 | 待核，**不判错** |

`examples/demo_crosscheck.json` 是个真实场景：主路把 `x≥3` 读成 `x≥8`，副路读对，`s-3>=0` 反解出 `x>=3`，于是驳回主路。没有这一步，这道题会被判错。

prompt 里明确要求模型读不清时返回 `unreadable`，而不是给一个看起来合理的答案——后者比读错更难发现。

## 成本：不能逐题调模型

视觉模型按图像面积计费，一张 300dpi 整页约等于三四页正文的 token 量。逐题裁图送模型，一个班（40 人 × 60 题）就是 **4800 次调用**，其中约 90% 花在重复读同一份印刷题干上——40 份卷子的题干完全一样，却付了 40 次钱。这不是模型贵，是架构浪费。

三条降本杠杆：

| 手段 | 效果 | 实现 |
|---|---|---|
| 题干只解析一次，全班复用 | ÷40 | `layout.json` 只生成一次，之后只发笔迹区域 |
| 一页拼一张图，一次读完 | ÷5~10 | `--sheet` / `--batch` |
| 小模型跑量，大模型兜底 | ÷20~30 | L0 规则（免费）→ L1 本地小模型 → L2 云端 |

选择题（占数学卷一半以上）答案只有 A/B/C/D，填空多为数字和封闭符号集（0–9、x、y、±、≥、≤、√、/、−），都属于小分类器的场景，不该用通用大模型。真正需要云端 VLM 的，是那 3%–5% 置信度低的格子。

```bash
# 拼图模式：N 个格子 1 次调用
python -m exam_scan.reader --pdf paper.pdf --layout out/layout.json --sheet --batch
```

## 试点：先测真实消耗

不要凭感觉估成本。先配一把 Key、跑一页，让 API 自己报 token：

```bash
# 不配 Key 也能跑，输出的是按像素面积的估算
python -m exam_scan.reader --pdf paper.pdf --layout out/layout.json --sheet --batch

# 配了 Key 就是实测：直接读 API 返回的 usage
python -m exam_scan.reader --pdf paper.pdf --layout out/layout.json --sheet --batch \
       --limit 20 --report out/cost.json
```

`out/cost.json` 里区分两种状态：

| `mode` | 含义 |
|---|---|
| `dry_run` | 没有 Key，只有按 784 px/token 的估算，带 `assumption` 字段说明假设 |
| `measured` | 有 Key，`prompt_tokens` / `completion_tokens` 来自 API 的 `usage` 字段 |

同时给出每格均摊 token 和按 40 人外推的总量，方便判断要不要本地化。

`--limit N` 用来控制试点花费：先跑 20 个格子，够看出量级。

## 读取扫描件（切条拼图）

```bash
python -m exam_scan.sheets --pdf paper.pdf --strips examples/strips.json --out out/sheets
```

`examples/strips.json` 用 200dpi 坐标标定每页纵向切条与右边界。建议每张拼图放 3 条、每条覆盖 5–7 题；相邻切条留 2%–4% 重叠，切偏也能读全。切条配置是 `strips.json`，**不是** `layout` 生成的页骨架 `layout.json`（旧参数名 `--layout` 仍可用，会提示弃用）。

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
  sheets.py   # PDF → 切条拼图（消费 strips.json）
  slots.py    # 结构线 → 答案槽（区分答案横线/分数线/根号）
  layout.py   # 一页 → layout.json（题号锚点 / 题干框 / 答案槽）
  roles.py    # 笔迹角色判定（答案/过程/草稿/涂鸦/批改符号）
  answer_grid.py # 选择题答案表：划掉判定与框外重写归位
  reader.py   # 答案槽读数（单路/双路交叉裁决）
  recover.py  # 反向验证：解出被遮挡的未知量并与书写对照
  grade.py    # 标准答案 + 学生作答 → 判定/得分/报告
  join.py     # readings.json + index_map.json → student.json（index 回填题号）
  deck.py     # 题库 JSON → 答案 PPTX
  verify.py   # 批量验算示例
  capabilities.py # 依赖能力自检（缺依赖显式失败）
  contracts.py    # JSON 契约与 dpi 校验
  doctor.py   # 依赖/配置/平台自检
  selftest.py # examples 双层回归基线
examples/
  strips.json        # 切条配置示例（给 sheets）
  index_map.json     # 题号回填映射示例（给 join）
  demo_bank.json     # 自编示例题库（出答案）
  demo_key.json      # 自编示例答案库（批改）
  demo_student.json  # 自编示例学生作答
  demo_recover.json  # 自编示例：反向验证
  demo_crosscheck.json # 自编示例：两路读数冲突与裁决
  fixtures/make_fixture.py # 生成合成 PDF（无真实试卷），供回归用
tools/
  export_preview.ps1 # 用 PowerPoint 导出 PNG，检查排版溢出（仅 Windows）
  publish.ps1        # 首次发布：安装 gh → 登录 → 建库 → 推送（仅 Windows）
```

## 自检与回归

```bash
.venv/bin/python -m exam_scan.doctor          # 依赖/配置/平台；缺依赖退出码 3
.venv/bin/python -m exam_scan.selftest        # L1 纯 JSON + L2 合成 PDF
.venv/bin/python -m exam_scan.answer_grid --selftest
```

`selftest` 会临时生成合成 PDF，覆盖 `layout / roles / read --dump / grid / strips`，
并断言「缺 sympy 退出码 3 且不产出报告」「dpi 不一致退出码 4」「pending 转人工」。

## 读数回填（readings.json → student.json）

```bash
.venv/bin/python -m exam_scan.join --readings out/readings.json \
                                   --index-map examples/index_map.json \
                                   --out out/student.json
```

`layout` 的 `index` 是页内位置序号，`join` 用 `index_map.json` 的
`pages[页].offset` + `labels` 把它换成卷内真实题号；`pending` 读数写入
`student.json` 的可选字段 `skipped`，批改时判「待人工」而不是判错。

## 使用边界

- 只做「客观题 + 可判定的填空/计算」自动判定；证明题、作图题自动标记为待人工。
- 学生作答需要先转写成 JSON（可用本工具的拼图批量读题，再由人工/模型转写）。
- 单张黑白扫描 + 无空白卷时，不做逐像素的印刷/手写分离（不可靠），只做答案槽定位 + 区域级读取。
- 仓库不含任何真实试卷、学生作答或个人信息；`examples/` 均为自编题。

## License

MIT
