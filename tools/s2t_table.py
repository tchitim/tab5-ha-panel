#!/usr/bin/env python3
"""產生 esphome/tab5_s2t.h：簡體字 → 繁體字對照表（給面板顯示用）。

面板的字型只有繁體常用字，簡體歌名（例如「爱的函数」）會變成方框。
與其再塞一套簡體字型（flash 不夠），不如顯示前把「字型裡沒有的簡體字」換成繁體。
繁體常用字裡本來就有的字（云、后、里…）不動，避免一對多轉錯。
只在日文漢字表裡的字（数、来、国…）會轉，所以面板遇到有假名的字串整串不轉（見 tab5_ui.h 的 tc）。

另外把少數轉完還是沒有的常用字補進 fonts/tc_glyphs.yaml。
需要：pip install opencc-python-reimplemented pyyaml
重新產生：python3 tools/s2t_table.py
"""
import pathlib
import yaml
from opencc import OpenCC

root = pathlib.Path(__file__).resolve().parent.parent / "esphome"
cc = OpenCC("s2tw")                     # 台灣標準字形（為、裡、線…）
SKIP = set("叄")                        # Noto Sans TC 沒有這些字，補不了
MARK = "# 簡體歌名補字（tools/s2t_table.py 產生，不要手改這一行以下）"

tc_path = root / "fonts" / "tc_glyphs.yaml"
tc_text = tc_path.read_text(encoding="utf-8").split(MARK)[0].rstrip("\n") + "\n"
font = set("".join(yaml.safe_load(tc_text)))
tc_only = set(font)                     # 繁體常用字：這些字本來就是正確的繁體字，不轉
for f in ("jp", "latin"):
    font |= set("".join(yaml.safe_load((root / "fonts" / f"{f}_glyphs.yaml").read_text(encoding="utf-8"))))

level1 = set()                          # GB2312 一級字（最常用的 3755 個）
for hi in range(0xB0, 0xD8):
    for lo in range(0xA1, 0xFF):
        try:
            level1.add(bytes([hi, lo]).decode("gb2312"))
        except UnicodeDecodeError:
            pass

pairs, extra = {}, set()
for cp in range(0x4E00, 0xA000):
    c = chr(cp)
    if c in tc_only:                    # 云、后、里…是繁體也有的字，轉了反而錯
        continue
    t = cc.convert(c)
    if len(t) != 1 or t in SKIP or c in SKIP:
        continue
    if t != c:
        if t in font:
            pairs[c] = t
        elif c in level1:               # 繁體也不在字型裡的常用字：補字，再對照過去
            extra.add(t)
            pairs[c] = t
    elif c in level1 and c not in font:  # 沒有繁體寫法、字型又沒有的常用字（啥、菇、酶…）
        extra.add(c)

lines = ["// 自動產生：python3 tools/s2t_table.py（不要直接改）",
         "// 簡體 → 繁體，只收面板字型裡沒有的簡體字。依簡體字碼排序，給二分搜尋用。",
         "#pragma once", "#include <cstdint>", "namespace tab5 {",
         f"inline const uint16_t S2T[{len(pairs)}][2] = {{"]
items = sorted(pairs.items())
for i in range(0, len(items), 8):
    lines.append("  " + " ".join(f"{{0x{ord(s):04X},0x{ord(t):04X}}}," for s, t in items[i:i + 8]))
lines += ["};", f"inline const int S2T_N = {len(pairs)};", "}  // namespace tab5", ""]
(root / "tab5_s2t.h").write_text("\n".join(lines), encoding="utf-8")

ex = "".join(sorted(extra))
tc_path.write_text(tc_text + MARK + "\n" + "".join(f"- '{ex[i:i + 50]}'\n" for i in range(0, len(ex), 50)), encoding="utf-8")
print(f"{len(pairs)} 組對照，補 {len(extra)} 個字")
