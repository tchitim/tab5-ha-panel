#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""讀廚房 AIDU AY860 的電量,回報給 HA。

AY860 是 Linkplay 模組,電量不在 getStatusEx 裡(原廠韌體沒做),
但它的 MCU 會在內部序列埠 /dev/ttyS1 定時送 `MCU+BAT+<百分比>`。
這支程式 telnet 進喇叭、讀幾秒 ttyS1、抓出電量,寫成 HA 的
sensor.kitchen_speaker_battery。每 15 分鐘跑一次(cron)。

需要:
  /etc/ay860.pass        喇叭 telnet(admin)的密碼,chmod 600
  /etc/hifi-radio.env     裡面有 HA_TOKEN=...(書房螢幕已經在用)
設定看檔案最下面的註解。
"""
import socket
import re
import time
import json
import urllib.request

SPEAKER_HOST = "192.168.88.37"
SPEAKER_PORT = 23
USER = "admin"
PASS_FILE = "/etc/ay860.pass"
CAPTURE_SEC = 8                       # 讀 ttyS1 幾秒(電量約每 5 秒報一次)
HA_URL = "http://192.168.88.3:8123"
HA_ENV = "/etc/hifi-radio.env"
ENTITY = "sensor.kitchen_speaker_battery"


def cfg(path, key):
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith(key):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit(f"{path} 裡找不到 {key}")


def strip_iac(b):
    """拿掉 telnet 的 IAC 協商位元組,只留下文字。"""
    out = bytearray()
    i = 0
    while i < len(b):
        if b[i] == 0xFF:              # IAC
            nxt = b[i + 1] if i + 1 < len(b) else 0
            i += 3 if nxt in (0xFB, 0xFC, 0xFD, 0xFE) else 2
            continue
        out.append(b[i])
        i += 1
    return bytes(out)


def read_until(sock, marker, timeout=8):
    sock.settimeout(1.0)
    end = time.time() + timeout
    buf = b""
    while time.time() < end:
        try:
            d = sock.recv(4096)
        except socket.timeout:
            if marker in strip_iac(buf):
                break
            continue
        if not d:
            break
        buf += d
        if marker in strip_iac(buf):
            break
    return strip_iac(buf)


def get_battery():
    pw = open(PASS_FILE, encoding="utf-8").read().strip()
    s = socket.create_connection((SPEAKER_HOST, SPEAKER_PORT), timeout=8)
    try:
        read_until(s, b"login:")
        s.sendall(USER.encode() + b"\r\n")
        read_until(s, b"assword:")
        s.sendall(pw.encode() + b"\r\n")
        read_until(s, b"# ")
        # 背景讀 ttyS1 幾秒,用標記框住輸出方便切出來
        cmd = ("cat /dev/ttyS1 > /tmp/b & P=$!; sleep %d; kill $P 2>/dev/null; "
               "echo S_T_A_R_T; cat /tmp/b; echo E_N_D\r\n" % CAPTURE_SEC)
        s.sendall(cmd.encode())
        out = read_until(s, b"E_N_D", timeout=CAPTURE_SEC + 6).decode("ascii", "ignore")
        try:
            s.sendall(b"exit\r\n")
        except OSError:
            pass
    finally:
        s.close()
    seg = out.split("S_T_A_R_T", 1)[-1].split("E_N_D", 1)[0]
    hits = re.findall(r"MCU\+BAT\+(\d{1,3})", seg)
    vals = [int(h) for h in hits if 0 <= int(h) <= 100]
    return vals[-1] if vals else None


def push(pct):
    token = cfg(HA_ENV, "HA_TOKEN")
    body = json.dumps({
        "state": pct,
        "attributes": {
            "unit_of_measurement": "%",
            "device_class": "battery",
            "state_class": "measurement",
            "friendly_name": "廚房喇叭電量",
            "icon": "mdi:battery",
        },
    }).encode()
    req = urllib.request.Request(
        HA_URL + "/api/states/" + ENTITY, data=body, method="POST",
        headers={"Authorization": "Bearer " + token,
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        r.read()


def main():
    try:
        pct = get_battery()
    except Exception as e:
        print(time.strftime("%F %T"), "讀取失敗:", e)
        return
    if pct is None:
        print(time.strftime("%F %T"), "這次沒抓到 MCU+BAT(可忽略,下次再試)")
        return
    try:
        push(pct)
        print(time.strftime("%F %T"), "電量", pct, "%")
    except Exception as e:
        print(time.strftime("%F %T"), "回報 HA 失敗:", e)


if __name__ == "__main__":
    main()

# ── 安裝(在書房 Pi 上) ────────────────────────────────────
# 1. 放程式:
#      scp ~/Downloads/ay860_battery.py tim@192.168.88.47:/home/tim/
# 2. 存喇叭的 telnet 密碼(就是你登入用的那組,admin 的密碼):
#      echo '你的密碼' | sudo tee /etc/ay860.pass >/dev/null
#      sudo chmod 600 /etc/ay860.pass
# 3. 先手動跑一次,看有沒有抓到:
#      python3 /home/tim/ay860_battery.py
#      → 印出「電量 100 %」就成功了
# 4. 排程每 15 分鐘跑一次:
#      crontab -e
#    加一行:
#      */15 * * * * /usr/bin/python3 /home/tim/ay860_battery.py >> /tmp/ay860_batt.log 2>&1
