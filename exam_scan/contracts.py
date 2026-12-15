# -*- coding: utf-8 -*-
"""跨模块 JSON 契约校验：schema 与 dpi 必须显式校验，不允许静默错裁。

两种文件历史上都叫过 layout.json，必须区分：

- 切条配置（strips.json）：{"dpi", "x0_ratio", "pages": {"1": {"x1", "strips"}}}
- 页骨架（layout.json）：{"source", "dpi", "size", "line_h", "margin", "questions", "slots"}

约束依据见 ARCHITECTURE.md 1.4.1 / ADR-03 / ADR-04。
"""
import json

EXIT_CONTRACT = 4


class ContractError(ValueError):
    """输入文件不符合跨模块契约。"""


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise ContractError(f"文件不存在：{path}")
    except json.JSONDecodeError as exc:
        raise ContractError(f"{path} 不是合法 JSON：{exc}")
    if not isinstance(data, dict):
        raise ContractError(f"{path} 顶层应为对象")
    return data


def load_strips(path):
    """校验并返回切条配置。"""
    data = _load(path)
    if "pages" not in data:
        raise ContractError(
            f"{path} 不是切条配置（缺 pages）。页骨架 layout.json 请交给 roles/reader，"
            f"不要交给 sheets")
    if not isinstance(data.get("dpi"), int) or data["dpi"] <= 0:
        raise ContractError(f"{path} 缺少有效的 dpi（现有：{data.get('dpi')!r}）")
    if not isinstance(data.get("x0_ratio"), (int, float)):
        raise ContractError(f"{path} 缺少 x0_ratio")
    for pno, cfg in data["pages"].items():
        if not isinstance(cfg, dict) or not cfg.get("strips"):
            raise ContractError(f"{path} 第 {pno} 页缺少 strips")
        for pair in cfg["strips"]:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ContractError(f"{path} 第 {pno} 页 strips 项应为 [y0, y1]：{pair!r}")
            if pair[0] >= pair[1]:
                raise ContractError(f"{path} 第 {pno} 页 strips 区间为空：{pair!r}")
    return data


def load_layout(path):
    """校验并返回页骨架。"""
    data = _load(path)
    if "questions" not in data or "line_h" not in data:
        raise ContractError(
            f"{path} 不是页骨架 layout.json（缺 questions/line_h）。"
            f"切条配置 strips.json 应用 sheets --strips 消费")
    if not isinstance(data.get("dpi"), int) or data["dpi"] <= 0:
        raise ContractError(
            f"{path} 缺少有效的 dpi（现有：{data.get('dpi')!r}），坐标空间无法确定")
    if not isinstance(data["questions"], list):
        raise ContractError(f"{path} 的 questions 应为数组")
    for q in data["questions"]:
        for key in ("index", "y", "stem_box", "block_box"):
            if key not in q:
                raise ContractError(f"{path} 第 {q.get('index')} 题缺少 {key}")
        for key in ("stem_box", "block_box"):
            if len(q[key]) != 4:
                raise ContractError(f"{path} 第 {q['index']} 题 {key} 应为 [x0,y0,x1,y1]")
    return data


def resolve_dpi(layout, cli_dpi=None):
    """以 layout.json 的 dpi 为唯一真源；显式 --dpi 不一致即报错。"""
    dpi = int(layout["dpi"])
    if cli_dpi is None:
        return dpi
    if int(cli_dpi) != dpi:
        raise ContractError(
            f"--dpi {cli_dpi} 与 layout.json 的 dpi {dpi} 不一致：按 {cli_dpi} 渲染会让坐标整体错位。"
            f"去掉 --dpi（以 layout.json 为准），或用同一 dpi 重新生成 layout")
    return dpi
