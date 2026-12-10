#!/bin/sh
# 廚房 AIDU AY860 電量：從喇叭的 UPnP GetInfoEx 讀 BatteryPercent。
# 只用 http 查詢，不用 telnet、不改喇叭設定。
# getStatusEx 的 battery_percent 在原廠韌體裡寫死成 0，所以改走 UPnP。
# UPnP 埠號開機時會在 49152~49155 之間浮動，所以逐一嘗試。
# 輸出：{"pct":100,"flag":0}，讀不到時輸出 {}
IP="${1:-192.168.88.37}"
BODY='<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:GetInfoEx xmlns:u="urn:schemas-upnp-org:service:AVTransport:1"><InstanceID>0</InstanceID></u:GetInfoEx></s:Body></s:Envelope>'
for p in 49152 49153 49154 49155; do
  r=$(curl -s -m4 "http://$IP:$p/upnp/control/rendertransport1" \
      -H 'Content-Type: text/xml; charset="utf-8"' \
      -H 'SOAPACTION: "urn:schemas-upnp-org:service:AVTransport:1#GetInfoEx"' \
      -d "$BODY") || continue
  pct=$(echo "$r" | sed -n 's/.*<BatteryPercent>\([0-9]*\)<.*/\1/p')
  flag=$(echo "$r" | sed -n 's/.*<BatteryFlag>\([0-9]*\)<.*/\1/p')
  if [ -n "$pct" ]; then
    echo "{\"pct\":$pct,\"flag\":${flag:-0},\"port\":$p}"
    exit 0
  fi
done
echo '{}'
