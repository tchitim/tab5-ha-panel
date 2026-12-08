#!/usr/bin/env python3
"""產生 esphome/fonts/ui_glyphs.yaml：介面上「寫死」的中日文字，給 28 px 標題字型用。

掃描 esphome/ 底下所有 .yaml 的非 ASCII 字元（註解除外），加上 ASCII 可列印字元。
改了畫面上的文字之後重新執行：python3 tools/ui_glyphs.py
"""
import pathlib, re, sys

root = pathlib.Path(__file__).resolve().parent.parent / "esphome"
chars = set(chr(c) for c in range(0x20, 0x7F))
for f in root.rglob("*.yaml"):
    if f.parent.name in ("fonts", "preview"):           # 預覽假資料不算介面字
        continue
    for line in f.read_text(encoding="utf-8").splitlines():
        line = re.sub(r"(^|\s)#.*$", "", line)          # 去掉註解
        chars.update(ch for ch in line if ord(ch) > 0x7F and not 0xF0000 <= ord(ch) <= 0xFFFFF)
chars.update("早午晚安上下")
text = "".join(sorted(chars))
out = root / "fonts" / "ui_glyphs.yaml"
lines = ["# 自動產生：python3 tools/ui_glyphs.py"]
for i in range(0, len(text), 60):
    chunk = text[i:i + 60].replace("'", "''")
    lines.append(f"- '{chunk}'")
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"{out}: {len(text)} 字")
