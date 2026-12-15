# -*- coding: utf-8 -*-
"""依赖能力自检：缺依赖必须显式失败，不允许静默降级。

设计对应 ARCHITECTURE.md 第 4 章：

- 导入期不失败，调用期用 `require()` 抛 `CapabilityMissing`；
- CLI 入口捕获后打印中文提示，以退出码 3 结束（不产出半份报告）；
- 环境变量 `EXAM_SCAN_FORCE_MISSING=sympy` 用于回归「缺依赖」路径，
  不必真的卸载依赖（见 exam_scan/selftest.py）。
"""
import importlib
import os
import sys

# 名称: (导入名, 受影响模块, 安装提示)
CAPABILITIES = {
    "sympy": ("sympy", "grade/recover/verify/reader", "pip install sympy"),
    "numpy": ("numpy", "layout/roles/slots/answer_grid/reader", "pip install numpy"),
    "cv2": ("cv2", "layout/roles/slots/answer_grid/reader", "pip install opencv-python-headless"),
    "pdfium": ("pypdfium2", "layout/roles/slots/answer_grid/reader/sheets", "pip install pypdfium2"),
    "PIL": ("PIL", "sheets", "pip install Pillow"),
    "pptx": ("pptx", "deck / grade --pptx", "pip install python-pptx"),
}

EXIT_MISSING = 3


class CapabilityMissing(RuntimeError):
    """依赖缺失。`names` 是缺失的能力名，便于调用方按需降级。"""

    def __init__(self, names, hints=None):
        self.names = list(names)
        self.hints = list(hints or [CAPABILITIES[n][2] for n in self.names])
        super().__init__(format_message(self.names, self.hints))


def format_message(names, hints=None):
    hints = list(hints or [CAPABILITIES[n][2] for n in names])
    lines = [
        "缺少依赖：" + "、".join(names),
        "受影响模块：",
        *[f"  {n} → {CAPABILITIES[n][1]}" for n in names],
        "修复：",
        *[f"  {h}" for h in dict.fromkeys(hints)],
        f"当前解释器：{sys.executable}",
        "（系统 Python 受 PEP 668 保护，请在 venv 内安装后重试）",
    ]
    return "\n".join(lines)


def _forced():
    raw = os.environ.get("EXAM_SCAN_FORCE_MISSING", "")
    return {x.strip() for x in raw.split(",") if x.strip()}


def probe(name):
    """返回 (版本 或 None, 错误 或 None)。"""
    if name not in CAPABILITIES:
        return None, f"未知能力 {name!r}"
    if name in _forced():
        return None, "被 EXAM_SCAN_FORCE_MISSING 强制置为缺失（回归用）"
    try:
        mod = importlib.import_module(CAPABILITIES[name][0])
    except Exception as exc:                      # noqa: BLE001 - 缺依赖的任何形式都算缺失
        return None, f"{type(exc).__name__}: {exc}"
    version = getattr(mod, "V_PYPDFIUM2", None) or getattr(mod, "__version__", None)
    if not version:
        try:
            from importlib.metadata import version as dist_version
            version = dist_version(CAPABILITIES[name][0])
        except Exception:                     # noqa: BLE001 - 拿不到版本不影响可用性
            version = None
    return (str(version) if version else "未知版本"), None


def missing(*names):
    names = names or tuple(CAPABILITIES)
    return [n for n in names if probe(n)[1] is not None]


def require(*names):
    """缺任一依赖即抛 CapabilityMissing。"""
    bad = missing(*names)
    if bad:
        raise CapabilityMissing(bad)


def versions(*names):
    out = {}
    for name in names or tuple(CAPABILITIES):
        ver, err = probe(name)
        if err is None:
            out[name] = ver
    return out
