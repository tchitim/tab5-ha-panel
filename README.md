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

## 目錄

| 路徑 | 內容 |
|---|---|
| `esphome/` | Tab5 韌體設定（主檔與 `packages/`） |
| `esphome/packages/` | 硬體、螢幕版本、音訊、語音、各頁面 |
| `esphome/fonts/` | 字型與字集（繁中、日文） |
| `ha/packages/` | Home Assistant 端的推送自動化、腳本、範本感測器 |
| `docs/` | 設計規格、決策紀錄 |
| `tools/` | 字集產生、在電腦上渲染畫面等工具 |

## 硬體

- M5Stack Tab5：螢幕驅動有 ILI9881C、ST7123、ST7121 三版，看機身背面貼紙
- （選配）HLK-LD2410C 人體存在雷達，接 Grove Port A
- 需求：ESPHome 2026.11 以上、Home Assistant 2026.11 以上

## 狀態

規劃中。介面草圖已完成第一版，程式尚未開始。
