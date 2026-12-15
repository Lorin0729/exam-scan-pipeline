# -*- coding: utf-8 -*-
"""依赖与配置自检：批处理前先跑一遍，避免"跑到一半才发现少东西"。

    python -m exam_scan.doctor

退出码：0 = 必需项齐全；3 = 缺依赖或配置无效。
"""
import os
import sys

from .capabilities import CAPABILITIES, EXIT_MISSING, probe

REQUIRED = ("sympy", "numpy", "cv2", "pdfium", "PIL")
OPTIONAL = ("pptx",)
ENV_GROUPS = ("QWEN", "DOUBAO")


def check_env():
    """校验 reader 的三件套：有 KEY 就必须有 BASE_URL / MODEL。"""
    rows = []
    for prefix in ENV_GROUPS:
        key = os.environ.get(f"{prefix}_API_KEY", "")
        base = os.environ.get(f"{prefix}_BASE_URL", "")
        model = os.environ.get(f"{prefix}_MODEL", "")
        if not key:
            rows.append((prefix, True, "未配置（reader 将走 dry_run 估算）"))
        elif not base or not model:
            missing = "、".join(n for n, v in (("BASE_URL", base), ("MODEL", model)) if not v)
            rows.append((prefix, False, f"有 API_KEY 但缺 {missing}，读数会静默变成 pending"))
        else:
            rows.append((prefix, True, f"{model} @ {base}"))
    return rows


def main(argv=None):
    ok_all = True
    print(f"解释器：{sys.executable}")
    print(f"平台：{sys.platform}")
    print("\n依赖：")
    for name in REQUIRED + OPTIONAL:
        ver, err = probe(name)
        mark = "ok  " if err is None else ("warn" if name in OPTIONAL else "fail")
        if err is not None and name in REQUIRED:
            ok_all = False
        detail = ver if err is None else err
        print(f"  [{mark}] {name:7s} {detail}")
        if err is not None:
            print(f"         {CAPABILITIES[name][1]} 需要它；{CAPABILITIES[name][2]}")

    print("\n外部服务：")
    for prefix, ok, detail in check_env():
        if not ok:
            ok_all = False
        print(f"  [{'ok  ' if ok else 'fail'}] {prefix}: {detail}")

    print("\n平台脚本：")
    if os.name == "nt":
        print("  [ok  ] tools/*.ps1 可用（Windows + PowerShell + PowerPoint COM）")
    else:
        print("  [skip] tools/*.ps1 仅 Windows；Linux 用 LibreOffice + pypdfium2 预览")

    print()
    if ok_all:
        print("自检通过。")
        return 0
    print("自检未通过：按上面的提示修复后重试。", file=sys.stderr)
    return EXIT_MISSING


if __name__ == "__main__":
    raise SystemExit(main())
