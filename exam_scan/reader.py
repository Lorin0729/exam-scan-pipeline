"""读数层：把答案槽裁图交给视觉模型转写，两路交叉后再下结论。

设计要点：
1. 不绑定厂商。任何 OpenAI 兼容端点（qwen-vl / doubao-vision / glm-v / 本地 vLLM）
   都走同一套 chat/completions，换供应商只改 base_url 和 model。
2. 两路独立读数。一致才采信；不一致交给 sympy 反解裁决；都判不了就标待核。
3. 允许模型说"看不清"。prompt 里明确要求读不清返回 unreadable，
   比让它猜一个看起来合理的答案安全得多。
"""
import base64
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field

from .grade import same_answer

PROMPT = """你是数学阅卷助手。共两张图：
第一张是一道题的题干（印刷体，可能含分式、根号、上下标）；
第二张是学生在这道题的作答区域，可能有手写、涂改，也可能空白。

只转写第二张图里的手写内容。规则：
1. 只写学生实际写的内容，不要补全、不要推理、不要给解题过程
2. 分数写 a/b，根号写 sqrt(...)，乘方写 ^，不等号写 >= <=，负号写 -
3. 区域空白返回 type="empty"；有笔迹但认不出返回 type="unreadable"，value 留空
4. 不要输出 markdown 代码块，只输出一行 JSON：
{"value": "...", "type": "answer|empty|unreadable", "confidence": 0.0}
"""


@dataclass
class Reading:
    value: str = ""
    kind: str = "unreadable"          # answer / empty / unreadable
    confidence: float = 0.0
    model: str = ""
    usage: dict = field(default_factory=dict)

    @property
    def usable(self) -> bool:
        return self.kind == "answer" and bool(self.value.strip())


def _b64(img_bytes: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(img_bytes).decode()


def _parse_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except Exception:
        return {}


class Reader:
    """一个 OpenAI 兼容的视觉读数器。"""

    def __init__(self, base_url: str, model: str, api_key: str, name: str = "", timeout: int = 90):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.name = name or model
        self.timeout = timeout

    @classmethod
    def from_env(cls, prefix: str):
        """从环境变量读配置：{PREFIX}_API_KEY / _BASE_URL / _MODEL。"""
        key = os.environ.get(f"{prefix}_API_KEY", "")
        if not key:
            return None
        return cls(os.environ.get(f"{prefix}_BASE_URL", ""),
                   os.environ.get(f"{prefix}_MODEL", ""),
                   key, name=prefix.lower())

    def read(self, stem_png: bytes, answer_png: bytes) -> Reading:
        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": PROMPT},
                    {"type": "image_url", "image_url": {"url": _b64(stem_png)}},
                    {"type": "image_url", "image_url": {"url": _b64(answer_png)}},
                ],
            }],
        }
        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.api_key}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                body = json.loads(r.read())
            text = body["choices"][0]["message"]["content"]
            usage = body.get("usage", {}) or {}
        except (urllib.error.URLError, KeyError, IndexError, TimeoutError) as exc:
            return Reading(kind="unreadable", confidence=0.0,
                           model=f"{self.name}:{type(exc).__name__}")
        data = _parse_json(text if isinstance(text, str) else str(text))
        kind = data.get("type", "unreadable")
        if kind not in ("answer", "empty", "unreadable"):
            kind = "unreadable"
        return Reading(value=str(data.get("value", "")).strip(), kind=kind,
                       confidence=float(data.get("confidence", 0.0) or 0.0),
                       model=self.name, usage=usage)


class MockReader:
    """不联网的读数器，用来跑通链路和写测试。"""

    def __init__(self, values, name: str = "mock"):
        self.values = list(values)
        self.name = name
        self.i = 0

    def read(self, stem_png: bytes, answer_png: bytes) -> Reading:
        d = self.values[self.i % len(self.values)]
        self.i += 1
        return Reading(value=d.get("value", ""), kind=d.get("type", "answer"),
                       confidence=d.get("confidence", 0.9), model=self.name)


def arbitrate(a: Reading, b: Reading, constraints=None) -> dict:
    """两路读数裁决。

    一致 → 采信；不一致 → 用可读条件反解，谁与唯一解一致就采信谁；
    都判不了 → 待核，绝不猜。
    """
    if not a.usable and not b.usable:
        return {"verdict": "pending", "value": "", "reason": "两路都读不出"}

    if not a.usable or not b.usable:
        keep = a if a.usable else b
        return {"verdict": "single", "value": keep.value,
                "reason": f"仅 {keep.model} 读出，另一路为 {b.kind if keep is a else a.kind}"}

    if same_answer(a.value, b.value) is True:
        return {"verdict": "agree", "value": a.value, "reason": "两路一致"}

    if constraints:
        from .recover import recover          # 惰性导入：无约束时不需要 sympy

        hits = []
        for r in (a, b):
            res = recover(constraints, r.value)
            if res["verdict"] == "match" and res["status"] in ("unique", "interval"):
                hits.append(r)
        if len(hits) == 1:
            return {"verdict": "resolved", "value": hits[0].value,
                    "reason": f"反解支持 {hits[0].model}，驳回 "
                              f"{(b if hits[0] is a else a).value}"}

    return {"verdict": "pending", "value": "",
            "reason": f"两路不一致（{a.value} / {b.value}），且反解无法裁决"}


def read_slots(crops, readers) -> list:
    """对每个裁图调用所有读数器并裁决。"""
    results = []
    for c in crops:
        readings = [r.read(c["stem_png"], c["answer_png"]) for r in readers]
        verdict = arbitrate(*readings[:2]) if len(readings) >= 2 else {
            "verdict": "single", "value": readings[0].value if readings else "",
            "reason": "只配置了一路"}
        results.append({"question": c["question"], "slot": c["slot"],
                        "readings": [asdict(r) for r in readings], **verdict})
    return results


def _answer_top(ink, x0: int, x1: int, y: int, max_up: int, blank_gap: int = 10) -> int:
    """从答案横线往上找手写的上边缘：沿墨迹生长，遇连续空白行即停。

    学生常把答案写得比一行还高，固定留白会切掉上半截；而无限放大又会把
    上一题的印刷字带进来，所以按墨迹实际范围来定。
    """
    top = y - 4
    limit = max(y - max_up, 0)
    blank = 0
    while top > limit:
        if (ink[top - 1, x0:x1] > 0).any():
            top -= 1
            blank = 0
        else:
            blank += 1
            if blank >= blank_gap:
                break
            top -= 1
    return max(top - 4, 0)


def extract_crops(gray, layout) -> list:
    """按 layout 裁出"题干 + 作答区"两张图，转成 PNG 字节。"""
    import cv2

    from .slots import binarize

    line_h = layout.get("line_h", 90)
    max_up = int(line_h * 2.4)
    ink = binarize(gray)
    crops = []
    for q in layout["questions"]:
        for si, s in enumerate(q["slots"]):
            x0, y0, x1, y1 = [int(v) for v in q["stem_box"]]
            stem = gray[max(y0, 0):y1, max(x0, 0):x1]
            # 横向放宽：学生常把答案写出横线两端，按槽宽裁会截断
            ax0 = max(s["x0"] - 60, 0)
            ax1 = min(s["x1"] + 140, gray.shape[1])
            ay0 = min(_answer_top(ink, ax0, ax1, s["y"], max_up),
                      max(s["y"] - int(line_h * 0.9), 0))
            ans = gray[ay0:s["y"] + 16, ax0:ax1]
            if stem.size == 0 or ans.size == 0:
                continue
            crops.append({"question": q["index"], "slot": si,
                          "ans_box": [ax0, ay0, ax1, s["y"] + 16],
                          "stem_png": cv2.imencode(".png", stem)[1].tobytes(),
                          "answer_png": cv2.imencode(".png", ans)[1].tobytes()})
    return crops


SHEET_PROMPT = """图中有若干个编号的作答区域，编号画在每个区域的左上角。
逐个转写每个区域里的学生手写内容。规则：
1. 只写学生实际写的内容，不要补全、不要推理
2. 分数写 a/b，根号写 sqrt(...)，乘方写 ^，不等号写 >= <=，负号写 -
3. 区域空白 type="empty"；有笔迹但认不出 type="unreadable"，value 留空
4. 不要输出 markdown 代码块，只输出 JSON 数组：
[{"i":1,"value":"...","type":"answer|empty|unreadable","confidence":0.0}]
"""


def build_contact_sheet(crops, cols: int = 4, tile=(460, 150), pad: int = 14):
    """把一页的所有答案格拼成一张图，编号后一次调用读完。

    逐题调用要为每个格子付一次 prompt 和一次请求开销；拼图后这些开销只付一次，
    图像 token 也因分块边际递减而更省。
    """
    import cv2
    import numpy as np

    tw, th = tile
    rows = (len(crops) + cols - 1) // cols
    canvas = np.full((rows * (th + pad) + pad, cols * (tw + pad) + pad), 255, np.uint8)
    for k, c in enumerate(crops):
        img = cv2.imdecode(np.frombuffer(c["answer_png"], np.uint8), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        h, w = img.shape
        scale = min(tw / w, th / h)
        img = cv2.resize(img, (max(int(w * scale), 1), max(int(h * scale), 1)))
        r, col = divmod(k, cols)
        y0 = pad + r * (th + pad) + (th - img.shape[0]) // 2
        x0 = pad + col * (tw + pad)
        canvas[y0:y0 + img.shape[0], x0:x0 + img.shape[1]] = img
        cv2.putText(canvas, str(k + 1), (x0, pad + r * (th + pad) + 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, 0, 2)
    return cv2.imencode(".png", canvas)[1].tobytes()


def read_page(crops, reader):
    """一次调用读完一页所有答案格，返回 (逐格结果, usage)。"""
    sheet = build_contact_sheet(crops)
    payload = {
        "model": reader.model,
        "temperature": 0,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": SHEET_PROMPT},
            {"type": "image_url", "image_url": {"url": _b64(sheet)}},
        ]}],
    }
    req = urllib.request.Request(
        reader.base_url + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {reader.api_key}"})
    try:
        with urllib.request.urlopen(req, timeout=reader.timeout) as r:
            body = json.loads(r.read())
        text = body["choices"][0]["message"]["content"]
        usage = body.get("usage", {}) or {}
    except (urllib.error.URLError, KeyError, IndexError, TimeoutError) as exc:
        return ([{"question": c["question"], "slot": c["slot"], "value": "",
                  "kind": "unreadable", "confidence": 0.0,
                  "verdict": "pending", "model": f"{reader.name}:{type(exc).__name__}"}
                 for c in crops], {})

    text = text if isinstance(text, str) else str(text)
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    m = re.search(r"\[.*\]", text, re.S)
    items = []
    if m:
        try:
            items = json.loads(m.group(0))
        except Exception:
            items = []

    by_i = {}
    for it in items:
        try:
            by_i[int(it.get("i"))] = it
        except (TypeError, ValueError):
            continue

    out = []
    for k, c in enumerate(crops):
        it = by_i.get(k + 1, {})
        out.append({"question": c["question"], "slot": c["slot"],
                    "value": str(it.get("value", "")).strip(),
                    "kind": it.get("type", "unreadable"),
                    "confidence": float(it.get("confidence", 0.0) or 0.0),
                    "verdict": "read" if it.get("type") == "answer" else "pending",
                    "model": reader.name})
    return out, usage


def _estimate(crops, batch: bool, px_per_token: int = 784, prompt_tokens: int = 320,
              routes: int = 2) -> dict:
    """没有 Key 时按像素面积估 token：视觉模型一般按 28x28 的块计费。"""
    import cv2
    import numpy as np

    def area(png: bytes) -> int:
        img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
        return 0 if img is None else int(img.shape[0] * img.shape[1])

    if batch:
        calls = 1
        tokens = area(build_contact_sheet(crops)) // px_per_token + prompt_tokens
    else:
        calls = len(crops)
        tokens = (sum(area(c["stem_png"]) + area(c["answer_png"]) for c in crops) // px_per_token
                  + prompt_tokens * len(crops))
    return {"calls_estimated": calls * routes,
            "prompt_tokens_estimated": tokens * routes,
            "assumption": f"{px_per_token} px/token, prompt {prompt_tokens} token/次"}


def _write_report(path: str, meter: dict):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meter, f, ensure_ascii=False, indent=2)


def _main():
    import argparse

    from .capabilities import CapabilityMissing, require
    from .contracts import EXIT_CONTRACT, ContractError, load_layout, resolve_dpi

    p = argparse.ArgumentParser(description="答案槽读数：单路/双路交叉裁决")
    p.add_argument("--case", help="JSON：{primary, secondary, constraints}")
    p.add_argument("--pdf", help="配合 --layout 导出裁图，不联网")
    p.add_argument("--layout", help="layout.json（页骨架）")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--dpi", type=int, default=None,
                   help="默认取 layout.json 的 dpi；显式指定且不一致会报错")
    p.add_argument("--out", default="out/readings.json")
    p.add_argument("--dump", default="out/crops", help="裁图输出目录")
    p.add_argument("--sheet", action="store_true", help="导出拼图（一页一张）")
    p.add_argument("--batch", action="store_true", help="用拼图一次读完，不逐题调用")
    p.add_argument("--limit", type=int, default=0, help="只处理前 N 个格子，控制试点的花费")
    p.add_argument("--report", default="out/cost.json", help="消耗报表")
    a = p.parse_args()

    try:
        if a.case:
            require("sympy")
        else:
            require("sympy", "numpy", "cv2", "pdfium")
    except CapabilityMissing as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(3)

    if a.case:
        with open(a.case, encoding="utf-8") as f:
            case = json.load(f)

        def _mk(d, name):
            return Reading(value=d.get("value", ""), kind=d.get("type", "answer"),
                           confidence=float(d.get("confidence", 0.0) or 0.0), model=name)

        res = arbitrate(_mk(case["primary"], "primary"),
                        _mk(case["secondary"], "secondary"),
                        case.get("constraints"))
        print(f"结论：{res['verdict']}　值：{res['value'] or '—'}")
        print(f"理由：{res['reason']}")
        return

    if not (a.pdf and a.layout):
        p.error("需要 --case，或同时给 --pdf 与 --layout")

    import cv2
    import numpy as np
    import pypdfium2 as pdfium

    try:
        layout = load_layout(a.layout)
        dpi = resolve_dpi(layout, a.dpi)
    except ContractError as exc:
        print(f"契约校验失败：{exc}", file=sys.stderr)
        raise SystemExit(EXIT_CONTRACT)

    doc = pdfium.PdfDocument(a.pdf)
    gray = np.array(doc[a.page - 1].render(scale=dpi / 72).to_pil().convert("L"))

    crops = extract_crops(gray, layout)
    if a.limit:
        crops = crops[:a.limit]
    os.makedirs(a.dump, exist_ok=True)
    for c in crops:
        for suffix, key in (("stem", "stem_png"), ("ans", "answer_png")):
            path = os.path.join(a.dump, f"q{c['question']}_{c['slot']}_{suffix}.png")
            with open(path, "wb") as f:
                f.write(c[key])
    print(f"导出裁图 {len(crops)} 组 -> {a.dump}")

    if a.sheet:
        sheet = build_contact_sheet(crops)
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        path = os.path.join(os.path.dirname(a.out) or ".", "contact_sheet.png")
        with open(path, "wb") as f:
            f.write(sheet)
        print(f"拼图 {len(crops)} 格 -> {path}")

    readers = [r for r in (Reader.from_env("QWEN"), Reader.from_env("DOUBAO")) if r]
    meter = {"crops": len(crops), "readers": [r.name for r in readers],
             "calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "route": "batch" if a.batch else "per_slot"}

    if not readers:
        est = _estimate(crops, a.batch)
        meter.update(est)
        meter["mode"] = "dry_run"
        _write_report(a.report, meter)
        print(f"未配置 Key，只做估算：{est['calls_estimated']} 次调用，"
              f"约 {est['prompt_tokens_estimated']} 输入 token")
        print(f"→ 配上 Key 后重跑，这里会换成 API 返回的真实 usage。报表：{a.report}")
        return

    if a.batch:
        per_route, usages = [], []
        for r in readers:
            items, usage = read_page(crops, r)
            per_route.append(items)
            usages.append(usage)
            meter["calls"] += 1
            meter["prompt_tokens"] += int(usage.get("prompt_tokens", 0) or 0)
            meter["completion_tokens"] += int(usage.get("completion_tokens", 0) or 0)
        print(f"拼图模式：{len(crops)} 格 / {len(readers)} 路 = {len(readers)} 次调用")
        results = []
        for k in range(len(crops)):
            rs = [Reading(value=pr[k].get("value", ""), kind=pr[k].get("kind", "unreadable"),
                          confidence=pr[k].get("confidence", 0.0),
                          model=pr[k].get("model", "")) for pr in per_route]
            v = arbitrate(*rs[:2]) if len(rs) >= 2 else {
                "verdict": "single", "value": rs[0].value if rs else "", "reason": "只配置了一路"}
            results.append({"question": crops[k]["question"], **v})
    else:
        results = read_slots(crops, readers)
        meter["calls"] = len(crops) * len(readers)

    for r in results:
        r["page"] = a.page            # join 回填题号需要页号（layout.index 每页从 1 开始）

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    for r in results:
        print(f"  第{r['question']}题 {r['verdict']:8s} {r['value'] or '—'}")
    print("->", a.out)

    meter["mode"] = "measured"
    meter["per_crop_prompt_tokens"] = round(meter["prompt_tokens"] / max(meter["crops"], 1), 1)
    meter["class_40_extrapolation"] = {
        "calls": meter["calls"] * 40,
        "prompt_tokens": meter["prompt_tokens"] * 40,
    }
    _write_report(a.report, meter)
    print(f"实测消耗：{meter['calls']} 次调用，输入 {meter['prompt_tokens']} token，"
          f"输出 {meter['completion_tokens']} token")
    print(f"每格均摊 {meter['per_crop_prompt_tokens']} 输入 token；"
          f"按 40 人外推 {meter['class_40_extrapolation']['prompt_tokens']} token")
    print("->", a.report)


if __name__ == "__main__":
    _main()
