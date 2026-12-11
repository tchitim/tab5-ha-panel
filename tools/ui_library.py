#!/usr/bin/env python3
"""產生 esphome/packages/ui-library.yaml：音樂庫頁（電台 / 專輯 / 歌手 / 播放清單，每類 12 個；點歌手進歌手頁）。

12 格磚塊的 YAML 幾乎一樣，用這支程式產生比較不會打錯。改版面就改這裡再執行：
  python3 tools/ui_library.py
"""
import pathlib

OUT = pathlib.Path(__file__).resolve().parent.parent / "esphome" / "packages" / "ui-library.yaml"

COLS, ROWS = 6, 2
X0, Y0 = 128, 168            # 磚塊區左上角
TILE_W, COVER_H = 170, 170   # 一格寬度、封面高度（正方形，縮圖 170x170）
GAP_X, ROW_H = 20, 246       # 欄距、列距（封面 + 名稱 + 副標）
TABS = [("電台", "radio"), ("專輯", "album"), ("歌手", "artist"), ("播放清單", "playlist")]

head = f"""# 自動產生：python3 tools/ui_library.py（不要直接改這個檔）
# 音樂・音樂庫：HA 的 sensor.tab5_library / tab5_artist 一格給一個屬性（名稱|副標|縮圖網址），點一下用目前的播放位置播放。

text_sensor:
"""
# 一格一個屬性「名稱|副標|縮圖網址」（HA 傳給面板的字串一個最多 255 個字，整串清單會被截斷）
SOURCES = [(0, "e_library", "radio"), (1, "e_library", "album"), (2, "e_library", "artist"),
           (3, "e_library", "playlist"), (4, "e_artist", "album"), (5, "e_artist", "track")]
for slot, ent, attr in SOURCES:
    for i in range(COLS * ROWS):
        head += f"""  - platform: homeassistant
    id: ha_lib_{slot}_{i}
    entity_id: ${{{ent}}}
    attribute: {attr}_{i}
    internal: true
    filters:
      - lambda: 'return tab5::tc(x);'
    on_value:
      - lambda: 'tab5::lib_item[{slot}][{i}] = x;'
      - script.execute: lib_render_soon
"""
for k, attr in enumerate(("album_pages", "track_pages")):
    head += f"""  - platform: homeassistant          # 歌手頁這一類總共幾頁
    id: ha_art_pages_{k}
    entity_id: ${{e_artist}}
    attribute: {attr}
    internal: true
    on_value:
      - lambda: 'tab5::lib_pages[{k}] = atoi(x.c_str());'
      - script.execute: lib_render_soon
"""
head += """  - platform: homeassistant          # 每次搜尋完都會變，用來結束「載入中」
    id: ha_art_ts
    entity_id: ${e_artist}
    attribute: ts
    internal: true
    on_value:
      - lambda: 'tab5::lib_loading = false; tab5::lib_timeout = false;'
      - script.execute: lib_render_soon
"""

head += """
script:
  # 一次會進來好幾十個屬性，等 80 毫秒沒有新的才重畫一次
  - id: lib_render_soon
    mode: restart
    then:
      - delay: 80ms
      - script.execute: lib_render

  - id: lib_render
    then:
      - lambda: |-
          static const char *KIND[6] = {"電台", "專輯", "歌手", "播放清單", "專輯", "歌曲"};
          static const uint32_t COLORS[8] = {0x8A5A33, 0x2F6E6A, 0x7A3E2B, 0x5E4A8A, 0x3B5BA5, 0x2C4A6E, 0x8A3E5C, 0x4E6B4A};
          int tab = tab5::lib_tab;
          bool detail = tab >= 4;                       // 歌手頁
          if (detail) {
            lv_obj_add_flag(id(lb_cats), LV_OBJ_FLAG_HIDDEN);
            lv_obj_remove_flag(id(lb_det), LV_OBJ_FLAG_HIDDEN);
            lv_label_set_text(id(lb_art_name), tab5::lib_artist.c_str());
            // 分頁：超過一頁才顯示「‹ 1/3 ›」
            int pages = tab5::lib_pages[tab - 4], page = tab5::lib_page[tab - 4];
            if (pages > 1) {
              lv_obj_remove_flag(id(lb_pager), LV_OBJ_FLAG_HIDDEN);
              lv_label_set_text(id(lb_page_t), str_sprintf("%d/%d", page + 1, pages).c_str());
              lv_obj_set_style_opa(id(lb_prev), page > 0 ? LV_OPA_COVER : LV_OPA_30, 0);
              lv_obj_set_style_opa(id(lb_next), page + 1 < pages ? LV_OPA_COVER : LV_OPA_30, 0);
            } else {
              lv_obj_add_flag(id(lb_pager), LV_OBJ_FLAG_HIDDEN);
            }
          } else {
            lv_obj_remove_flag(id(lb_cats), LV_OBJ_FLAG_HIDDEN);
            lv_obj_add_flag(id(lb_det), LV_OBJ_FLAG_HIDDEN);
          }
          lv_obj_t *pill[6] = {id(lb_t0), id(lb_t1), id(lb_t2), id(lb_t3), id(lb_t4), id(lb_t5)};
          lv_obj_t *pill_t[6] = {id(lb_t0_t), id(lb_t1_t), id(lb_t2_t), id(lb_t3_t), id(lb_t4_t), id(lb_t5_t)};
          for (int i = 0; i < 6; i++) {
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
          if (!(detail && tab5::lib_loading))
            for (auto &it : tab5::lib_item[tab])
              if (!it.empty()) items.push_back(it);
          for (int i = 0; i < 12; i++) {{
            if (i >= (int) items.size()) {{
              lv_obj_add_flag(btn[i], LV_OBJ_FLAG_HIDDEN);
              tab5::tile_want[i] = "";
              continue;
            }}
            lv_obj_remove_flag(btn[i], LV_OBJ_FLAG_HIDDEN);
            auto f = tab5::split(items[i], '|');
            tab5::tile_want[i] = f.size() > 2 ? f[2] : "";
            const std::string &n = f[0];
            std::string s = f.size() > 1 && !f[1].empty() ? f[1] : KIND[tab];
            lv_label_set_text(name[i], n.c_str());
            lv_label_set_text(sub[i], s.c_str());
            lv_label_set_text(mark[i], tab5::first_char(n).c_str());
            lv_obj_set_style_bg_color(cov[i], lv_color_hex(COLORS[std::hash<std::string>{{}}(n) % 8]), 0);
            lv_obj_set_style_radius(cov[i], tab == 2 ? {COVER_H // 2} : 18, 0);    // 歌手用圓形
          }}
          ESP_LOGD("library", "render tab %d: %d items", tab, (int) items.size());
          if (detail && tab5::lib_loading)
            lv_label_set_text(id(lb_empty), "載入中…");
          else if (detail && tab5::lib_timeout)
            lv_label_set_text(id(lb_empty), "HA 沒有回應，請再試一次。");
          else if (detail)
            lv_label_set_text(id(lb_empty), tab == 4 ? "找不到這位歌手的專輯。" : "找不到這位歌手的歌曲。");
          else
            lv_label_set_text(id(lb_empty), "這一類還沒有東西。\\n在 Music Assistant 把喜歡的項目加入最愛（星號），幾分鐘後就會出現在這裡。");
          if (items.empty()) lv_obj_remove_flag(id(lb_empty), LV_OBJ_FLAG_HIDDEN);
          else lv_obj_add_flag(id(lb_empty), LV_OBJ_FLAG_HIDDEN);
      - script.execute: tile_load          # 縮圖：packages/tiles.yaml（實機）或 preview/tiles-host.yaml

  - id: lib_tab_set
    parameters:
      tab: int
    then:
      - lambda: 'tab5::lib_tab = tab;'
      - script.execute: lib_render

  # 點歌手：切到歌手頁（專輯），請 HA 搜尋他的專輯和歌曲
  - id: lib_open_artist
    mode: restart
    parameters:
      idx: int
    then:
      - lambda: |-
          std::vector<std::string> items;
          for (auto &it : tab5::lib_item[2])
            if (!it.empty()) items.push_back(it);
          tab5::lib_artist = idx < (int) items.size() ? tab5::split(items[idx], '|')[0] : "";
          tab5::lib_artist_idx = idx;
          tab5::lib_page[0] = tab5::lib_page[1] = 0;
          tab5::lib_pages[0] = tab5::lib_pages[1] = 0;
          for (auto &it : tab5::lib_item[4]) it.clear();      // 上一位歌手的清單先清掉
          for (auto &it : tab5::lib_item[5]) it.clear();
          tab5::lib_tab = 4;
      - script.execute: lib_artist_fetch

  # 歌手頁換頁：delta = -1 / +1（目前這一類：專輯或歌曲）
  - id: lib_page_step
    parameters:
      delta: int
    then:
      - if:
          condition:
            lambda: |-
              int k = tab5::lib_tab - 4;
              if (k < 0 || k > 1 || tab5::lib_loading) return false;
              int p = tab5::lib_page[k] + delta;
              if (p < 0 || p >= tab5::lib_pages[k]) return false;
              tab5::lib_page[k] = p;
              for (auto &it : tab5::lib_item[tab5::lib_tab]) it.clear();
              return true;
          then:
            - script.execute: lib_artist_fetch

  # 請 HA 搜尋這位歌手的專輯和歌曲（帶目前的頁數）
  - id: lib_artist_fetch
    mode: restart
    then:
      - lambda: 'tab5::lib_loading = true; tab5::lib_timeout = false;'
      - script.execute: lib_render
      - homeassistant.event:
          event: esphome.tab5_artist
          data:
            idx: !lambda 'return to_string(tab5::lib_artist_idx);'
            apage: !lambda 'return to_string(tab5::lib_page[0]);'
            tpage: !lambda 'return to_string(tab5::lib_page[1]);'
      # 15 秒都沒回應（HA 沒裝 tab5.yaml、搜尋失敗…）就別一直轉
      - delay: 15s
      - if:
          condition: {{ lambda: 'return tab5::lib_loading;' }}
          then:
            - lambda: 'tab5::lib_loading = false; tab5::lib_timeout = true;'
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
def pill(i, label, x, w):
    return f"""              - button:
                  id: lb_t{i}
                  x: {x}
                  y: 0
                  width: {w}
                  height: 48
                  radius: 24
                  border_width: 1
                  border_color: ${{c_line}}
                  bg_opa: TRANSP
                  on_click: [ script.execute: {{ id: lib_tab_set, tab: {i} }} ]
                  widgets: [ label: {{ id: lb_t{i}_t, text: "{label}", align: CENTER, text_color: "${{c_text2}}" }} ]
"""

PLAIN = """            x: 128
            y: 96
            width: 1060
            height: 48
            bg_opa: TRANSP
            pad_all: 0
            radius: 0
            scrollable: false
"""
body = "        - obj:                       # 四個分類\n            id: lb_cats\n" + PLAIN + "            widgets:\n"
x = 0
for i, (label, kind) in enumerate(TABS):
    w = 100 if len(label) <= 2 else 132
    body += pill(i, label, x, w)
    x += w + 12
body += "        - obj:                       # 歌手頁：返回、名字、專輯 / 歌曲、播放全部\n            id: lb_det\n            hidden: true\n" + PLAIN + """            widgets:
              - button:
                  x: 0
                  y: 0
                  width: 48
                  height: 48
                  radius: 24
                  bg_color: ${c_card}
                  on_click: [ script.execute: { id: lib_tab_set, tab: 2 } ]
                  widgets: [ label: { text: "\\U000F0141", text_font: i24, align: CENTER } ]
              - label: { id: lb_art_name, text: "", text_font: f24, x: 64, y: 8, width: 300, height: 34, long_mode: DOT }
"""
body += pill(4, "專輯", 380, 100) + pill(5, "歌曲", 492, 100)
body += """              - obj:                 # 換頁：‹ 1/3 ›（超過一頁才出現）
                  id: lb_pager
                  hidden: true
                  x: 632
                  y: 0
                  width: 208
                  height: 48
                  bg_opa: TRANSP
                  border_width: 0
                  pad_all: 0
                  radius: 0
                  scrollable: false
                  widgets:
                    - button:
                        id: lb_prev
                        x: 0
                        y: 0
                        width: 56
                        height: 48
                        radius: 24
                        bg_color: ${c_card}
                        on_click: [ script.execute: { id: lib_page_step, delta: -1 } ]
                        widgets: [ label: { text: "\\U000F0141", text_font: i24, align: CENTER } ]
                    - label: { id: lb_page_t, text: "1/1", x: 56, y: 12, width: 96, text_align: CENTER, text_color: "${c_text2}" }
                    - button:
                        id: lb_next
                        x: 152
                        y: 0
                        width: 56
                        height: 48
                        radius: 24
                        bg_color: ${c_card}
                        on_click: [ script.execute: { id: lib_page_step, delta: 1 } ]
                        widgets: [ label: { text: "\\U000F0142", text_font: i24, align: CENTER } ]
"""
body += """              - button:
                  x: 872
                  y: 0
                  width: 176
                  height: 48
                  radius: 24
                  bg_color: ${c_accent}
                  on_click:
                    - homeassistant.action:
                        action: script.tab5_play
                        data: { kind: artist_all, idx: "0" }
                    - script.execute: { id: nav, page: 1 }
                  widgets:
                    - label: { text: "\\U000F040A", text_font: i24, x: 18, align: LEFT_MID, text_color: "${c_bg}" }
                    - label: { text: "播放全部", x: 52, align: LEFT_MID, text_color: "${c_bg}" }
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
              - if:
                  condition: {{ lambda: 'return tab5::lib_tab == 2;' }}
                  then:
                    - script.execute: {{ id: lib_open_artist, idx: {i} }}
                  else:
                    - homeassistant.action:
                        action: script.tab5_play
                        data:
                          kind: !lambda 'static const char *K[6] = {{"radio", "album", "artist", "playlist", "artist_album", "artist_track"}}; return std::string(K[tab5::lib_tab]);'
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
                  clip_corner: true
                  widgets:
                    - label: {{ id: lb_m{i}, text: "", text_font: f36, align: CENTER, text_color: 0xE8EBF0 }}
                    - image: {{ id: lb_i{i}, src: tile_{i}, align: CENTER, hidden: true }}
              - label: {{ id: lb_n{i}, text: "", text_font: f20, x: 0, y: {COVER_H + 8}, width: {TILE_W}, height: 28, long_mode: DOT }}
              - label: {{ id: lb_s{i}, text: "", x: 0, y: {COVER_H + 38}, width: {TILE_W}, height: 26, long_mode: DOT, text_color: "${{c_text2}}" }}
"""
OUT.write_text(head + body, encoding="utf-8")
print(OUT)

N = COLS * ROWS
IMGS = "{" + ", ".join(f"id(lb_i{i})" for i in range(N)) + "}"
tiles = f"""# 自動產生：python3 tools/ui_library.py（不要直接改這個檔）
# 音樂庫磚塊的縮圖：{N} 格各一張 {COVER_H}x{COVER_H}，一次只下載一張，照順序排隊。
# tile_want = 畫面上這格要的網址；tile_have = 這格已經載好（或試過失敗）的網址。

image:
"""
for i in range(N):
    tiles += f"""  - platform: online_image
    id: tile_{i}
    url: "http://127.0.0.1/none.jpg"
    format: AUTO
    type: RGB565
    resize: {COVER_H}x{COVER_H}
    on_download_finished:
      - lvgl.image.update: {{ id: lb_i{i}, src: tile_{i} }}
      - lambda: 'tab5::tile_done({i}, true);'
      - script.execute: tile_load
    on_error:
      - lambda: 'tab5::tile_done({i}, false);'
      - script.execute: tile_load
"""
tiles += f"""
script:
  - id: tile_load
    mode: restart
    then:
      - lambda: |-
          lv_obj_t *img[{N}] = {IMGS};
          for (int i = 0; i < {N}; i++) {{
            bool ready = !tab5::tile_want[i].empty() && tab5::tile_want[i] == tab5::tile_have[i] && tab5::tile_ok[i];
            if (ready) lv_obj_remove_flag(img[i], LV_OBJ_FLAG_HIDDEN);
            else lv_obj_add_flag(img[i], LV_OBJ_FLAG_HIDDEN);
          }}
          // 上一張卡住超過 20 秒就放掉
          if (tab5::tile_busy >= 0 && millis() - tab5::tile_since > 20000) tab5::tile_busy = -1;
          tab5::tile_next = -1;
          if (tab5::tile_busy < 0)
            for (int i = 0; i < {N}; i++)
              if (!tab5::tile_want[i].empty() && tab5::tile_want[i] != tab5::tile_have[i]) {{
                tab5::tile_next = tab5::tile_busy = i;
                tab5::tile_req[i] = tab5::tile_want[i];
                tab5::tile_since = millis();
                break;
              }}
"""
for i in range(N):
    tiles += f"""      - if:
          condition: {{ lambda: 'return tab5::tile_next == {i};' }}
          then:
            - online_image.set_url: {{ id: tile_{i}, url: !lambda 'return tab5::tile_req[{i}];' }}
"""
(OUT.parent / "tiles.yaml").write_text(tiles, encoding="utf-8")

host = """# 自動產生：python3 tools/ui_library.py。預覽用：不下載，有縮圖網址的格子一律顯示同一張圖。
image:
"""
for i in range(N):
    host += f"""  - file: preview/cover.png
    id: tile_{i}
    type: RGB565
    resize: {COVER_H}x{COVER_H}
"""
host += f"""
script:
  - id: tile_load
    then:
      - lambda: |-
          lv_obj_t *img[{N}] = {IMGS};
          for (int i = 0; i < {N}; i++) {{
            if (tab5::tile_want[i].empty()) lv_obj_add_flag(img[i], LV_OBJ_FLAG_HIDDEN);
            else lv_obj_remove_flag(img[i], LV_OBJ_FLAG_HIDDEN);
          }}
"""
(OUT.parent.parent / "preview" / "tiles-host.yaml").write_text(host, encoding="utf-8")
