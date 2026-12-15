# exam-scan-pipeline 架构方案

> 目标：在**不重写、不破坏现有 JSON 契约**的前提下，把 10 个各自 `argparse` 的批处理模块收敛成一条可运行、可验证、可上线的「扫描版数学试卷 → 标准答案比对 → 得分与错题报告」工具链。

| 项目 | 内容 |
|---|---|
| 文档版本 | v0.1（评审稿） |
| 事实基线 | `exam-scan-pipeline` @ `a92a85d`（工作区干净） |
| 对照快照 | `exam-scan-pipeline-legacy` @ `f35337b`（仅用于依赖/模块差异对照） |
| 验证环境 | Linux，Python 3.13.5，venv；sympy 1.14.0、opencv-python-headless 4.13.0.92、numpy 2.5.3、pypdfium2 5.15.2、pillow 13.0.0、python-pptx 1.0.2 |
| 阅读约定 | `[现状]` 仓库里已存在并可运行；`[实测]` 本次已实际执行并贴出输出；`[建议]` 本方案新增、尚未实现 |

---

## 0. 结论摘要（评审先看这一页）

### 0.1 现状判断

1. `[现状]` 工具链**能跑通**，但只跑通了「JSON → 报告」这一半。`layout → roles → reader → grade` 之间没有任何「上游产物 → 下游输入」的连接代码，全靠人工在两个 JSON 之间搬数据；`roles.json`、`readings.json`、`grid.json` **在仓库内没有任何消费者**（实测 grep 确认）。
2. `[现状]` 跨模块契约是**隐式**的：坐标空间、dpi、题号语义、槽位裁图边界都只写在注释和 README 里，没有校验、没有版本字段。两个不同 schema 的文件甚至共用一个名字 `layout.json`。
3. `[实测]` 最贵的缺陷不是精度，而是**静默降级**：缺 `sympy` 时 `grade` 仍然正常退出、正常出报告，分数从 11/18 变成 9/18，只有第 2 题从「正确」变成「错误」，肉眼几乎看不出来。

### 0.2 必须修的 5 个 P0

| 编号 | 问题 | 证据 | 处置 |
|---|---|---|---|
| P0-1 | 缺 `sympy` 静默降级，产出看似正常的错误分数 | `[实测]` 同一份样例：11/18（有 sympy） vs 9/18（无 sympy） | 第 4 章：能力自检 + fail-fast + 产物留痕 |
| P0-2 | dpi 契约缺失：`reader` 硬编码 300dpi 渲染，却直接使用 `layout.json` 里的任意 dpi 坐标 | `[实测]` 200dpi 生成的 layout 交给 reader，裁图位置错位且**无任何报错**（估算 token 4030 → 2564） | 第 2/4 章：dpi 单一真源 + 校验 |
| P0-3 | 两个不同 schema 共用文件名 `layout.json`（切条配置 vs 页骨架） | `[实测]` `roles --layout examples/layout.json` → `KeyError: 'line_h'`；`reader` → `KeyError: 'questions'` | 第 2 章：`strips.json` 与 `layout.json` 分离，保留旧名兼容 |
| P0-4 | `index` 回填题号无实现，链路在 `readings.json` 处断掉 | `[现状]` README 称「真实题号由读题步骤回填」，代码中无任何回填；`layout` 每页 `index` 从 1 重新开始且**没有 page 字段** | 第 2.7 章：新增 join/回填环节 |
| P0-5 | 判定层归一化缺口会直接判错 | `[实测]` `"x>=3"` vs `"x≥3"` → `False`；`"1，−6，8"` 乱序 → `None`；空答案 + 待人工题 → `False`（判错） | 第 4.3 章：归一化与四态判定 |

### 0.3 分期路线

| 阶段 | 内容 | 验收口径 |
|---|---|---|
| P0（止血） | 能力自检、dpi 校验、schema 字段、退出码 | 第 4.4 节验收表全绿 |
| P1（收敛） | 统一 CLI、workdir 约定、join 回填、examples 双层基线 | 第 5.5 节 CI 命令全绿 |
| P2（成本） | measured 计量修复、缓存、预算闸门、分级路由 | 第 6.7 节试点验收 |

### 0.4 落地状态（v0.2，代码未提交）

5 个 P0 已实现并通过 `python -m exam_scan.selftest` 的 38 条断言（L1 14 条 + L2 24 条，全绿）。
第 1–7 章的 `[现状]` 是改造前的事实陈述，保留作为决策依据；其中的
`examples/layout.json` 已更名为 `examples/strips.json`（`--layout` 参数名保留为弃用别名）。

| P0 | 落地方式 | 验证 |
|---|---|---|
| P0-1 | `capabilities.py`（`require`/`CapabilityMissing`/`EXAM_SCAN_FORCE_MISSING`）；`grade` 入口 fail-fast（退出码 3、不落盘）、`report.json.meta` 记录依赖版本与 `degraded`、`report.md` 顶部横幅；`recover` 惰性导入 sympy，`reader` 入口 `require` | 缺 sympy：退出码 3 且无报告；`--strict=false`：退出码 0 + `degraded=true` |
| P0-2 | `contracts.py:resolve_dpi`；`layout` 渲染 dpi 写入 JSON 并新增 `page`；`reader`/`roles` 默认继承 layout dpi，显式不一致退出码 4 | 200dpi layout + `--dpi 300` → 退出码 4（原先静默错裁） |
| P0-3 | `sheets --strips`（`--layout` 弃用告警）；`contracts.load_strips/load_layout` 校验 schema | 旧别名可跑并告警；strips 误交 roles → 退出码 4（原先 `KeyError`） |
| P0-4 | 新增 `join.py`：`index_map.json` 的 `pages[].offset` + `labels` 回填题号，`pending` 写入 `student.json.skipped`；`grade` 对 `skipped` 判「待人工」；`readings.json` 每项加 `page` | labels 覆盖、跨页 offset、pending 转人工、缺 page 报 4，四条断言 |
| P0-5 | `normalize` 补 `≥ ≤ ≠`；多解改为「先归一化再按 `,;、或` 拆分」；空作答 + 待人工题返回 `None` | 6 条断言（含 `x>=3` vs `x≥3`、全角逗号乱序、`或` 乱序） |

仍未落地（P1/P2，见第 0.3 节与附录 C）：

- 统一 CLI 与 `python -m exam_scan <子命令>` 入口；`doctor` 目前以 `python -m exam_scan.doctor` 提供。
- `layout/slots/roles/answer_grid/sheets/deck/verify` 缺 `cv2/numpy/pdfium/Pillow` 时仍是导入期
  `ModuleNotFoundError`（退出码 1）；只有 `sympy`/`pptx` 走退出码 3。
- `readings.json` 两种 schema（`--batch` 缺 `slot`/`readings`）、`per_slot` 未累加 `usage`（D-08/D-09）。
- 末题 `block_box` 到页底导致 `scratch` 不可达（D-13）；锚点窄字阈值未参数化（D-15）。
- `verify.py` 的验算用例仍为硬编码（D-16）。

---

## 1. 现状梳理

### 1.1 仓库与早期快照的差异

`[实测]` `diff -q` 结果：`sheets.py`、`grade.py`、`verify.py`、`deck.py`、`__init__.py` 与 legacy **逐字节相同**；新增 `slots.py`、`layout.py`、`roles.py`、`reader.py`、`recover.py`、`answer_grid.py`；`requirements.txt` 多出 `numpy>=1.24`、`opencv-python-headless>=4.9`；`examples/` 多出 `demo_recover.json`、`demo_crosscheck.json`；README 从 62 行扩到 335 行。

架构含义：

- legacy 只能当**依赖差异与历史对照**，不能当并行维护目标。任何对 `grade.py` 的改造都只落在主仓库，需在 ADR 中声明「legacy 不再跟随」。
- 新增的 6 个模块里，5 个（`slots/layout/roles/reader/answer_grid`）依赖 `numpy + opencv-python-headless`，`recover` 只依赖 `sympy`；而 `sheets/grade/verify/deck` 不需要 OpenCV。依赖必须**分层**，否则「只批改 JSON」的用户也要装一整套 OpenCV（见第 3.3 节）。

### 1.2 模块清单

任务描述里的「9 个模块」是 `sheets、slots、layout、roles、reader、recover、grade、deck、verify`。`[现状]` 仓库实际有 **10 个可执行模块**，README 的「目录结构」也列了 10 个，多出的 `answer_grid` 是选择题答案表的分支，不能漏。

| 模块 | 入口 | 主要参数 | 输入 | 产出 | 第三方依赖 |
|---|---|---|---|---|---|
| `sheets` | `python -m exam_scan.sheets` | `--pdf` `--layout` `--out` `--per-sheet=3` | PDF + **切条配置** | `out/sheets/p{n}_sheet{i}.jpg` + stdout 路径 | pypdfium2, Pillow |
| `slots` | `python -m exam_scan.slots` | `--pdf` `--page=1` `--dpi=300` `--out=out/slots.png` | PDF | 仅 overlay PNG + stdout 槽位列表（**无 JSON**） | pypdfium2, numpy, cv2 |
| `layout` | `python -m exam_scan.layout` | `--pdf` `--page` `--dpi=300` `--out=out/layout.json` `--overlay` | PDF | **页骨架 JSON** + overlay PNG | pypdfium2, numpy, cv2 |
| `roles` | `python -m exam_scan.roles` | `--pdf` `--page` `--dpi` `--layout`（必填）`--out=out/roles.json` `--overlay` | PDF + 页骨架 JSON | 角色 JSON + overlay | pypdfium2, numpy, cv2 |
| `answer_grid` | `python -m exam_scan.answer_grid` | `--pdf` / `--selftest` `--page` `--dpi` `--out=out/answer_grid.json` `--overlay` | PDF | 答案表位置 JSON + overlay | pypdfium2, numpy, cv2 |
| `reader` | `python -m exam_scan.reader` | `--case` 或 `--pdf`+`--layout`；`--page` `--dump=out/crops` `--sheet` `--batch` `--limit` `--report=out/cost.json` `--out=out/readings.json` | PDF + 页骨架 JSON（或裁决样例） | `readings.json` + `cost.json` + 裁图 | pypdfium2, numpy, cv2；**sympy（经 grade/recover）** |
| `recover` | `python -m exam_scan.recover` | `--case`（必填）`--out`（默认不写） | 反解样例 JSON | stdout + 可选 JSON | sympy |
| `grade` | `python -m exam_scan.grade` | `--key` `--student`（必填）`--out` `--json` `--pptx` | 答案库 + 学生作答 JSON | `report.md` / `report.json` / 可选 `report.pptx` | sympy（正常路径）；python-pptx（仅 `--pptx`） |
| `deck` | `python -m exam_scan.deck` | `--bank` `--out`（必填） | 题库 JSON | `answers.pptx` | python-pptx |
| `verify` | `python -m exam_scan.verify` | `--bank`（可选，仅打印条数） | 无（内置用例） | stdout；失败 `SystemExit(1)` | sympy |

`[现状]` 三个共性问题：

1. 每个模块自带 `argparse`，参数命名不一致（`--out` 在不同模块里分别是「目录」「PNG」「JSON」，`reader` 里同时存在 `--out/--dump/--report`）。
2. 默认输出路径写死 `out/...`，隐含「在同一 cwd 下顺序执行」。
3. 默认值即契约：`--dpi` 默认 300 出现在 `slots/layout/roles/answer_grid`，但 `reader` 直接把 300 写进代码（`exam_scan/reader.py:392`），`layout` 又把自己的 dpi 写进 JSON——三处真源。

### 1.3 实际链路（现状）

```
试卷 PDF
├─ sheets ──(examples/layout.json：切条配置)──► out/sheets/*.jpg         ← 只给人看/给模型批量看
├─ answer_grid ──► out/answer_grid.json                                  ← 产物无消费者
├─ layout ──► out/layout.json                                            ← 唯一被 reader 读的产物
│                ├─ roles ──► out/roles.json                             ← 产物无消费者
│                └─ reader ──► out/readings.json + out/cost.json         ← 产物无消费者
│                                   ╎
│                                   ╎ 人工：layout.index → 真实题号；槽位 → 题号；判定 pending → 人工
│                                   ▼
└─ (人工转写) student.json ─┐
   demo_key.json ───────────┴─ grade ──► report.md / report.json / report.pptx
```

`[现状]` 模块间**唯一的代码级依赖**是 `reader` 内部 `from .grade import same_answer` 与 `from .recover import recover`（`exam_scan/reader.py:19-20`）。其余全部是「文件约定」。这带来两个直接后果：

- `reader` 在**导入时**就要求 `sympy`（`recover.py:13` 顶层 `import sympy`），因此「只想跑读数」也要装符号计算库；缺它时 `reader --case` 直接 `ModuleNotFoundError`。
- `grade` 的输入只能来自人工转写的 `student.json`，`readings.json` 的结构与 `student.json`（`items[{n,a}]`）完全不同，中间没有任何转换器。

`[实测]` 反面证据：`roles --layout examples/layout.json` 抛 `KeyError: 'line_h'`，`reader` 抛 `KeyError: 'questions'`——因为 `examples/layout.json` 是**切条配置**，不是页骨架。两个 schema 同名，是这个仓库最容易踩的坑。

### 1.4 跨模块契约（以代码与 examples 为准）

#### 1.4.1 两种名为 `layout.json` 的文件

`[现状]` **切条配置**（`examples/layout.json`，消费者 `sheets`）：

```json
{"dpi": 400, "x0_ratio": 0.045,
 "pages": {"1": {"x1": 0.75, "strips": [[168, 520], [510, 862]]}}}
```

约束（`exam_scan/sheets.py:34-52`）：`strips` 的 `[[y0,y1], ...]` 按 **200dpi** 标定，运行时乘 `k = dpi/200`；`x1` 为右边界比例；页码是**字符串键**；相邻条带建议 2%–4% 重叠。

`[现状]` **页骨架**（`layout` 子命令输出，消费者 `roles`/`reader`）：

```json
{"source": "page.pdf", "dpi": 300, "size": [2481, 3508], "line_h": 140, "margin": 208,
 "questions": [{"index": 1, "y": 445,
                "stem_box": [198, 435, 2481, 641],
                "block_box": [198, 435, 2481, 579],
                "slots": []},
               {"index": 2, "y": 585, "...": "...",
                "slots": [{"x0": 283, "y": 637, "x1": 568}]}],
 "slots": [{"question": 2, "x0": 283, "y": 637, "x1": 568},
           {"question": 5, "x0": 283, "y": 1197, "x1": 568}]}
```

`[实测]` 上述数值来自本次合成的 A4@300dpi 页面（`layout` 输出：行距 140、左边距 208、锚点 8 个、槽位 2 个）。它同时暴露了三个契约事实：

| 字段 | 生成规则（代码位置） | 约束 |
|---|---|---|
| `index` | `k + 1`（`layout.py:91`） | 每页**从 1 重新开始**，且 JSON **没有 `page` 字段**；多页卷子无法区分 `index=1` 的哪一页 |
| `stem_box` | `[margin-10, y-10, W, y+line_h*1.4]`（`layout.py:93`） | 全宽（到页右边界），含本题首行 |
| `block_box` | `[margin-10, y-10, W, next_y-6]`（`layout.py:94`） | 全宽；**最后一题到页底** |
| `slots`（题内） | 归属规则 `q.y <= s.y + 6` 取**最后一个**满足的题（`layout.py:99-104`） | 槽位在首个锚点上方时 `question = 0`（无归属） |

#### 1.4.2 `block_box` 的真实语义与边界

`[现状]` `block_box` 是「题块」，唯一消费者是 `roles` 的 process 判定（`roles.py:108-111`）：连通块中心落在 `block_box` 内且不在印刷行内 → `process`。

`[实测]` 相邻锚点间距 140px 时，题块高 = 144px（`y-10` 到 `next_y-6`）；**最后一题题块高 1947px**（一直到页底 3508）。后果：最后一个锚点以下的任何笔迹都会被判成「最后一题的解题过程」，`scratch`（草稿）角色在页面下半部分**实际不可达**。这与 README「题块外、页边 → 草稿，忽略」的预期不符。

`[建议]` 约束补一条：`block_box` 下界不超过 `y + line_h * 1.4 * n_行` 或引入 `page_bottom_margin`；至少把「最后一题到页底」写进文档并加断言。

#### 1.4.3 `slots` 的真实字段与判定顺序

`[现状]` 槽位是结构线检测的产物（`slots.py:20-33`）：

```python
@dataclass
class Slot:
    x0: int; y: int; x1: int
    kind: str = ANSWER          # answer / fraction / radical / unknown
    def box(self, top_pad=34, bottom_pad=10):
        return self.x0 - 4, self.y - top_pad, self.x1 + 4, self.y + bottom_pad
```

约束链（顺序不可换，`slots.py:111-135`）：

1. 结构线候选：`w >= 70`、`h <= 6`、填充率 `area/(w*h) >= 0.55`（`detect_rules`）。
2. 分型（`classify_line`，阈值是硬编码绝对值）：根号 `up<0.05 & dn>0.10 & hook>0.10` → 答案线 `up>0.035 & dn<0.045` → 分数线 `up>0.10 & dn>0.10`。
3. 过滤：标题线（密度>0.55 且覆盖>0.85）、词内强调线（右侧同行字高 > 0.30×行距）。
4. 合并：`|Δy| <= 6` 且水平间距 `<= 40`（`merge_gap=40, y_tol=6`）。
5. `layout` 再给每个槽位分配 `question`。

`[实测]` 合成页上槽位全部被正确定位并归属（`y=637 → 第 2 题`、`y=1197 → 第 5 题`）；`slots` 子命令单独运行时输出 2 条。

`[实测]` 已知敏感点：`detect_anchors` 的「窄字」条件是 `8 <= w <= 26` 且 `0.26*line_h <= h <= 0.58*line_h`（`layout.py:43`）。本次合成页的数字字形宽 12–27px、高 36–37px（`line_h=140` → 高度下界 36.4px，正好压线）：宽 27px 的那个数字被排除，两位数的「10」又因串宽 >52 被排除，10 行最终只识别出 8 个锚点。真实卷 300dpi 数字通常在 26px 以内，但这个阈值对 dpi、字体、字号都极敏感，属于**必须参数化**的隐性契约。

#### 1.4.4 槽位裁图的三套膨胀常数

`[实测]` 同一个「答案书写区」在三处被定义了三次，数值互不相同：

| 位置 | 左 | 上 | 右 | 下 |
|---|---|---|---|---|
| `slots.Slot.box()` | `x0-4` | `y-34` | `x1+4` | `y+10` |
| `roles.detect_roles` 槽位框 | `x0-8` | `y-44` | `x1+8` | `y+12` |
| `reader.extract_crops` | `x0-60` | `_answer_top(...)` 动态 | `x1+140` | `y+16` |

三者都「有道理」（roles 只需包围、reader 需容纳写出横线两端的字），但没有单一函数、没有文档、没有测试。任何一处调整都会静默改变下游行为。`[建议]` 抽出 `slot_crop(slot, purpose)` 统一三处，或至少把三组常数写进契约表并加断言。

#### 1.4.5 `index` 回填题号：现状是「没有」

`[现状]` `layout.py:5-7` 的注释写着「输出的是有序 index，真实题号由读题步骤回填」，`reader` 输出的也是 `question = layout.index`（`reader.py:174`、`446`）。

`[实测]` 全仓库搜索「回填 / backfill / label / 真实题号」：**没有任何实现**。缺的是三件事：

1. 页内 `index` → 卷内真实题号的映射（尤其多页：`index` 每页重置，`layout.json` 连 `page` 都不存）。
2. `readings.json`（`[{question, slot, verdict, value}]`）→ `student.json`（`{items:[{n,a}]}`）的转换。
3. `pending` 读数 → 「待人工」的显式传递（`grade` 只认字符串，没有「读数不可信」这个输入通道）。

#### 1.4.6 `readings.json` 有两种形状

`[实测]` 由代码路径可直接确认：

| 模式 | 结构 | 位置 |
|---|---|---|
| 逐槽（`--batch` 未开） | `{question, slot, readings:[{value,kind,confidence,model,usage}], verdict, value, reason}` | `reader.py:174-175` |
| 拼图（`--batch`） | `{question, verdict, value, reason}` —— **无 `slot`、无 `readings`** | `reader.py:446` |

同一个文件名两种 schema，且都没有 `mode`/`dpi` 字段。消费者一旦按逐槽结构写，切到拼图模式就 `KeyError`。

#### 1.4.7 其余 JSON 契约

| 文件 | 结构 | 生产者 → 消费者 | 约束 |
|---|---|---|---|
| `demo_key.json` | `{title, items:[{n,type,q,a,points,note}]}` | 人工 → `grade`/`deck` | `points` 缺省 2（`grade.py:114`）；`total` 由 key 求和 |
| `demo_student.json` | `{items:[{n,a}]}` | 人工/转写 → `grade` | 缺题按空字符串处理 |
| `demo_bank.json` | `{title,subtitle,meta,per_slide,items:[{n,type,q,a,note}],notes:[[head,body]]}` | 人工 → `deck`/`verify` | `type` 缺省 `fill` |
| `demo_recover.json` | `{constraints:[str], candidate, symbol}` | 人工 → `recover` | `symbol` 缺省 `s` |
| `demo_crosscheck.json` | `{question, primary:{value,type,confidence}, secondary:{...}, constraints, student}` | 人工 → `reader --case` | 只用 `primary/secondary/constraints` |
| `report.json` | `{rows:[{n,q,key,stu,points,status,note}], earned,total,wrong,pending}` | `grade` → 无 | `status ∈ {正确,错误,待人工}` |
| `roles.json` | `{summary:{role:count}, roles:[{role,question,slot,bbox,area,fill}]}` | `roles` → **无** | `role ∈ {answer,process,scratch,scribble,printed,mark?}` |
| `answer_grid.json` | `{table:{y_top,y_mid,y_bottom}, row_height, median_height, columns:[{index,question,in_box,out_box,crop,has_in,has_out,void,height,source,note}]}` | `answer_grid` → **无** | `source ∈ {in,out,pending,empty}` |

#### 1.4.8 隐性契约汇总

| 隐性契约 | 现状 | 风险 |
|---|---|---|
| 坐标空间 = 渲染 dpi | `layout` 写入 `dpi`，`reader` 硬编码 300 渲染且不读 `layout["dpi"]` | `[实测]` 200dpi layout + reader → 错裁、无报错 |
| JSON 编码 | 全部 `ensure_ascii=False, indent=2` | 低 |
| 输出目录 | 多数模块自动 `makedirs`；`grade --json` **不创建**目录 | `[实测]` `FileNotFoundError` |
| stdout 文案 | 中文、含数字（「得分 11/18」） | 事实上是人机共用接口，回归可断言 |
| 单页假设 | `layout/roles/slots/answer_grid/reader` 都只处理一页 | 无批量循环、无页号字段 |

---

## 2. 统一 CLI / 入口设计

### 2.1 目标与不变量

`[建议]` 四条硬约束：

1. **契约只增不改**：现有 JSON 字段一个不动，只允许新增可选字段；所有消费者必须容忍未知字段（现状全部是 `dict.get`，天然满足）。
2. **旧入口不失效**：`python -m exam_scan.grade` 等 10 个现有写法在改造后仍可用（薄 shim，直接调用改造后的 `main()`）。
3. **不引入新依赖**：CLI 用标准库 `argparse` 子解析器，不引入 click/typer（保持「venv + requirements.txt」的安装路径不变）。
4. **同一函数只实现一次**：CLI 调用模块内的纯函数（`build_layout` / `detect_roles` / `extract_crops` / `grade` / `build`），不再写第二套逻辑，也不通过 `subprocess` 互相调用。

### 2.2 子命令划分

`[建议]` 新增 `exam_scan/cli.py`（子命令实现）与 `exam_scan/__main__.py`（入口），入口 `python -m exam_scan <子命令>`：

| 子命令 | 复用函数 | 必需参数 | 主要产物 | 说明 |
|---|---|---|---|---|
| `doctor` | 新增 `capabilities.check_all()` | — | stdout 报告 | 依赖/配置/平台自检，退出码 3 |
| `layout` | `layout.build_layout` | `--pdf` | `layout.json` + `layout.png` | 单页 → 页骨架 |
| `slots` | `slots.detect_slots` | `--pdf` | `slots.png` | 只调试结构线时用 |
| `roles` | `roles.detect_roles` | `--pdf --layout` | `roles.json` + png | |
| `grid` | `answer_grid.resolve` | `--pdf` | `grid.json` + png | 选择题答案表 |
| `read` | `reader.extract_crops / read_slots / read_page` | `--pdf --layout` 或 `--case` | `readings.json`、`cost.json`、`crops/` | `--dump` 时离线 |
| `strips` | `sheets.build_sheets` | `--pdf --strips` | `sheets/*.jpg` | 原 `sheets`，输入改名 `--strips` |
| `grade` | `grade.grade` | `--key --student` | `report.md/json/pptx` | |
| `join` | `[建议] 新增 backfill()` | `--readings --index-map` | `student.json` | **补齐 P0-4 断点** |
| `recover` | `recover.recover` | `--case` | stdout / json | |
| `deck` | `deck.build` | `--bank` | `answers.pptx` | |
| `verify` | `verify.check_demo` | — | stdout | 失败退出码 1 |
| `selftest` | `[建议] 新增 selftest.run()` | — | PASS/FAIL 表 | 第 5 章基线 |

保留旧名映射：`sheets → strips`（`sheets` 作为别名继续可用）。

### 2.3 共享参数

`[建议]` 统一到 5 组，子命令按需挂载：

| 组 | 参数 | 默认 | 说明 |
|---|---|---|---|
| 输入 | `--pdf` `--page`（1 起）`--dpi` | `--page 1` `--dpi 300` | **dpi 唯一真源**，写入/校验 `layout.json` |
| 中间产物 | `--layout` `--roles` `--readings` `--grid` `--index-map` `--key` `--student` `--bank` `--case` | — | 显式路径，不再依赖「约定同目录」 |
| 输出 | `--workdir out` `--out` `--json` `--overlay` `--report` | `out/` | `--workdir` 只影响默认值，显式路径优先 |
| 行为 | `--dry-run` `--limit N` `--max-calls N` `--fail-on-pending` `--strict`（默认开） | — | `--strict` 关闭才允许降级 |
| 诊断 | `--log-level` `--version` `--print-contract` | `info` | `--print-contract` 打印本子命令的输入/输出契约 |

命名冲突消解：`reader` 现有的 `--out`（readings）与 `--dump`（裁图）保留语义不变；`sheets` 的 `--layout` 改为 `--strips`，旧名继续接受但打印弃用提示（不改变行为）。

### 2.4 数据流与 workdir 约定

`[建议]` 统一产物布局，路径可由 `--workdir` 前缀生成（默认与现状 `out/` 一致，不破坏既有脚本）：

```
out/
  strips.json          # 切条配置（人工标定，或 strips --init 生成骨架）
  layout.json          # 页骨架（layout）
  roles.json           # 笔迹角色（roles）
  grid.json            # 选择题答案表定位（grid）
  readings.json        # 读数与裁决（read）
  cost.json            # 成本报表（read --report）
  student.json         # 回填后的学生作答（join）
  report.md / report.json / report.pptx
  crops/ sheets/ preview/
```

数据流（统一 CLI 版）：

```
              ┌─ grid ─────────────┐
PDF ── layout ┼─ roles             │
              └─ read ── readings ─┴─ join ─ student ─┐
                                                       ├─ grade ── report.{md,json,pptx}
examples/demo_key.json ────────────────────────────────┘
PDF ── strips ── sheets/*.jpg（给模型批量读，或人工核对）
```

### 2.5 兼容实现方式

`[建议]` 每个模块保留 `main()`，内部改为调用 CLI 的实现函数：

```python
# exam_scan/grade.py（改造示意，签名与产物契约不变）
def main(argv=None):
    from .cli import dispatch          # 循环导入由函数内 import 规避
    return dispatch("grade", argv)
```

`python -m exam_scan.grade --key ...` 与 `python -m exam_scan grade --key ...` 走同一条代码路径，产物完全一致。这样既收敛了口径，又保证 README 里 335 行的既有命令全部有效。

### 2.6 退出码约定

`[建议]` 退出码是「机器可判定」的关键，纳入回归断言：

| 码 | 含义 | 示例 |
|---|---|---|
| 0 | 成功 | — |
| 1 | 断言失败 | `verify` 验算失败、`selftest` 不通过 |
| 2 | 参数错误（argparse 默认） | 缺 `--key` |
| 3 | 依赖缺失或配置无效 | 缺 sympy；`QWEN_API_KEY` 有值但 `BASE_URL` 为空 |
| 4 | 契约/输入校验失败 | `layout.json` 缺 `dpi`；dpi 不一致；strips schema 传给 layout 消费者 |
| 5 | 存在未决 `pending`（仅 `--fail-on-pending`） | 批改前人工复核闸门 |

### 2.7 补齐 P0-4：`join` 子命令与 index 回填

`[建议]` 不改 `layout.json` 与 `readings.json` 的结构，新增一层转换：

```
python -m exam_scan join --readings out/readings.json \
                        --index-map examples/index_map.json \
                        --out out/student.json
```

`index_map.json`（新增文件类型，最小形态）：

```json
{"pages": {"1": {"offset": 0}, "2": {"offset": 20}},
 "labels": {"1": {"3": 4, "7": 8}}}
```

规则：

1. `n = offset(page) + index`；`labels` 用于题号不连续或跳号时覆盖。前置条件：`readings.json` 目前**没有 `page` 字段**（1.4.1 已指出），因此 `read` 需新增可选 `page`（只增不改），或由 `join --page` 参数指定本次处理的页。
2. 只接受 `verdict ∈ {agree, resolved}` 的读数写入 `a`；`single` 写入并标注 `"confidence": "single"`；`pending` **不写**，改为 `student.json` 的 `skipped:[{n, reason}]`。
3. `grade` 对 `skipped` 中的题直接判「待人工」，与「宁可少判，不可错判」的原则一致（对应 P0-5 的第四态）。

约束：`student.json` 仍保持 `{items:[{n,a}]}` 为主结构，新增 `skipped` 为可选字段，旧消费者不受影响。

---

## 3. 依赖与配置管理

### 3.1 PEP 668 的事实

`[实测]` 本机 `/usr/lib/python3.13/EXTERNALLY-MANAGED` 存在，`python3 -m pip install sympy` 被拒绝：

```
error: externally-managed-environment
× This environment is externally managed
...
hint: See PEP 668 for the detailed specification.
```

`[实测]` 系统 Python 里 6 个依赖**一个都没有**（`sympy/cv2/numpy/PIL/pptx/pypdfium2` 全部 `ModuleNotFoundError`）。这意味着 README 的 `pip install -r requirements.txt` 在本机直接失败——安装章节必须改写。

### 3.2 venv 流程（唯一推荐路径）

```bash
python3 -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install -r requirements.txt

.venv/bin/python -m exam_scan doctor          # 装完立刻自检
.venv/bin/python -m exam_scan.grade --key examples/demo_key.json \
                     --student examples/demo_student.json \
                     --out out/report.md --json out/report.json
```

`[现状]` `.gitignore` 已包含 `.venv/`、`venv/`，无需改动。`[建议]` 文档里统一用 `.venv/bin/python` 显式路径，避免「忘了 activate」导致又回到系统 Python（正是 9/18 事故的触发方式）。

### 3.3 依赖分层与锁定

`[现状]` `requirements.txt` 只有下限、无上界：

```
pypdfium2>=4.30  Pillow>=10.0  sympy>=1.12  python-pptx>=1.0
numpy>=1.24      opencv-python-headless>=4.9
```

`[实测]` 本次安装到的版本（建议作为首个 lock 基线）：`sympy==1.14.0`、`numpy==2.5.3`、`opencv-python-headless==4.13.0.92`、`pypdfium2==5.15.2`、`pillow==13.0.0`、`python-pptx==1.0.2`、`mpmath==1.3.0`。

`[建议]` 分三层，保持 `requirements.txt` 仍可一把装全（不破坏现有安装命令）：

| 层 | 包 | 使用模块 | 缺失时的后果（现状） |
|---|---|---|---|
| core | `pypdfium2`、`Pillow` | `sheets` | 无法渲染 PDF |
| judge | `sympy` | `grade`、`recover`、`verify`、`reader` | **静默降级**，11/18 → 9/18 |
| imaging | `numpy`、`opencv-python-headless` | `slots`、`layout`、`roles`、`answer_grid`、`reader` | 导入即失败（显式） |
| report | `python-pptx` | `deck`、`grade --pptx` | 半份产物后崩溃 |

配套：

- `requirements.lock`：`pip freeze` 产物，用于「回归基线可复现」（第 5 章）。
- `[建议]` `pyproject.toml`：`[project] name="exam-scan-pipeline"` + `optional-dependencies = {imaging=[...], vlm=[], report=["python-pptx"], all=[...]}`，让 `pipx install .` 可用。若不做打包，至少补 `--print-contract` 与 doctor，两者不依赖打包。

### 3.4 reader 的配置

`[现状]` `Reader.from_env(prefix)`（`reader.py:74-83`）只看 `{PREFIX}_API_KEY`：

```
QWEN_API_KEY / QWEN_BASE_URL / QWEN_MODEL
DOUBAO_API_KEY / DOUBAO_BASE_URL / DOUBAO_MODEL
```

`[现状]` 缺 `BASE_URL` 或 `MODEL` 时**不报错**：`base_url=""` → 请求 `"/chat/completions"` → `URLError` → 返回 `kind="unreadable"` → 裁决 `pending`。表现是「读完一页全是待核」，不是崩溃。`[建议]` doctor 与 `Reader.from_env` 均校验：KEY 有值而 URL/MODEL 为空 → 退出码 3，中文提示缺哪个变量。

配置载体：只用环境变量（不引入 `.env` 解析，避免新增依赖）。密钥只存在于进程环境，不写入 `cost.json`/`report.json`/run 记录。

### 3.5 `dry_run` 退化路径

`[现状]` 无 Key 时 `reader` 走 `_estimate`（`reader.py:323-342`）：按 `784 px/token`、`prompt 320 token/次`、`routes=2` 估算，`meter["mode"]="dry_run"`，并写入 `assumption` 字段说明假设；有 Key 时 `mode="measured"`，`prompt_tokens/completion_tokens` 取自 API `usage`。

这已经是「退化留痕」的正确雏形，`[建议]` 推广到所有可能降级的模块（见 4.3），并补两处：`readings.json` 也带 `mode`；`per_slot` 模式累加 usage（现状见 6.5）。

---

## 4. 依赖自检与显式报错

### 4.1 缺陷复现（P0-1）

`[实测]` 同一份 `examples/demo_key.json` + `examples/demo_student.json`：

| 环境 | 命令 | 输出 |
|---|---|---|
| 系统 Python（无 sympy） | `python3 -m exam_scan.grade ...` | `得分 9/18　错误 3 题　待人工 0 题`；报告第 2 题行：结果「错误」，学生答案 `(x−2)(x+2)`，标准答案 `(x+2)(x−2)` |
| venv（sympy 1.14.0） | `.venv/bin/python -m exam_scan.grade ...` | `得分 11/18　错误 2 题　待人工 0 题`，`pptx 3 slides` |

README 写的是 11/18。两个环境**退出码都是 0**，报告结构完全一致，分数差 2 分、错题差 1 题。

### 4.2 根因链（代码级）

1. `grade._to_sympy`（`grade.py:36-54`）用 `try: import sympy ... except Exception: return None` 把「缺依赖」和「表达式解析失败」混为一谈，统一返回 `None`。
2. `same_answer`（`grade.py:99-106`）拿到 `es is None and ek is None`，跳过符号比较，落到最后一行 `return False`——**判错**，而不是「无法判定」。
3. 更深一层：`reader.arbitrate`（`reader.py:148`）用 `same_answer(a.value, b.value) is True` 判「两路一致」。缺 sympy 时等价写法不再相等 → 两路「不一致」→ 无 constraints 时直接 `pending`。表现为**覆盖率下降**（把可判的题变成待核），同样无声无息。
4. `reader` 顶层 `from .recover import recover`（`reader.py:20`）+ `recover.py:13` 顶层 `import sympy`，使 `reader` 在缺 sympy 时硬崩：`[实测]` `python3 -m exam_scan.reader --case examples/demo_crosscheck.json` → `ModuleNotFoundError: No module named 'sympy'`。

同一个缺失，在 `reader` 处是崩溃、在 `grade` 处是错分——**不一致的失败语义**本身就是架构缺陷。

### 4.3 设计：能力自检 + 显式失败 + 产物留痕

`[建议]` 新增 `exam_scan/capabilities.py`（约 60 行，无新依赖）：

```python
CAPS = {                       # 名称: (导入名, 受影响模块)
    "sympy":    ("sympy",  "grade/recover/verify/reader"),
    "cv2":      ("cv2",    "layout/roles/slots/grid/read"),
    "numpy":    ("numpy",  "layout/roles/slots/grid/read"),
    "pdfium":   ("pypdfium2", "layout/roles/slots/grid/read/strips"),
    "pptx":     ("pptx",   "deck/grade --pptx"),
}

class CapabilityMissing(RuntimeError):
    def __init__(self, name, hint): ...

def require(*names) -> None:          # 缺失即抛，附带安装提示
    ...

def check_all() -> list[dict]:        # doctor 用：[(name, version, ok, hint)]
    ...
```

四条规则：

**规则 1（导入期探测、调用期抛错）**：`grade.py` 顶部改为

```python
try:
    import sympy as sp
    _SYMPY = sp
except ImportError:
    _SYMPY = None
```

`_to_sympy` 在 `_SYMPY is None` 时**抛 `CapabilityMissing("sympy")`**，而不是返回 `None`；真正的「表达式不合法」仍返回 `None`。这样 `same_answer` 的三态语义（`True/False/None`）保持不变，但「能力缺失」不再伪装成 `False`。

**规则 2（入口 fail-fast）**：每个 CLI 入口先 `require(*needed)`，缺失时 stderr 打印中文提示并 `SystemExit(3)`，**不进入批处理、不产出半份报告**。`grade` 需要 `sympy`；`grade --pptx` 额外需要 `pptx`；`read` 需要 `cv2/numpy/pdfium/sympy`；`strips` 只需 `pdfium/Pillow`。

**规则 3（产物留痕）**：`report.json` 增加可选 `meta` 字段（只增不改）：

```json
"meta": {"tool": "0.1.0", "python": "3.13.5", "capabilities": {"sympy": "1.14.0", "cv2": "4.13.0"},
         "degraded": false, "degraded_reasons": []}
```

`degraded=true` 时 `report.md` 顶部插入醒目横幅（「本次判定未启用符号等价，等价写法会被判错」）。这一条是「防止看似正常」的最后一道闸。

**规则 4（管线级闸门）**：`selftest` 内置两条硬断言——`same_answer("(x−2)(x+2)", "(x+2)(x−2)") is True`、样例总分 `== 11`。在缺 sympy 的环境里这两条必然失败，CI 直接红。

**规则 5（判定层归一化补齐，对应 P0-5）**：这三处与「依赖」无关，但同属「静默判错」，一并修：

| 位置 | 现状 | 修改 | 依据 |
|---|---|---|---|
| `normalize`（`grade.py:21-33`） | 不处理 `≥ ≤ ≠`，而 `reader` 的 prompt 要求模型输出 `>= <=` | 增加 `≥→>=`、`≤→<=`、`≠→!=` 映射（`!=` 在 `_to_sympy` 的关系符拦截里已有分支） | D-05 |
| 多解拆分（`grade.py:78-79`） | 在**原始串**上按 `[、,;；]` 拆分，不含全角逗号与「或」 | 先 `normalize` 再按 `[,;、或]` 拆分，集合比较 | D-06 |
| 待人工 + 空作答（`grade.py:73-76`） | 返回 `False`（判错） | 返回 `None`（待人工）；只有「空白 + 普通题」才判错 | D-07 |

三条都要落成 L1 断言（附录 B B20 的探针即为其雏形），否则修完仍无回归保护。

### 4.4 可验证验收

`[建议]` 验收表（全部为可复制命令）：

| # | 命令 | 期望 |
|---|---|---|
| 1 | `python3 -m exam_scan.grade --key ... --student ...`（系统 Python） | 退出码 **3**；stderr 含 `缺少依赖 sympy`；**不生成** `report.md` |
| 2 | `.venv/bin/python -m exam_scan grade ...` | 退出码 0；`得分 11/18`；`report.json.meta.degraded == false` |
| 3 | `.venv/bin/python -m exam_scan doctor` | 各依赖 `[ok]` + 版本；有 Key 无 URL 时该项 `[fail]` |
| 4 | 人为 `mv .venv/lib/.../sympy /tmp/` 后跑 `selftest` | 退出码 1，两条断言 FAIL，错误信息指向 sympy |
| 5 | `grade --strict=false`（显式降级） | 退出码 0，但 `degraded=true` + md 横幅 + `degraded_reasons:["sympy"]` |

第 5 条是「保留降级能力但必须留痕」的出口，避免有人为了跑通而回退到静默模式。

### 4.5 兼容与迁移

- `same_answer` 签名不变；`grade()` 不变；仅「缺依赖」时的行为从 `False` 变为异常。对批处理 CLI 是 fail-fast，对库调用是可捕获异常——两者都比错分好。
- `reader` 的顶层 `import sympy` 问题：`[建议]` 把 `recover` 改为函数内惰性导入，`reader` 在无 constraints 时不需要 sympy；`read --case` 与 `arbitrate` 的符号路径再 `require("sympy")`。
- legacy 快照不跟随修改，ADR 中注明。

---

## 5. examples / 回归基线

### 5.1 现状与实测矩阵

`[实测]` 6 个 JSON 样例的真实可运行性：

| 样例 | 命令 | 实测输出 | 依赖 Key/网络 | 能否独立跑 |
|---|---|---|---|---|
| `demo_key.json` + `demo_student.json` | `grade` | `得分 11/18　错误 2 题　待人工 0 题`；`report.pptx (3 slides)` | 否 | 可跑（需 sympy；`--pptx` 需 python-pptx） |
| `demo_bank.json` | `deck` | `saved answers.pptx (5 slides)` | 否 | 可跑 |
| `demo_bank.json` | `verify` | `通过: 6　失败: 0` | 否 | 可跑 |
| `demo_recover.json` | `recover` | `状态：unique　结论：match　解：['-2']` | 否 | 可跑 |
| `demo_crosscheck.json` | `reader --case` | `结论：resolved　值：x>=3　理由：反解支持 secondary，驳回 x>=8` | 否 | 可跑（但 reader 顶层依赖 sympy） |
| `layout.json` | `sheets` | 仓库内无 PDF，**无法独立跑** | 否 | 不可跑（它是切条配置，不是 fixture） |

另有 `answer_grid --selftest`：`自测通过 {1:('empty',False), 2:('in',False), 3:('out',True), 4:('out',False), 5:('pending',False)}`——这是仓库里**唯一**不需要外部输入的自测。

### 5.2 为什么 `layout.json` 不能算基线

1. 它是 `sheets` 的**输入配置**，不是任何模块的期望输出；`layout`/`roles`/`reader` 拿到它会 `KeyError`（1.3 节实测）。
2. 它没有配套 PDF，而 PDF 因合规不能入库（README「使用边界」明确不存真实试卷）。
3. 因此 `layout/slots/roles/answer_grid/reader` 这 5 个模块**目前没有任何自动化回归**。

### 5.3 双层基线设计

`[建议]` 把回归拆成「不依赖 PDF」和「依赖合成 PDF」两层，全部可离线、无 Key。

**L1：纯 JSON 层（零 PDF）**

覆盖 `grade / deck / verify / recover / reader --case / answer_grid --selftest`，断言 stdout 片段 + 关键字段投影：

| 断言 | 期望 |
|---|---|
| `grade` 分数 | `earned == 11 and total == 18` |
| `grade` 错题集合 | `[1, 6]`（第 2 题必须判对，这是 sympy 生效的标志） |
| `verify` | `通过 6 / 失败 0`，退出码 0 |
| `recover` | `status == "unique"`, `verdict == "match"` |
| `reader --case` | `verdict == "resolved"`, `value == "x>=3"` |
| `answer_grid --selftest` | 退出码 0 |
| `reader --dump`（无 Key） | `cost.json.mode == "dry_run"`，含 `assumption` |

**L2：合成 PDF 层（无真实试卷）**

`[建议]` 新增 `examples/fixtures/make_fixture.py`，用**纯几何图元**（矩形、线段）生成两页 A4@300dpi：

- `page.pdf`：10 个「题号块 + 题干条 + 2 条答案横线」，用于 `layout → roles → read --dump`。
- `grid.pdf`：6 列答案表 + 划掉/框外重写/双写各一列，用于 `grid` 的四种结论。

关键约束（本次实测得出）：**fixture 必须用矩形/线段画题号，不要用字体渲染**。我用 `cv2.putText` 生成时，字形宽 12–27px、高 36px，其中宽 27px 的那个数字被 `w<=26` 排除，两位数的「10」（串宽 >52）也被排除，10 行只识别出 8 个锚点；换字体后结果在 0/2/8 个锚点之间波动。字体渲染会让「期望输出」随字体与 OpenCV 版本漂移，几何图元（固定宽高的矩形块）则完全可控。

`[实测]` 用同法生成的临时 fixture（未入库）已完整跑通：

| 步骤 | 实测输出 |
|---|---|
| `layout` | `行距 140　左边距 208`、`题号锚点 8 个，答案槽 2 个`；题块高 144，最后一题 1947 |
| `roles` | `printed 58 / answer 2`，第 1 题 2 个 answer bbox 与槽位一致 |
| `read --dump`（无 Key） | `导出裁图 2 组`；`4 次调用，约 4030 输入 token`；写 `cost.json(mode=dry_run)` |
| `grid` | `表线 y=199/269/429　行高=160`，四态齐全：`in` / `out(已划掉取框外)` / `out(格内空白)` / `pending` / `empty` |
| `strips` | `out/sheets/p1_sheet1.jpg`（1 张拼图） |

### 5.4 黄金文件与比对规则

`[建议]` `examples/expected/*.json` 只存**投影字段**，不存全量（避免坐标浮点、`usage`、耗时噪声）：

| 产物 | 比对字段 | 容差 |
|---|---|---|
| `report.json` | `earned,total,[r.n for r in wrong],[r.status]` | 精确 |
| `layout.json` | `line_h`、`len(questions)`、每题的 `index`、`len(slots)`、`slot.question` | 整数精确；`bbox` 允许 ±4px（几何 fixture 可改为精确） |
| `roles.json` | `summary` 的 `answer` 计数、每题 answer 数量 | 精确 |
| `grid.json` | `columns[].source`、`columns[].void` | 精确 |
| `readings.json`（dry_run） | `len()`、`verdict` | 精确 |
| `cost.json` | `mode`、`calls_estimated` | 精确（`*_tokens` 用 ±5%） |

### 5.5 CI 命令清单

```bash
.venv/bin/python -m exam_scan doctor
.venv/bin/python -m exam_scan selftest --layer l1     # 纯 JSON
.venv/bin/python -m exam_scan selftest --layer l2     # 合成 PDF（先跑 fixtures --build）
.venv/bin/python -m exam_scan.answer_grid --selftest
```

`[建议]` 全部只用退出码判定，CI 不解析自然语言输出。

---

## 6. reader 外部服务集成与成本策略

### 6.1 集成形态

`[现状]` 只用标准库 `urllib.request` 直连 OpenAI 兼容端点（`reader.py:97-109`、`278-292`），无 SDK。换供应商只改环境变量；两家（QWEN / DOUBAO）独立读数。prompt 明确要求「读不清返回 `unreadable`，不要给看起来合理的答案」（`reader.py:22-32`）——这是比提高召回更重要的安全设计。

### 6.2 裁决与失败语义

`[现状]` 四态（`arbitrate`，`reader.py:134-163`）：

| verdict | 条件 | 处理 |
|---|---|---|
| `agree` | 两路等价（`same_answer is True`） | 采信 |
| `resolved` | 不一致但 `recover` 反解唯一支持某一路 | 采信该路，驳回另一路 |
| `single` | 只有一路可用（未配第二路 / 另一路失败） | 采信并标记，批改降权 |
| `pending` | 都不可用，或都无支持 | 待核，**不判错** |

`[实测]` `demo_crosscheck`：主路读成 `x>=8`、副路 `x>=3`，约束 `s-3>=0` 反解出 `x>=3` → `resolved`，驳回主路。没有这层，这道题会被判错。

`[现状]` 失败语义：HTTP/解析异常 → `Reading(kind="unreadable", model="qwen:URLError")`，不抛异常；单路异常 → 退化为 `single`/`pending`。

`[建议]` 补 `pending` 的**原因码**（`no_key` / `http_error` / `unreadable` / `conflict` / `unsupported`），并透传到 `readings.json` 与第 2.7 节的 `skipped`。现在只能从 `model` 字段里猜 `qwen:URLError`。

### 6.3 两种路由与成本模型

`[现状]` `--batch` 走拼图（`build_contact_sheet`，4 列 tile 460×150），一页一次调用/路；不开则逐槽调用（每格一次/路）。

`[现状]` `_estimate` 的公式（无 Key 时）：

```
per_slot: calls = crops × routes
          tokens = (Σ(stem_area + answer_area) / 784 + 320 × crops) × routes
batch:    calls = 1 × routes
          tokens = (sheet_area / 784 + 320) × routes
```

`[建议]` 把 `784 px/token`、`320 token/prompt` 提到模块常量并允许环境变量覆盖（不同厂商计费差异大），但**估算值永远只出现在 `dry_run`**。

### 6.4 `dry_run` 与 `measured` 的区分

`[现状]` `cost.json` 字段（`reader.py:416-464`）：

| 字段 | dry_run | measured |
|---|---|---|
| `mode` | `"dry_run"` | `"measured"` |
| `calls` | 0 | 已发生调用数 |
| `prompt_tokens` / `completion_tokens` | 0 | API `usage` 累加 |
| `calls_estimated` / `prompt_tokens_estimated` | 有值 | 无 |
| `assumption` | `"784 px/token, prompt 320 token/次"` | 无 |
| `per_crop_prompt_tokens` | 无 | 有 |
| `class_40_extrapolation` | 无 | 有 |
| `readers` / `route` / `crops` | 有 | 有 |

`[建议]` 三条加固：

1. `readings.json` 顶层也写 `mode`（避免别人把 dry_run 的 `pending` 当真实读数）。
2. `mode` 取值只允许两态，新增 `partial`（部分调用失败）时必须显式出现，禁止用 0 掩盖失败。
3. `measured` 必须以 `usage` 为准；厂家不返回 `usage` 时写 `usage_missing: true`，不得回退到估算并标成 measured。

### 6.5 现状缺陷（成本口径）

`[实测/代码可见]`

| 编号 | 位置 | 现象 | 影响 |
|---|---|---|---|
| C-1 | `reader.py:448-459` | `per_slot` 模式下 `meter["calls"]` 被赋值，但各 `Reading.usage` **从未累加**，`prompt_tokens` 恒为 0 | 不开 `--batch` 时 `cost.json` 显示 `measured` 但 token 全 0，成本报表失真 |
| C-2 | `reader.py:446` | `batch` 模式结果只有 `{question, verdict, value, reason}`，缺 `slot` / `readings` | 与逐槽 schema 不一致，下游切换模式即 `KeyError` |
| C-3 | `reader.py:409-410` | `--sheet` 把 `contact_sheet.png` 写到 `--out` 的**目录**下，文件名与 `--out` 无关 | 多处产物时易覆盖 |
| C-4 | `reader.py:389` | `from .layout import build_layout` 导入后未使用 | 死代码，易误导 |

### 6.6 成本策略

`[现状]` README 已给出三个杠杆（题干一次解析 ÷40、拼图 ÷5–10、分级 L0/L1/L2 ÷20–30），架构上成立，但**只有第一条在代码里落地**（`layout.json` 复用）。

`[建议]` 按落地成本排序：

1. **试算闸门**（已具备）：`--limit N` + `--report`，先跑 20 格看量级。
2. **预算闸门**（新增）：`--max-calls`，超出即停并写 `partial`，防止一次误跑打满额度。
3. **拼图路由**（已具备）：默认建议 `--batch`，并在 `doctor` 里提示。
4. **本地缓存**（新增）：键 = `sha256(answer_png + stem_png + model)`，落盘 `out/cache/readings.jsonl`。要诚实说明收益边界：同一份卷子重复分析（调参、重跑）能全免；**不同学生的笔迹不同，缓存不能降低「按人计费」的下限**。
5. **分级 L0（新增，性价比最高）**：空槽（`roles` 判为无 answer 且格子全白）直接判「空」，选择题 `grid` 定位后走 4 分类，根本不调 VLM。README 估算这部分占一半以上题量。

不做的事：不做多供应商自动切换/重试风暴（会把成本从「贵」变成「不可控」），失败就如实 `pending`。

### 6.7 试点验收

| 检查 | 口径 |
|---|---|
| 估算可信度 | 同一批 `--limit 20`：`dry_run` 的 `prompt_tokens_estimated` 与 `measured` 的 `prompt_tokens` 同量级（≤2×） |
| 报表真实性 | `measured` 时 `mode=measured`、`prompt_tokens>0`、`per_crop_prompt_tokens` 有值 |
| 裁决覆盖 | `agree+resolved` 占比 ≥ 目标值（首批试点先测基线，不预设指标） |
| 待核比例 | `pending` 全部落在人工队列，且**不进分数** |

---

## 7. 部署与上线路径

### 7.1 环境矩阵

| 环境 | 用途 | 支持级别 |
|---|---|---|
| Linux（当前） | 批处理主路径：layout/roles/read/grid/grade/deck | 一级，全部 CLI 必须可跑 |
| Windows | PPT 预览（`tools/export_preview.ps1` 需 PowerPoint COM） | 二级，可选增强 |
| 无 GPU、无外网 | dry_run 估算、JSON 批改、出答案册 | 一级（`reader` 自动退化为 dry_run） |

### 7.2 上线阶段

| 阶段 | 形态 | 出口条件 |
|---|---|---|
| S0 本机 | venv + `python -m exam_scan`，`out/` 单目录 | doctor + selftest 全绿 |
| S1 单机批处理 | 约定 `--workdir runs/<场次>/`，一次考试一个目录 | L1/L2 回归通过；一份真实卷全流程走完，人工复核 `pending` |
| S2 多人共用 | 同一台机器、按 `runs/<场次>` 隔离；**不做多租户、不做 HTTP 服务** | 有并发写冲突防护（不同 workdir 天然隔离） |
| 不做 | 托管 SaaS、在线判卷 API、长期存学生笔迹 | 合规边界（见 7.4） |

`[建议]` 二分发形态：`pipx install .`（CLI）或 `git clone + venv`（团队内）。当前仓库无 `pyproject.toml`，所以现阶段只能是后者；打不打包不影响架构。

### 7.3 `tools/*.ps1` 的处置

`[现状]` 两个脚本都依赖 Windows：

| 脚本 | 依赖 | 作用 |
|---|---|---|
| `export_preview.ps1` | PowerShell + PowerPoint COM（`New-Object -ComObject PowerPoint.Application`） | 把 pptx 导出 PNG，检查文字溢出 |
| `publish.ps1` | PowerShell + `winget` + `gh` | 首次发布：装 gh → 登录 → 建库 → 推送 |

`[建议]` 三条处置，都不新增 Python 依赖：

1. **预览**：Linux 用 LibreOffice headless 转 PDF，再用已依赖的 pypdfium2 渲染 PNG：

```bash
soffice --headless --convert-to pdf --outdir out/ out/report.pptx
.venv/bin/python tools/export_preview.py --pdf out/report.pdf --out out/preview   # 建议新增，跨平台，~30 行，仅用 pypdfium2
```

`export_preview.ps1` 保留为 Windows 精确路径（COM 渲染与 PowerPoint 一致，能反映真实字体度量）。

2. **发布**：`publish.ps1` 只是 `gh` 的引导包装，Linux 等价：

```bash
gh repo create exam-scan-pipeline --public --source . --remote origin --push
```

`[建议]` 把 `publish.ps1` 在文档里降级为「Windows 便捷脚本」，发布动作以 `gh` 命令为准，避免「只有 Windows 能发版」。

3. **CLI 平台判定**：`doctor` 检测 `sys.platform`，在 Linux 上把两项 ps1 标为 `[skip] 仅 Windows`，**不计入失败**；`selftest` 不调用 ps1，CI 不依赖 PowerShell。

### 7.4 上线前检查清单

```
[ ] .venv 依赖完整，doctor 全绿
[ ] selftest l1 + l2 全绿（含 11/18 与等价因式分解两条硬断言）
[ ] examples 全部样例输出与 expected 一致
[ ] reader 未配 Key 时 cost.json mode=dry_run，配 Key 时 mode=measured 且 token>0
[ ] 一份真实卷跑通：layout → roles → read(limit) → join → grade
[ ] pending 全部进入人工队列，且未计入得分
[ ] 产物目录 runs/<场次>/ 内无密钥、无 base64 图片内联
[ ] 合规：外发裁图前已告知（学生笔迹外发），examples 全为自编题
```

### 7.5 版本与发布

`[现状]` `exam_scan/__init__.py` 只有 `__version__ = "0.1.0"`，无 `pyproject.toml`、无 CHANGELOG、无 tag。

`[建议]` 最小化：保留 `__version__` 单一真源；`doctor` 与 `report.json.meta` 都引用它；打 git tag `v0.1.0`。不引入构建后端，除非确有 `pipx` 安装需求。

---

## 8. 关键架构决策记录（ADR）

> 状态：`现状` = 仓库既有行为，本方案予以确认；`建议` = 本方案新增，待评审。

| ID | 决策 | 理由 | 替代方案与被否原因 | 影响 | 状态 |
|---|---|---|---|---|---|
| ADR-01 | 统一入口用**包级子命令**（`python -m exam_scan <cmd>`），各模块保留 `main()` 作 shim | 335 行 README 的既有命令必须继续可用；shim 零成本 | ① 重写为一个大文件：丢模块边界 ② click/typer：新增依赖 | 所有模块 `main()` 改为 `dispatch` 转调 | 建议 |
| ADR-02 | JSON 契约**只增不改**，消费者容忍未知字段 | 已有 `out/` 产物和外部脚本可能在读；改名会静默破坏 | 引入 v2 schema + 转换器：为一处改动付双份维护 | 新增字段全部可选（`dpi/page/meta/mode/skipped`） | 建议 |
| ADR-03 | 拆分 `layout.json`（页骨架）与 `strips.json`（切条配置） | 同名不同 schema 已实测导致 `KeyError`；这是最易踩的坑 | 保持同名 + 新增 `kind` 字段：读取方仍必须先解析才能判断，错误仍晚 | `sheets --strips`；旧 `--layout` 保留并告警 | 建议 |
| ADR-04 | dpi 单一真源：`layout.json.dpi` 为准，`reader/roles` 读取并**校验** | `[实测]` reader 硬编码 300 与 layout dpi 不一致时静默错裁 | 让 reader 也接受 `--dpi` 参数：仍需人工保证三处一致 | `reader` 增 dpi 校验，不一致退出码 4 | 建议 |
| ADR-05 | 缺能力 **fail-fast**（`CapabilityMissing` + 退出码 3） | 静默降级产出错误分数（9/18 vs 11/18）比崩溃危险得多 | 保持 `None`+警告：警告会淹没在日志里，报告仍然「正常」 | `grade` 无 sympy 不产出报告 | 建议 |
| ADR-06 | 任何降级必须**写进产物**（`mode` / `degraded` / `usage_missing`） | 「看起来正常」是最大的风险源 | 只打日志：产物被转发后日志丢失 | `report.json.meta`、`readings.json.mode` | 建议 |
| ADR-07 | 裁决保留四态，`pending` **不判错**、`single` 降权 | 「宁可少判，不可错判」是仓库既有原则（README 第 9 题 pending 案例） | 二值判定：把不确定强行变成对/错，错判不可追溯 | `grade` 增加第四态输入通道（`skipped`） | 现状确认 + 扩展 |
| ADR-08 | 读数坚持**两路交叉 + 反解裁决**，不做「单模型高置信即采信」 | demo_crosscheck 已证明反解能纠正主路错读 | 单路 + 置信度阈值：置信度由模型自报，不可信 | 每格 2 次调用，成本翻倍（用拼图/分级对冲） | 现状确认 |
| ADR-09 | 成本报表严格区分 `dry_run`/`measured`，measured 只认 API `usage` | 试点决策依赖真实数字，估算当实测会误导扩容判断 | 统一输出一个数：无法区分假设与事实 | 修 `per_slot` 未累加 usage 的缺陷 | 现状确认 + 修复 |
| ADR-10 | examples 双层基线：L1 纯 JSON、L2 **合成几何 PDF**（不入库真实试卷） | 5 个模块目前零回归；真实试卷合规上不能入库 | 只做 L1：layout/roles/grid 永远无回归 | 新增 `examples/fixtures/` 与 `examples/expected/` | 建议 |
| ADR-11 | `tools/*.ps1` 只作 Windows 增强，Linux 用 LibreOffice + pypdfium2 替代 | PowerPoint COM 在 Linux 不存在，不能让发版/预览绑死 Windows | 要求 Windows 机器：把关键路径绑到单一平台 | 新增跨平台 `tools/export_preview.py` | 建议 |
| ADR-12 | 依赖锁定 `requirements.lock` + doctor 记录版本，保留 `requirements.txt` 全量安装 | 「>=" 下限会让不同机器装出不同 sympy/cv2，回归不可复现 | 只锁 `requirements.txt`：与「一把装全」的现有用法冲突 | 两文件并存，README 安装命令不变 | 建议 |

三条需要评审特别确认的：

- **ADR-03 的命名改动**会触及既有命令（`sheets --layout`），虽保留别名，仍是唯一「用户可见」的破坏点。若评审认为不可接受，退化方案是保持文件名不变，仅在 `--print-contract` 与 doctor 中提示 schema 类型，但错误仍会晚到。
- **ADR-05 的 fail-fast** 会把「以前能跑出结果」的场景变成「跑不出来」。这是有意的：错分的代价（家长/学生可见的错误报告）高于跑不出来。
- **ADR-09 的 `partial`/`usage_missing`** 会增加报表字段，需与使用报表做成本决策的人确认口径。

---

## 附录 A：契约字段速查

| 产物 | 顶层字段 | 关键子字段 | 生成者 | 消费者 |
|---|---|---|---|---|
| `strips.json`（现 `layout.json`） | `dpi, x0_ratio, pages` | `pages[p]["x1"]`, `pages[p]["strips"][[y0,y1]]`（200dpi 标定） | 人工 | `sheets` |
| `layout.json` | `source,dpi,size,line_h,margin,questions,slots` | `questions[].index/y/stem_box/block_box/slots[]`；`slots[].question`（0=无归属） | `layout` | `reader` |
| `roles.json` | `summary,roles` | `role,question,slot,bbox,area,fill` | `roles` | 无 |
| `grid.json` | `table,row_height,median_height,columns` | `in_box,out_box,crop,void,source∈{in,out,pending,empty}` | `answer_grid` | 无 |
| `readings.json` | 数组 | 逐槽：`question,slot,readings[],verdict,value,reason`；拼图：仅 `question,verdict,value,reason` | `reader` | 无（建议由 `join` 消费） |
| `cost.json` | `crops,readers,calls,prompt_tokens,completion_tokens,route,mode` | dry_run：`calls_estimated,prompt_tokens_estimated,assumption`；measured：`per_crop_prompt_tokens,class_40_extrapolation` | `reader` | 人 |
| `student.json` | `items[]` | `n,a`（建议新增 `skipped[]`） | 人工 / `join` | `grade` |
| `key.json` | `title,items[]` | `n,type,q,a,points,note` | 人工 | `grade` |
| `bank.json` | `title,subtitle,meta,per_slide,items[],notes[]` | `type∈{fill,solution}` | 人工 | `deck`,`verify` |
| `report.json` | `rows[],earned,total,wrong[],pending[]` | `status∈{正确,错误,待人工}` | `grade` | 人 |

## 附录 B：本次验证记录（可复现）

环境：`.venv`（Python 3.13.5 + 附录 3.3 版本）。合成 fixture 由临时脚本生成，未入库。

| # | 命令 | 实际输出（摘要） |
|---|---|---|
| B1 | `python3 -m exam_scan.grade --key examples/demo_key.json --student examples/demo_student.json ...`（系统 Python，无 sympy） | `得分 9/18　错误 3 题　待人工 0 题`；第 2 题「错误」 |
| B2 | `.venv/bin/python -m exam_scan.grade ... --pptx /tmp/run/report.pptx` | `得分 11/18　错误 2 题　待人工 0 题`；`pptx (3 slides)` |
| B3 | `.venv/bin/python -m exam_scan.verify --bank examples/demo_bank.json` | `bank: ... (6 items)`；`通过: 6　失败: 0` |
| B4 | `.venv/bin/python -m exam_scan.recover --case examples/demo_recover.json` | `状态：unique　结论：match　解：['-2']　学生写：-2` |
| B5 | `.venv/bin/python -m exam_scan.reader --case examples/demo_crosscheck.json` | `结论：resolved　值：x>=3　理由：反解支持 secondary，驳回 x>=8` |
| B6 | `.venv/bin/python -m exam_scan.answer_grid --selftest` | `自测通过：{1:('empty',False),2:('in',False),3:('out',True),4:('out',False),5:('pending',False)}` |
| B7 | `.venv/bin/python -m exam_scan.deck --bank examples/demo_bank.json --out /tmp/run/answers.pptx` | `saved ... (5 slides)` |
| B8 | `python3 -m exam_scan.reader --case ...`（系统 Python） | `ModuleNotFoundError: No module named 'sympy'` |
| B9 | `.venv/bin/python -m exam_scan.layout --pdf /tmp/page.pdf`（合成页） | `行距 140　左边距 208`；`题号锚点 8 个，答案槽 2 个`；题块高 144 / 末题 1947 |
| B10 | `.venv/bin/python -m exam_scan.roles --pdf /tmp/page.pdf --layout ...` | `printed 58　answer 2`；第 1 题 2 个 answer bbox |
| B11 | `.venv/bin/python -m exam_scan.reader --pdf /tmp/page.pdf --layout ... --dump ...` | `导出裁图 2 组`；`4 次调用，约 4030 输入 token`；`cost.json mode=dry_run` |
| B12 | `.venv/bin/python -m exam_scan.answer_grid --pdf /tmp/grid.pdf`（合成表） | `表线 199/269/429　行高 160`；四种 `source` 全部出现（`in` / `out`×2（划掉重写、格内空白）/ `pending` / `empty`） |
| B13 | `.venv/bin/python -m exam_scan.sheets --pdf /tmp/page.pdf --layout /tmp/run/strips.json` | `p1_sheet1.jpg` |
| B14 | `layout --dpi 200` 后交给 `reader`（硬编码 300） | 无报错；裁图错位，估算 token `4030 → 2564` |
| B15 | `.venv/bin/python -m exam_scan.roles --layout examples/layout.json` | `KeyError: 'line_h'` |
| B16 | `.venv/bin/python -m exam_scan.reader --layout examples/layout.json ...` | `KeyError: 'questions'` |
| B17 | `python3 -m pip install sympy` | `error: externally-managed-environment`（PEP 668） |
| B18 | `python3 -m exam_scan.grade ... --pptx ...`（无 python-pptx） | 先打印 `得分 9/18`，随后 `ModuleNotFoundError: No module named 'pptx'` |
| B19 | `.venv/bin/python -m exam_scan.grade ... --json /tmp/nodir/report.json` | `FileNotFoundError: /tmp/nodir/report.json` |
| B20 | `.venv/bin/python -c "same_answer 边界探针"` | `x>=3 vs x≥3 → False`；`1，−6，8 乱序 → None`；`空 vs 证明题 → False`；`(x−2)(x+2) vs (x+2)(x−2) → True` |

## 附录 C：缺陷清单

| 编号 | 位置 | 现象 | 影响 | 级别 | 处置章节 |
|---|---|---|---|---|---|
| D-01 | `grade.py:36-54, 99-106` | 缺 sympy → `_to_sympy` 返回 None → `same_answer` 返回 False | 分数 11/18 → 9/18，退出码 0 | P0 | 4.3 |
| D-02 | `reader.py:392` + `layout.json.dpi` | reader 硬编码 300，不校验 layout dpi | 错裁、无报错 | P0 | 2.3 / 4.3 |
| D-03 | `examples/layout.json` vs `layout` 输出 | 同名两 schema | `KeyError`，新用户必然踩 | P0 | 2.3（ADR-03） |
| D-04 | 全仓库 | `index → 真实题号` 无实现；`layout` 无 `page` 字段 | 链路在 readings 处断 | P0 | 2.7 |
| D-05 | `grade.normalize`（`grade.py:21-33`） | 未归一化 `≥ ≤ ≠`；`reader` prompt 要求输出 `>=` | 标准答案写 `x≥3` 时与读数 `x>=3` 不等 → 判错 | P0 | 4.3 |
| D-06 | `grade.py:78-79` | 多解拆分用原始串、且不含全角逗号/「或」 | `1，−6，8` 乱序 → `None`；`5或−7` 顺序敏感 | P1 | 4.3 |
| D-07 | `grade.py:73-76` | 空作答 + 待人工题 → `False`（错误） | 证明题空着被算错，与「不判错」原则冲突 | P1 | 2.7 / 4.3 |
| D-08 | `reader.py:448-459` | per_slot 未累加 `usage` | `measured` 报表 token 恒 0 | P1 | 6.5 C-1 |
| D-09 | `reader.py:446` | batch 结果缺 `slot/readings` | schema 双态，下游 `KeyError` | P1 | 6.5 C-2 |
| D-10 | `reader.py:74-83` | 只校验 API_KEY，不校验 BASE_URL/MODEL | 配置缺项 → 全 pending（静默） | P1 | 3.4 |
| D-11 | `grade.py:207-211` | 只给 `--out` 建目录 | `--json` 目录不存在时 `FileNotFoundError` | P1 | 2.3 |
| D-12 | `grade.py:150-189` | `--pptx` 在 md/json 写完后才导入 pptx | 半份产物 + 崩溃 | P1 | 4.3（规则 2） |
| D-13 | `layout.py:94` | 末题 `block_box` 到页底 | `scratch` 角色在页下半部不可达 | P2 | 1.4.2 |
| D-14 | `slots.py:31` / `roles.py:89` / `reader.py:215-219` | 槽位裁图三套常数 | 行为不一致、难维护 | P2 | 1.4.4 |
| D-15 | `layout.py:43` | 锚点窄字硬阈值 `8<=w<=26`、`0.26~0.58 line_h` | 对 dpi/字体敏感（合成页 10 行只识别 8 个） | P2 | 1.4.3 |
| D-16 | `verify.py:43-55` | `--bank` 只打印条数，验算用例硬编码 | 不能对自己的题库验算 | P2 | 5.3 |
| D-17 | `reader.py:389` | 未使用的 `build_layout` 导入 | 死代码 | P3 | 6.5 C-4 |
| D-18 | `tools/*.ps1` | 依赖 Windows + PowerPoint COM / winget | Linux 不可用 | P1 | 7.3 |

## 附录 D：术语表（沿用仓库命名）

| 术语 | 含义 |
|---|---|
| 切条 / 拼图 | `sheets`：把一页纵向切条，再拼成「一张图覆盖多题」的图 |
| 页骨架 | `layout` 产物：题号锚点、题干框 `stem_box`、题块 `block_box`、答案槽 `slots` |
| 锚点 | 左边距处「窄数字串」，只用于给题排序，不做 OCR |
| 答案槽 | 学生该写答案的位置（下划线型），`kind ∈ {answer, fraction, radical, unknown}` |
| 题块 | `block_box`，一题的纵向范围，用于把笔迹归到「过程」 |
| 角色 | `roles` 判定结果：`answer/process/scratch/scribble/printed/mark?` |
| 两路交叉 | 两家 VLM 独立读数后裁决 |
| 反解 / 反向验证 | `recover`：用可读部分列约束，解出被遮挡的未知量 |
| dry_run | 无 Key 时的按面积估算，非实测 |
| measured | 有 Key 时以 API `usage` 为准的实测 |
| pending | 待核：不自动判定，也不判错 |
| index 回填 | `layout` 的位置序号 → 卷内真实题号 |

## 附录 E：待评审确认项

1. `strips.json` 改名是否可接受（唯一用户可见变更）；否则退化为只加提示。
2. `grade` 缺 sympy 时「不产出报告」（退出码 3）是否可接受，还是需要 `--strict=false` 的降级出口（本方案建议保留出口 + 强制留痕）。
3. `join` 的 `index_map.json` 由谁维护：阅卷老师手填，还是从题库/答案库的题号自动推导（后者需要题库带页码信息，仓库目前没有）。
4. `report.json.meta` 是否需要纳入学生个人信息的脱敏策略（当前不含姓名，但 `rows[].stu` 是笔迹转写内容）。
5. L2 合成 fixture 是否入库（会增加 ~200KB 二进制 PDF，可用脚本生成替代）。
