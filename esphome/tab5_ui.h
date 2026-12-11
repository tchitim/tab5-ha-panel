// Tab5 面板的小工具函式：天氣圖示與文字、時間格式、星期
#pragma once
#include <string>
#include <cstdio>
#include <cmath>
#include <vector>
#include <cctype>
#include "tab5_s2t.h"

namespace tab5 {

// 簡體 → 繁體：把不是繁體常用字的簡體字換掉（對照表 tab5_s2t.h），其他原樣。
// HA 傳來的歌名、歌手、專輯、語音辨識文字顯示前都過一次，不然會變成方框。
// 有平假名 / 片假名的字串是日文，整串不動（日文的「数、来、国」不該變成舊字體）。
inline std::string tc(const std::string &in) {
  std::string out;
  out.reserve(in.size());
  size_t i = 0, n = in.size();
  for (size_t k = 0; k + 2 < n; k++) {
    unsigned char a = in[k], b = in[k + 1];
    // U+3040–U+30FF = E3 81 80 … E3 83 BF
    if (a == 0xE3 && b >= 0x81 && b <= 0x83) return in;
  }
  while (i < n) {
    unsigned char c = in[i];
    // 只處理 3 位元組的 UTF-8（U+0800–U+FFFF，中日文都在這裡）
    if ((c & 0xF0) == 0xE0 && i + 2 < n) {
      uint16_t cp = ((c & 0x0F) << 12) | ((in[i + 1] & 0x3F) << 6) | (in[i + 2] & 0x3F);
      int lo = 0, hi = S2T_N - 1;
      while (lo <= hi) {
        int mid = (lo + hi) / 2;
        if (S2T[mid][0] == cp) { cp = S2T[mid][1]; break; }
        if (S2T[mid][0] < cp) lo = mid + 1; else hi = mid - 1;
      }
      out += (char) (0xE0 | (cp >> 12));
      out += (char) (0x80 | ((cp >> 6) & 0x3F));
      out += (char) (0x80 | (cp & 0x3F));
      i += 3;
    } else {
      out += (char) c;
      i++;
    }
  }
  return out;
}

// HA 天氣狀態 → MDI 圖示
inline const char *weather_icon(const std::string &c) {
  if (c == "sunny") return "\U000F0599";
  if (c == "clear-night") return "\U000F0594";
  if (c == "partlycloudy") return "\U000F0595";
  if (c == "cloudy") return "\U000F0590";
  if (c == "rainy") return "\U000F0597";
  if (c == "pouring") return "\U000F0596";
  if (c == "lightning" || c == "lightning-rainy") return "\U000F0593";
  if (c == "fog") return "\U000F0591";
  if (c == "snowy" || c == "snowy-rainy" || c == "hail") return "\U000F0598";
  if (c == "windy" || c == "windy-variant") return "\U000F059D";
  return "\U000F0590";
}

// HA 天氣狀態 → 中文
inline const char *weather_zh(const std::string &c) {
  if (c == "sunny") return "晴";
  if (c == "clear-night") return "晴朗";
  if (c == "partlycloudy") return "多雲時晴";
  if (c == "cloudy") return "多雲";
  if (c == "rainy") return "下雨";
  if (c == "pouring") return "大雨";
  if (c == "lightning" || c == "lightning-rainy") return "雷雨";
  if (c == "fog") return "有霧";
  if (c == "snowy" || c == "snowy-rainy") return "下雪";
  if (c == "hail") return "冰雹";
  if (c == "windy" || c == "windy-variant") return "強風";
  if (c == "exceptional") return "特殊天氣";
  return "—";
}

inline const char *weekday_zh(int dow) {  // 1 = 星期日（ESPTime.day_of_week）
  static const char *n[] = {"日", "一", "二", "三", "四", "五", "六"};
  return (dow >= 1 && dow <= 7) ? n[dow - 1] : "";
}

// 秒數 → m:ss 或 h:mm:ss
inline std::string mmss(float sec) {
  if (std::isnan(sec) || sec < 0) return "";
  int s = (int) sec;
  char b[16];
  if (s >= 3600) snprintf(b, sizeof(b), "%d:%02d:%02d", s / 3600, (s / 60) % 60, s % 60);
  else snprintf(b, sizeof(b), "%d:%02d", s / 60, s % 60);
  return b;
}

// 數字 → 文字，NaN 顯示「—」
inline std::string num(float v, int decimals, const char *suffix = "") {
  if (std::isnan(v)) return "—";
  char b[24];
  snprintf(b, sizeof(b), "%.*f%s", decimals, v, suffix);
  return b;
}

inline std::vector<std::string> split(const std::string &s, char sep) {
  std::vector<std::string> out;
  size_t start = 0;
  while (true) {
    size_t p = s.find(sep, start);
    out.push_back(s.substr(start, p == std::string::npos ? std::string::npos : p - start));
    if (p == std::string::npos) break;
    start = p + 1;
  }
  return out;
}

// 音樂庫：每類 12 格「名稱|副標|縮圖網址」（0 電台、1 專輯、2 歌手、3 播放清單、4 歌手的專輯、5 歌手的歌曲）
inline std::string lib_item[6][12];
inline int lib_tab = 0;
inline std::string lib_artist;        // 歌手頁的歌手名字
inline int lib_artist_idx = -1;       // 歌手頁是歌手清單的第幾個（換頁時重送給 HA）
inline int lib_page[2] = {0, 0};      // 歌手頁目前第幾頁：[0] 專輯、[1] 歌曲
inline int lib_pages[2] = {0, 0};     // 各有幾頁（HA 回報）
inline bool lib_loading = false;      // 歌手頁等 HA 搜尋中
inline bool lib_timeout = false;      // 等太久沒回應

// 字串的第一個字（UTF-8），拉丁字母轉大寫，給音樂庫磚塊當代表字
inline std::string first_char(const std::string &s) {
  if (s.empty()) return "";
  unsigned char c = s[0];
  size_t n = c < 0x80 ? 1 : (c >> 5) == 6 ? 2 : (c >> 4) == 14 ? 3 : 4;
  std::string out = s.substr(0, n);
  if (n == 1) out[0] = toupper(c);
  return out;
}

// 音樂庫縮圖的排隊狀態（packages/tiles.yaml）
inline std::string tile_want[12];     // 畫面上這格要顯示的圖
inline std::string tile_have[12];     // 這格已經載過的圖（成功或失敗）
inline std::string tile_req[12];      // 正在下載的那張
inline bool tile_ok[12] = {};         // tile_have 是不是成功載入
inline int tile_busy = -1;            // 正在下載第幾格（-1 = 沒有）
inline int tile_next = -1;
inline uint32_t tile_since = 0;

inline void tile_done(int i, bool ok) {
  tile_have[i] = tile_req[i];
  tile_ok[i] = ok;
  if (tile_busy == i) tile_busy = -1;
}

}  // namespace tab5
