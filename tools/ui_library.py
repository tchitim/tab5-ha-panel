#!/usr/bin/env python3
"""產生 esphome/packages/ui-library.yaml：音樂庫頁（電台 / 專輯 / 歌手 / 播放清單，每類 12 個）。

12 格磚塊的 YAML 幾乎一樣，用這支程式產生比較不會打錯。改版面就改這裡再執行：
  python3 tools/ui_library.py
"""
import pathlib

OUT = pathlib.Path(__file__).resolve().parent.parent / "esphome" / "packages" / "ui-library.yaml"

COLS, ROWS = 6, 2
X0, Y0 = 128, 168            # 磚塊區左上角
TILE_W, COVER_H = 170, 150   # 一格寬度、色塊高度
GAP_X, ROW_H = 20, 226       # 欄距、列距（色塊 + 名稱 + 副標）
TABS = [("電台", "radio"), ("專輯", "album"), ("歌手", "artist"), ("播放清單", "playlist")]

head = f"""# 自動產生：python3 tools/ui_library.py（不要直接改這個檔）
# 音樂・音樂庫：HA 的 sensor.tab5_library 提供各類最愛（名稱|副標;…），點一下用目前的播放位置播放。

text_sensor:
"""
for i, (_, kind) in enumerate(TABS):
    head += f"""  - platform: homeassistant
    id: ha_lib_{kind}
    entity_id: ${{e_library}}
    attribute: {kind}
    internal: true
    on_value:
      - lambda: |-
          tab5::lib_data[{i}] = x;
          ESP_LOGI("library", "{kind}: %u bytes", (unsigned) x.size());
      - script.execute: lib_render
"""

head += """
script:
  - id: lib_render
    then:
      - lambda: |-
          static const char *KIND[4] = {"電台", "專輯", "歌手", "播放清單"};
          static const uint32_t COLORS[8] = {0x8A5A33, 0x2F6E6A, 0x7A3E2B, 0x5E4A8A, 0x3B5BA5, 0x2C4A6E, 0x8A3E5C, 0x4E6B4A};
          int tab = tab5::lib_tab;
          lv_obj_t *pill[4] = {id(lb_t0), id(lb_t1), id(lb_t2), id(lb_t3)};
          lv_obj_t *pill_t[4] = {id(lb_t0_t), id(lb_t1_t), id(lb_t2_t), id(lb_t3_t)};
          for (int i = 0; i < 4; i++) {
            bool on = i == tab;
            lv_obj_set_style_border_color(pill[i], lv_color_hex(on ? ${c_accent} : ${c_line}), 0);
            lv_obj_set_style_bg_color(pill[i], lv_color_hex(${c_accent_soft}), 0);
            lv_obj_set_style_bg_opa(pill[i], on ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
            lv_obj_set_style_text_color(pill_t[i], lv_color_hex(on ? ${c_text} : ${c_text2}), 0);
          }
"""
ids = lambda p: "{" + ", ".join(f"id(lb_{p}{i})" for i in range(COLS * ROWS)) + "}"
head += f"""          lv_obj_t *btn[12] = {ids('b')};
          lv_obj_t *cov[12] = {ids('c')};
          lv_obj_t *mark[12] = {ids('m')};
          lv_obj_t *name[12] = {ids('n')};
          lv_obj_t *sub[12] = {ids('s')};
          std::vector<std::string> items;
          for (auto &it : tab5::split(tab5::lib_data[tab], ';'))
            if (!it.empty()) items.push_back(it);
          for (int i = 0; i < 12; i++) {{
            if (i >= (int) items.size()) {{ lv_obj_add_flag(btn[i], LV_OBJ_FLAG_HIDDEN); continue; }}
            lv_obj_remove_flag(btn[i], LV_OBJ_FLAG_HIDDEN);
            auto f = tab5::split(items[i], '|');
            const std::string &n = f[0];
            std::string s = f.size() > 1 && !f[1].empty() ? f[1] : KIND[tab];
            lv_label_set_text(name[i], n.c_str());
            lv_label_set_text(sub[i], s.c_str());
            lv_label_set_text(mark[i], tab5::first_char(n).c_str());
            lv_obj_set_style_bg_color(cov[i], lv_color_hex(COLORS[std::hash<std::string>{{}}(n) % 8]), 0);
            bool round = tab == 2;                       // 歌手用圓形
            lv_obj_set_width(cov[i], round ? {COVER_H} : {TILE_W});
            lv_obj_set_x(cov[i], round ? {(TILE_W - COVER_H) // 2} : 0);
            lv_obj_set_style_radius(cov[i], round ? {COVER_H // 2} : 18, 0);
          }}
          ESP_LOGI("library", "render tab %d: %d items", tab, (int) items.size());
          if (items.empty()) lv_obj_remove_flag(id(lb_empty), LV_OBJ_FLAG_HIDDEN);
          else lv_obj_add_flag(id(lb_empty), LV_OBJ_FLAG_HIDDEN);

  - id: lib_tab_set
    parameters:
      tab: int
    then:
      - lambda: 'tab5::lib_tab = tab;'
      - script.execute: lib_render

lvgl:
  pages:
    - id: pg_library
      bg_color: ${{c_bg}}
      scrollable: false
      on_load:
        - script.execute: lib_render
      widgets:
        - label: {{ text: "音樂", text_font: f28, x: 128, y: 26 }}
        - obj:
            x: 212
            y: 18
            width: 236
            height: 52
            radius: 26
            pad_all: 4
            bg_color: ${{c_card}}
            scrollable: false
            widgets:
              - button:
                  x: 0
                  y: 0
                  width: 112
                  height: 44
                  radius: 22
                  bg_opa: TRANSP
                  on_click: [ script.execute: {{ id: nav, page: 1 }} ]
                  widgets: [ label: {{ text: "播放中", align: CENTER, text_color: "${{c_text2}}" }} ]
              - button:
                  x: 116
                  y: 0
                  width: 112
                  height: 44
                  radius: 22
                  bg_color: ${{c_text}}
                  widgets: [ label: {{ text: "音樂庫", align: CENTER, text_color: "${{c_bg}}" }} ]

"""
body = ""
for i, (label, kind) in enumerate(TABS):
    w = 100 if len(label) <= 2 else 132
    x = 128 + sum((100 if len(l) <= 2 else 132) + 12 for l, _ in TABS[:i])
    body += f"""        - button:
            id: lb_t{i}
            x: {x}
            y: 96
            width: {w}
            height: 48
            radius: 24
            border_width: 1
            border_color: ${{c_line}}
            bg_opa: TRANSP
            on_click: [ script.execute: {{ id: lib_tab_set, tab: {i} }} ]
            widgets: [ label: {{ id: lb_t{i}_t, text: "{label}", align: CENTER, text_color: "${{c_text2}}" }} ]
"""
body += """        - button:
            x: 1200
            y: 96
            width: 48
            height: 48
            radius: 24
            bg_color: ${c_card}
            on_click:
              - homeassistant.event: { event: esphome.tab5_library_refresh }
            widgets: [ label: { text: "\\U000F0450", text_font: i24, align: CENTER, text_color: "${c_text2}" } ]
        - label:
            id: lb_empty
            hidden: true
            x: 128
            y: 300
            width: 1120
            text_align: CENTER
            text_color: ${c_text2}
            text: "這一類還沒有東西。\\n在 Music Assistant 把喜歡的項目加入最愛（星號），幾分鐘後就會出現在這裡。"
"""
for i in range(COLS * ROWS):
    r, c = divmod(i, COLS)
    x, y = X0 + c * (TILE_W + GAP_X), Y0 + r * ROW_H
    body += f"""        - button:
            id: lb_b{i}
            hidden: true
            x: {x}
            y: {y}
            width: {TILE_W}
            height: {ROW_H - 12}
            bg_opa: TRANSP
            on_click:
              - homeassistant.action:
                  action: script.tab5_play
                  data:
                    kind: !lambda 'static const char *K[4] = {{"radio", "album", "artist", "playlist"}}; return std::string(K[tab5::lib_tab]);'
                    idx: "{i}"
              - script.execute: {{ id: nav, page: 1 }}
            widgets:
              - obj:
                  id: lb_c{i}
                  x: 0
                  y: 0
                  width: {TILE_W}
                  height: {COVER_H}
                  radius: 18
                  pad_all: 0
                  scrollable: false
                  clickable: false
                  widgets:
                    - label: {{ id: lb_m{i}, text: "", text_font: f36, align: CENTER, text_color: 0xE8EBF0 }}
              - label: {{ id: lb_n{i}, text: "", text_font: f20, x: 0, y: {COVER_H + 8}, width: {TILE_W}, height: 28, long_mode: DOT }}
              - label: {{ id: lb_s{i}, text: "", x: 0, y: {COVER_H + 38}, width: {TILE_W}, height: 26, long_mode: DOT, text_color: "${{c_text2}}" }}
"""
OUT.write_text(head + body, encoding="utf-8")
print(OUT)
