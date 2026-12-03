// Tab5 面板的小工具函式：天氣圖示與文字、時間格式、星期
#pragma once
#include <string>
#include <cstdio>
#include <cmath>
#include <vector>

namespace tab5 {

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

}  // namespace tab5
