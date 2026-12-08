# Tab5 家庭面板

M5Stack Tab5（ESP32-P4，5 吋 1280×720）上的 Home Assistant 面板，用 ESPHome + LVGL 寫成，介面支援繁體中文和日本語。

部分做法參考 [Axellum/M5-Tab5-ESPHome-LVGL](https://github.com/Axellum/M5-Tab5-ESPHome-LVGL)（MIT），見 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。這不是它的分支：程式從頭寫，只借用經過驗證的設定和架構。

## 目標

- 橫向 1280×720，左側固定導覽列：首頁、音樂、房間、系統，加上語音鍵
- 音樂：封面、播放控制、音量，「播放到」七種組合，Music Assistant 音樂庫
- 房間：燈光（亮度、色溫、顏色）、聲霸、冷氣等，各房間溫濕度
- 系統：UPS、網路與服務狀態、面板設定
- 語音：本機喚醒詞「Okay Nabu」與「Stop」
- LD2410C 雷達：有人才亮螢幕，沒人切待機畫面
- HA 有變化才推送，面板不輪詢

設計規格見 [docs/design.md](docs/design.md)。

![首頁](docs/screenshots/home.png)
![音樂](docs/screenshots/music.png)

更多畫面在 [docs/screenshots](docs/screenshots)（電腦預覽、假資料）。

## 目錄

| 路徑 | 內容 |
|---|---|
| `esphome/tab5.yaml` | 實機主設定 |
| `esphome/preview.yaml` | 在電腦上預覽畫面（SDL 視窗，假資料） |
| `esphome/packages/entities.yaml` | 面板用到的 HA 實體，名稱不同就改這裡 |
| `esphome/packages/` | 主機板、三種螢幕版本、音訊、語音、字型、各頁面、HA 資料連動 |
| `esphome/fonts/` | 字集（繁中、日文、拉丁擴充、介面用字）與 MDI 圖示字型 |
| `ha/packages/` | HA 端：`tab5.yaml`（音樂狀態、控制腳本、五天預報）、`network.yaml`（RB5009 流量） |
| `docs/` | 設計規格 |
| `tools/ui_glyphs.py` | 改了畫面上的中文後，重新產生介面字集 |

## 安裝

### Home Assistant 端

把 `ha/packages/tab5.yaml` 和 `ha/packages/network.yaml` 複製到 HA 的 `config/packages/`，重新啟動。
會多出 `sensor.tab5_music`、`sensor.tab5_forecast`、`sensor.tab5_library`、`script.tab5_music`、`script.tab5_play` 和四個網路流量感測器。音樂庫的播放會呼叫 `script.play_music`（music_voice.yaml）。

`tab5.yaml` 預設天氣實體是 `weather.forecast_home`，播放器沿用 `radio_box.yaml` 的三台；不同的話改檔案裡的名稱。

### 面板韌體

```bash
cd esphome
cp secrets.example.yaml secrets.yaml     # 填 Wi-Fi、OTA 密碼、API 金鑰（openssl rand -base64 32）
# 編輯 tab5.yaml：display_variant 照背面貼紙改成 st7123 / st7121 / ili9881c
# 編輯 packages/entities.yaml：確認 UPS、網路、溫濕度、情境的實體 ID
esphome run tab5.yaml                    # 第一次用 USB-C 線，之後可以無線更新
```

裝好後在 HA 的 ESPHome 整合加入裝置，並在裝置設定裡打開「允許裝置執行 Home Assistant 動作」，面板的按鈕才能控制 HA。

### 選配：LD2410C 雷達

在 `tab5.yaml` 的 `packages:` 加一行 `presence: !include packages/presence-ld2410.yaml`。

## 在電腦上預覽

需要 Linux 或 macOS 加 SDL2（Ubuntu：`apt install libsdl2-dev`）。

```bash
cd esphome
esphome compile preview.yaml
PREVIEW_PAGE=0 .esphome/build/tab5-preview/.pioenvs/tab5-preview/program
```

`PREVIEW_PAGE`：0 首頁、1 音樂、2 房間、3 系統、4 音樂庫（`PREVIEW_TAB` 0–3 選分頁）、9 待機、10 播放到、11 語音、12 停電。

### S3-BOX-3

`esphome/box3.yaml` 是 S3-BOX-3 的新版韌體，畫面和 Tab5 同一套設計（共用 `packages/theme.yaml`）。
硬體、語音、計時器、螢幕保護、IR 冷氣都從舊的 `esphome-web-cc04cc.yaml` 轉過來（`packages/box3-hardware.yaml`），
裝置名稱不變（`esp32-s3box-3`），HA 裡的實體會接續使用。實體在 `packages/box3-entities.yaml`。

需要 HA 端先裝好 `ha/packages/tab5.yaml`（音樂改讀 `sensor.tab5_music`）。

```bash
esphome run box3.yaml              # 可以無線更新
```

舊版的設定頁（螢幕保護時間、喚醒詞位置等細項）改成在 HA 的裝置頁調整；面板上的「設定」只留常用的幾個開關。

電腦預覽：

```bash
esphome compile box3-preview.yaml
PREVIEW_PAGE=0 .esphome/build/box3-preview/.pioenvs/box3-preview/program
```

`PREVIEW_PAGE`：0 主畫面、1 燈條、2 播放中、3 控制、4 播放到、5 設定、9 待機、11 語音、12 計時結束、13 通知。截圖在 [docs/screenshots/box3](docs/screenshots/box3)。

## 硬體

- M5Stack Tab5：螢幕驅動有 ILI9881C、ST7123、ST7121 三版，看機身背面貼紙
- （選配）HLK-LD2410C 人體存在雷達，接 Grove Port A
- 需求：ESPHome 2026.11 以上、Home Assistant 2026.11 以上

## 狀態

第一版（0.1.0）：首頁、音樂、房間（溫濕度）、系統、待機、播放到、語音、停電警示。
電腦預覽和 ESP32-P4 韌體都編譯通過，還沒在實機上跑過。

接下來：房間的裝置磚與燈光細節頁、音樂庫、網路流量圖、淺色主題、日本語介面。
