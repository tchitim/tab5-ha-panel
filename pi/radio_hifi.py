#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Hi-Fi Internet Radio
Raspberry Pi 3 + ES9023 I2S DAC + ST7789 320x240 SPI TFT + EC11 + K0
驅動:spidev 手寫(與 I2S 共存),MADCTL 0x60 橫向

顯示來源:
  - MPD 自己在播電台 → 電台 / 歌名(原本的畫面)
  - Music Assistant 在播(squeezelite「Study-HiFi」)→ 從 Home Assistant 讀
    歌名 / 歌手 / 專輯 / 封面 / 進度 / 播放位置

書房在 MA 有兩個身分(同一顆 DAC):squeezelite 單獨播、AirPlay 和別的房間同步。
畫面顯示正在播的那一個,旋鈕 / 按鈕也控制那一個。

DAC 只能一個程式用(bit-perfect,不用 dmix):
  - 按 K0 / 旋鈕要播電台 → 先請 HA 停掉 Study-HiFi,等 squeezelite 放開 DAC 再播
  - MA 開始播 → 自動停掉電台,讓出 DAC
  - 長按 K0(1.2 秒):MA 播放中 → 切到電台;電台播放中 → 停止電台
  squeezelite 要加 -C(閒置幾秒後放開 DAC),例如 SB_EXTRA_ARGS="-C 2"

畫面只在內容改變時重畫(分區更新),VU 表用預先算好的圖。

設定檔 /etc/hifi-radio.env(每行 KEY=VALUE,全部都可以不寫):
  HA_URL=http://192.168.88.3:8123
  HA_TOKEN=...                         HA 長期 token(沒有就只顯示 MPD)
  HA_ENTITY=media_player.study_hifi    Music Assistant 裡 squeezelite 的實體(書房單獨播)
  HA_ENTITY2=media_player.mpd_192_168_88_47   同一台 Pi 的 AirPlay(shairport-sync;和別的房間同步時用)
  HA_OUTPUT_ENTITY=input_select.radio_output   播放位置選單(空白 = 不顯示)
  HA_OUTPUT_MATCH=書房,全部            選單值含這些字才算「這台有在播」
  MA_HOST=192.168.88.3                 Music Assistant 主機(辨識 MA 送到 MPD 的串流)
  VU_FIFO=/var/lib/mpd/vu.fifo         MPD fifo 輸出(真實 VU;沒有就用模擬)
  VU_DELAY=0.30                        VU 延後幾秒,對齊喇叭實際出聲
  VU_STYLE=spectrum                    spectrum = 直的頻譜(20 條);bars = 橫的 L / R 兩條
  BL_PIN=                              背光接的 GPIO(BCM);空白 = 用軟體調暗
  BL_ACTIVE_LOW=0
  DIM_IDLE_MIN=10                      停止播放幾分鐘後調暗(0 = 不調暗)
  DIM_IDLE_LEVEL=25                    待機亮度 %
  NIGHT_HOURS=23-7                     夜間時段(空白 = 不啟用)
  NIGHT_LEVEL=50                       夜間亮度 %
"""
import spidev
import RPi.GPIO as GPIO
from PIL import Image, ImageDraw, ImageFont
from mpd import MPDClient
from gpiozero import RotaryEncoder, Button
import collections
import datetime
import io
import json
import math
import os
import random
import signal
import threading
import time
import urllib.request
import numpy as np


# ===== 設定檔 =====
def load_env(path):
    cfg = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    cfg[k.strip()] = v.strip().strip('"').strip("'")
    except Exception as e:
        print("讀不到", path, e)
    return cfg


_env = load_env(os.environ.get("HIFI_RADIO_ENV", "/etc/hifi-radio.env"))


def cfg_str(key, default=""):
    return _env.get(key, default)


def cfg_num(key, default):
    try:
        return float(_env.get(key, default))
    except (TypeError, ValueError):
        return float(default)


HA_URL = cfg_str("HA_URL", "http://192.168.88.3:8123").rstrip("/")
HA_TOKEN = cfg_str("HA_TOKEN")
HA_ENTITY = cfg_str("HA_ENTITY", "media_player.study_hifi")
HA_ENTITY2 = cfg_str("HA_ENTITY2", "media_player.mpd_192_168_88_47")
HA_ENTITIES = [e for e in (HA_ENTITY, HA_ENTITY2) if e]
_ha_active = {'entity': HA_ENTITY}      # 目前在播(畫面顯示、旋鈕控制)的是哪個身分
HA_OUTPUT_ENTITY = cfg_str("HA_OUTPUT_ENTITY", "input_select.radio_output")
HA_OUTPUT_MATCH = [w for w in cfg_str("HA_OUTPUT_MATCH", "書房,全部").split(",") if w]
MA_HOST = cfg_str("MA_HOST", "192.168.88.3")
VU_FIFO = cfg_str("VU_FIFO", "/var/lib/mpd/vu.fifo")
VU_DELAY = cfg_num("VU_DELAY", 0.30)
VU_STYLE = cfg_str("VU_STYLE", "spectrum").lower()
BL_PIN = cfg_str("BL_PIN")
BL_ACTIVE_LOW = cfg_str("BL_ACTIVE_LOW", "0") in ("1", "true", "yes")
DIM_IDLE_MIN = cfg_num("DIM_IDLE_MIN", 10)
DIM_IDLE_LEVEL = max(0.05, min(1.0, cfg_num("DIM_IDLE_LEVEL", 25) / 100))
NIGHT_HOURS = cfg_str("NIGHT_HOURS", "23-7")
NIGHT_LEVEL = max(0.05, min(1.0, cfg_num("NIGHT_LEVEL", 50) / 100))
WAKE_SEC = 30          # 轉旋鈕 / 按按鈕後,恢復全亮幾秒
RADIO_CLAIM_SEC = 12   # 要播電台時,最多等 squeezelite 放開 DAC 幾秒

# ===== TFT 接腳 =====
DC_PIN = 24
RST_PIN = 25

GPIO.setmode(GPIO.BCM)
GPIO.setwarnings(False)
GPIO.setup(DC_PIN, GPIO.OUT)
GPIO.setup(RST_PIN, GPIO.OUT)

spi = spidev.SpiDev()
spi.open(0, 0)
spi.max_speed_hz = 24000000
spi.mode = 0


def cmd(c):
    GPIO.output(DC_PIN, 0)
    spi.writebytes([c])


def data_bytes(d):
    GPIO.output(DC_PIN, 1)
    if isinstance(d, list):
        d = bytes(d)
    spi.writebytes2(d)          # 大資料 spidev 會自己分段


def tft_reset():
    GPIO.output(RST_PIN, 1); time.sleep(0.05)
    GPIO.output(RST_PIN, 0); time.sleep(0.05)
    GPIO.output(RST_PIN, 1); time.sleep(0.15)


def tft_init():
    tft_reset()
    cmd(0x01); time.sleep(0.15)           # SW reset
    cmd(0x11); time.sleep(0.12)           # Sleep out
    cmd(0x3A); data_bytes(bytes([0x55]))  # RGB565
    cmd(0x36); data_bytes(bytes([0x60]))  # MADCTL 橫向 320x240
    cmd(0x20)                             # INVOFF
    cmd(0x13)                             # Normal display
    cmd(0x29); time.sleep(0.05)           # Display ON


def set_window(x0, y0, x1, y1):
    cmd(0x2A); data_bytes(bytes([x0 >> 8, x0 & 0xFF, x1 >> 8, x1 & 0xFF]))
    cmd(0x2B); data_bytes(bytes([y0 >> 8, y0 & 0xFF, y1 >> 8, y1 & 0xFF]))
    cmd(0x2C)


# 軟體亮度(沒有背光腳時用):1.0 = 全亮
_bright = {'sw': 1.0, 'level': 1.0}


def img_to_rgb565(pil_img):
    """PIL 圖 → 2D 的 big-endian RGB565 陣列"""
    arr = np.asarray(pil_img.convert("RGB"), dtype=np.uint16)
    k = _bright['sw']
    if k < 0.999:
        arr = (arr * int(k * 256)) >> 8
    r = arr[:, :, 0]; g = arr[:, :, 1]; b = arr[:, :, 2]
    v = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return v.astype('>u2')


def display_raw(x, y, w, h, raw):
    set_window(x, y, x + w - 1, y + h - 1)
    data_bytes(raw)


def display_region(x, y, pil_img):
    w, h = pil_img.size
    display_raw(x, y, w, h, img_to_rgb565(pil_img).tobytes())


def display_full(pil_img):
    display_region(0, 0, pil_img)


# ===== 初始化 TFT =====
tft_init()

# ===== Fonts =====
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
font_huge   = ImageFont.truetype(FONT, 28)
font_big    = ImageFont.truetype(FONT, 22)
font_med    = ImageFont.truetype(FONT, 16)
font_small  = ImageFont.truetype(FONT, 12)
font_tiny   = ImageFont.truetype(FONT, 10)

# ===== Colors =====
BG          = (0, 0, 0)
AMBER       = (255, 176, 0)
AMBER_HI    = (255, 220, 100)
AMBER_MID   = (200, 130, 0)
AMBER_DIM   = (110, 70, 0)
AMBER_VDIM  = (50, 30, 0)
RED_VU      = (255, 60, 40)
GREEN_LED   = (40, 255, 60)
GREY        = (90, 90, 90)

_measure = ImageDraw.Draw(Image.new("RGB", (4, 4)))


def text_w(text, font):
    return int(_measure.textlength(text, font=font))


def fit_text(text, font, max_w):
    """太長就截斷加 …"""
    if text_w(text, font) <= max_w:
        return text
    while text and text_w(text + "…", font) > max_w:
        text = text[:-1]
    return text + "…"


# ===== State =====
state = {
    'station': '網路電台', 'title': '無訊號', 'play_state': 'stop',
    'volume': 50, 'bitrate': '', 'vu_left': 0.0, 'vu_right': 0.0,
    'spec': None,             # 頻譜各頻段 0..1
    'source': 'mpd',          # 'mpd' = 電台, 'ha' = Music Assistant
    'artist': '', 'album': '',
    'cover': None, 'cover_id': '',
    'pos': None, 'dur': None, 'pos_ts': 0.0,
    'output': '',             # 播放位置(客廳+書房…)
}
state_lock = threading.Lock()
_flags = {'mpd_own_playing': False, 'radio_claim_until': 0.0}
_input = {'t': time.time()}


def touch_input():
    _input['t'] = time.time()


# ===== MPD(所有指令共用一把鎖,斷線自動重連)=====
mpd = None
mpd_lock = threading.RLock()


def mpd_new_client():
    c = MPDClient(); c.timeout = 5
    c.connect("localhost", 6600); return c


def mpd_cmd(name, *args):
    global mpd
    with mpd_lock:
        for attempt in (0, 1):
            try:
                if mpd is None:
                    mpd = mpd_new_client()
                return getattr(mpd, name)(*args)
            except Exception as e:
                try: mpd.disconnect()
                except Exception: pass
                mpd = None
                if attempt == 1:
                    print("MPD error:", name, e)
    return None


def is_ma_stream(song):
    """MPD 正在播的是不是 Music Assistant 送來的串流"""
    f = song.get('file', '')
    return (song.get('name', '') == 'Music Assistant'
            or (MA_HOST and (MA_HOST + ':') in f)
            or 'mpd_192' in song.get('title', ''))


# ===== Home Assistant(Music Assistant 正在播什麼)=====
ha_info = {'ok': False, 'state': 'off', 'title': '', 'artist': '', 'album': '',
           'volume': None, 'pos': None, 'dur': None, 'pos_ts': 0.0,
           'cover': None, 'cover_id': '', 'output': ''}
ha_lock = threading.Lock()


def ha_request(path, payload=None, raw=False):
    url = path if path.startswith("http") else HA_URL + path
    req = urllib.request.Request(url, method="POST" if payload is not None else "GET")
    if url.startswith(HA_URL):                 # token 只送給 HA,不送給別的主機
        req.add_header("Authorization", "Bearer " + HA_TOKEN)
    data = None
    if payload is not None:
        req.add_header("Content-Type", "application/json")
        data = json.dumps(payload).encode()
    with urllib.request.urlopen(req, data=data, timeout=4) as r:
        body = r.read(3 * 1024 * 1024)
    if raw:
        return body
    return json.loads(body) if body else None


def ha_service(service, **data):
    try:
        d = {"entity_id": _ha_active['entity']}; d.update(data)
        ha_request("/api/services/media_player/" + service, d)
    except Exception as e:
        print("HA call error:", service, e)


def ha_call(service, **data):
    """背景呼叫 HA 服務(不卡住按鈕)"""
    threading.Thread(target=ha_service, args=(service,), kwargs=data, daemon=True).start()


COVER = 72


def fetch_cover(pic):
    try:
        img = Image.open(io.BytesIO(ha_request(pic, raw=True)))
        img.draft("RGB", (COVER * 2, COVER * 2))      # JPEG 先用小尺寸解碼
        img = img.convert("RGB")
        w, h = img.size; s = min(w, h)
        img = img.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
        return img.resize((COVER, COVER), Image.LANCZOS)
    except Exception as e:
        print("封面讀取失敗:", e)
        return None


def _iso_to_epoch(s):
    try:
        return datetime.datetime.fromisoformat(s).timestamp()
    except Exception:
        return time.time()


def ha_poll_loop():
    last_pic = None
    cover = None
    while True:
        if not HA_TOKEN:
            time.sleep(30); continue
        # 電台播放中也要繼續問 HA:MA 一開始播,就要讓出 DAC
        try:
            # 兩個身分都問:播放中的優先,其次是暫停的,都沒有就看第一個
            sts = [ha_request("/api/states/" + e) or {} for e in HA_ENTITIES]
            st = (next((x for x in sts if x.get("state") == "playing"), None)
                  or next((x for x in sts if x.get("state") == "paused"), None) or sts[0])
            _ha_active['entity'] = st.get("entity_id") or HA_ENTITY
            a = st.get("attributes", {})
            active = st.get("state") in ("playing", "paused")
            pic = a.get("entity_picture") or ""
            if active and pic != last_pic:
                cover = fetch_cover(pic) if pic else None
                last_pic = pic
            output = ''
            if HA_OUTPUT_ENTITY:
                try:
                    output = (ha_request("/api/states/" + HA_OUTPUT_ENTITY) or {}).get("state", "")
                except Exception:
                    output = ''
            vol = a.get("volume_level")
            pos = a.get("media_position"); dur = a.get("media_duration")
            with ha_lock:
                ha_info.update({
                    'ok': True,
                    'state': st.get("state", "off"),
                    'title': a.get("media_title") or "",
                    'artist': a.get("media_artist") or "",
                    'album': a.get("media_album_name") or "",
                    'volume': int(round(vol * 100)) if isinstance(vol, (int, float)) else None,
                    'pos': float(pos) if isinstance(pos, (int, float)) else None,
                    'dur': float(dur) if isinstance(dur, (int, float)) and dur > 0 else None,
                    'pos_ts': _iso_to_epoch(a.get("media_position_updated_at") or ""),
                    'cover': cover, 'cover_id': pic if cover is not None else '',
                    'output': output,
                })
        except Exception as e:
            with ha_lock:
                ha_info['ok'] = False
            print("HA poll error:", e)
            time.sleep(5)
        time.sleep(2)


# ===== Controls =====
_ready = {'ok': False}
_vol = {'target': None, 'hold_until': 0.0}
vol_event = threading.Event()


def _source():
    with state_lock:
        return state['source']


def _nudge_volume(delta):
    if not _ready['ok']: return
    touch_input()
    with state_lock:
        nv = max(0, min(100, state['volume'] + delta))
        state['volume'] = nv                    # 畫面先跟上
        _vol['target'] = nv
        _vol['hold_until'] = time.time() + 1.5  # 這段時間不採用輪詢回來的舊音量
    vol_event.set()


def volume_up():
    _nudge_volume(+5)


def volume_down():
    _nudge_volume(-5)


def volume_worker():
    """快速轉動時只送最後的音量"""
    while True:
        vol_event.wait()
        time.sleep(0.08)
        vol_event.clear()
        with state_lock:
            nv = _vol['target']; _vol['target'] = None
            src = state['source']
        if nv is None:
            continue
        if src == 'ha':
            ha_service("volume_set", volume_level=nv / 100)
        else:
            mpd_cmd('setvol', nv)
        with state_lock:
            _vol['hold_until'] = time.time() + 1.5


_radio_busy = threading.Lock()


def start_radio(song=None):
    """播 MPD 電台:先請 HA 停掉書房的 MA 播放(squeezelite 或 AirPlay),等它放開 DAC 再播"""
    if not _radio_busy.acquire(blocking=False):
        return
    try:
        _flags['radio_claim_until'] = time.time() + RADIO_CLAIM_SEC
        with ha_lock:
            ha_active = ha_info['ok'] and ha_info['state'] in ('playing', 'paused')
        if HA_TOKEN and ha_active:
            print("要播電台 → 先停 Music Assistant")
            if _ha_active['entity'] == HA_ENTITY2:
                ha_service("unjoin")            # AirPlay 身分是群組成員:只讓書房退出,別的房間繼續播
            else:
                ha_service("media_stop")
        deadline = time.time() + RADIO_CLAIM_SEC
        while True:
            mpd_cmd('clearerror')
            if song is None:
                mpd_cmd('play')
            else:
                mpd_cmd('play', song)
            time.sleep(1.0)
            st = mpd_cmd('status') or {}
            if st.get('state') == 'play' and not st.get('error'):
                break
            if time.time() > deadline:
                print("DAC 一直被佔用,放棄:", st.get('error', ''))
                break
    finally:
        _radio_busy.release()


def start_radio_bg(song=None):
    threading.Thread(target=start_radio, args=(song,), daemon=True).start()


def next_station():
    if not _ready['ok']: return
    touch_input()
    if _source() == 'ha':
        ha_call("media_next_track"); return
    status = mpd_cmd('status') or {}
    pl = int(status.get('playlistlength', 0))
    if pl == 0: return
    cur = int(status.get('song', 0))
    if status.get('state') == 'play':
        mpd_cmd('play', (cur + 1) % pl)        # 已經拿到 DAC,直接換台
    else:
        start_radio_bg((cur + 1) % pl)


def toggle_play():
    if not _ready['ok']: return
    touch_input()
    if _source() == 'ha':
        ha_call("media_play_pause"); return
    status = mpd_cmd('status') or {}
    if status.get('state') == 'play': mpd_cmd('pause')
    else: start_radio_bg()


# K0:短按 = 播放 / 暫停;長按 = 在電台與 Music Assistant 之間切換
_k0 = {'held': False}


def k0_pressed():
    _k0['held'] = False


def k0_held():
    _k0['held'] = True
    if not _ready['ok']: return
    touch_input()
    if _source() == 'ha':
        start_radio_bg()                        # MA → 電台
    else:
        mpd_cmd('stop')                         # 停掉電台,DAC 讓給 MA


def k0_released():
    if not _k0['held']:
        toggle_play()


# ===== Inputs =====
encoder = RotaryEncoder(a=5, b=6, max_steps=0)
push    = Button(13, pull_up=True, bounce_time=0.05)
k0      = Button(26, pull_up=True, bounce_time=0.05, hold_time=1.2)
encoder.when_rotated_clockwise         = volume_up
encoder.when_rotated_counter_clockwise = volume_down
push.when_pressed                      = next_station
k0.when_pressed                        = k0_pressed
k0.when_held                           = k0_held
k0.when_released                       = k0_released

# ===== 背光(有接 GPIO 才用)=====
backlight = None
if BL_PIN:
    try:
        from gpiozero import PWMLED
        backlight = PWMLED(int(BL_PIN), active_high=not BL_ACTIVE_LOW, frequency=500, initial_value=1.0)
    except Exception as e:
        print("背光腳設定失敗,改用軟體調暗:", e)
        backlight = None

# ===== Station names(對照表優先)=====
STATION_NAMES = {
    'ks4vsmg3qtzuv': '中廣音樂網',
    'radioparadise.com': 'Radio Paradise',
    'WCPE': '古典音樂台',
    'peacefulpiano': '寧靜鋼琴',
    'publicradio.org': '寧靜鋼琴',
    '59.120.88.155': '古典97.7',
    'revma.com': 'Easy Listening',
}


def resolve_station(song):
    f = song.get('file', '')
    # 先查對照表(URL 比對)
    for k, v in STATION_NAMES.items():
        if k in f:
            return v
    # 對照表沒有,才用串流報的名稱
    name = song.get('name', '')
    if name:
        return name
    return '網路電台'


# ===== MPD poll(含串流卡住自動重連)=====
def mpd_poll_loop():
    last_elapsed = -1.0
    stall_count = 0
    last_reconnect = 0.0
    while True:
        try:
            status = mpd_cmd('status') or {}
            song = mpd_cmd('currentsong') or {}
            ma = is_ma_stream(song)
            station = 'Music Assistant' if ma else resolve_station(song)
            title = '' if ma else song.get('title', '')
            if not title:
                f = '' if ma else song.get('file', '')
                title = f.split('/')[-1] if f else ('待機中' if ma else '無訊號')
            try: vol = int(status.get('volume', 50))
            except (TypeError, ValueError): vol = 50

            play_state = status.get('state', 'stop')
            bitrate = status.get('bitrate', '')
            if bitrate == '0': bitrate = ''
            err = status.get('error', '')
            if err and not ma:
                title = '⚠ ' + err                # 例如電台連不上

            mpd_own = play_state in ('play', 'pause') and not ma

            with ha_lock:
                h = dict(ha_info)
            ha_state = h['state'] if h['ok'] else 'off'

            # ── MA 開始播 → 停掉電台,讓出 DAC(剛按鈕要播電台的那幾秒除外)──
            if ha_state == 'playing' and mpd_own and time.time() > _flags['radio_claim_until']:
                print("Music Assistant 開始播 → 停掉電台,讓出 DAC")
                mpd_cmd('stop')
                mpd_own = False
                play_state = 'stop'
            _flags['mpd_own_playing'] = mpd_own and play_state == 'play'

            # ── 決定畫面顯示誰 ──
            if mpd_own and play_state == 'play':
                source = 'mpd'
            elif ha_state == 'playing':
                source = 'ha'
            elif mpd_own:
                source = 'mpd'                    # 電台暫停中
            elif ha_state == 'paused':
                source = 'ha'
            else:
                source = 'mpd'

            artist = album = output = ''
            cover = None; cover_id = ''
            pos = dur = None; pos_ts = 0.0
            if source == 'ha':
                title = h['title'] or '—'
                artist = h['artist']; album = h['album']
                station = artist or album or 'Music Assistant'
                play_state = 'play' if ha_state == 'playing' else 'pause'
                if h['volume'] is not None:
                    vol = h['volume']
                bitrate = ''
                cover = h['cover']; cover_id = h['cover_id']
                pos = h['pos']; dur = h['dur']; pos_ts = h['pos_ts']
                output = h['output']

            # ── 偵測串流卡住:只管 MPD 自己的電台,只看播放時間有沒有前進 ──
            if source == 'mpd' and play_state == 'play' and not ma:
                try: elapsed = float(status.get('elapsed', 0))
                except (TypeError, ValueError): elapsed = 0.0
                stall_count = stall_count + 1 if abs(elapsed - last_elapsed) < 0.05 else 0
                last_elapsed = elapsed
                # 連續卡住約 6 秒 → 重連目前電台(兩次重連至少隔 20 秒)
                if stall_count >= 6 and time.time() - last_reconnect > 20:
                    print("串流卡住,自動重連...")
                    mpd_cmd('play', int(status.get('song', 0)))
                    stall_count = 0
                    last_elapsed = -1.0
                    last_reconnect = time.time()
            else:
                stall_count = 0
                last_elapsed = -1.0

            with state_lock:
                state['station'] = station
                state['title'] = title
                state['play_state'] = play_state
                if time.time() >= _vol['hold_until']:
                    state['volume'] = vol
                state['bitrate'] = bitrate
                state['source'] = source
                state['artist'] = artist
                state['album'] = album
                state['cover'] = cover
                state['cover_id'] = cover_id
                state['pos'] = pos; state['dur'] = dur; state['pos_ts'] = pos_ts
                state['output'] = output
            time.sleep(1.0)
        except Exception as e:
            print("Poll error:", e); time.sleep(2)


# ===== VU:MPD fifo 有資料就用真實音量,否則模擬 =====
def _fifo_open():
    try:
        return os.open(VU_FIFO, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None


NB = 20                                  # 頻譜條數
NFFT = 2048
_fft_win = np.hanning(NFFT).astype(np.float32)
_fft_edges = np.searchsorted(np.fft.rfftfreq(NFFT, 1 / 44100.0), np.geomspace(45, 16000, NB + 1))
_fft_bands = [(int(_fft_edges[i]), max(int(_fft_edges[i + 1]), int(_fft_edges[i]) + 1)) for i in range(NB)]


def spectrum_levels(tail):
    """最近 NFFT 個取樣(單聲道)→ 各頻段 0..1"""
    p = np.abs(np.fft.rfft(tail * _fft_win)) ** 2
    out = np.empty(NB, dtype=np.float32)
    for i, (lo, hi) in enumerate(_fft_bands):
        out[i] = p[lo:hi].sum()
    amp = np.sqrt(out / 1.5) / (NFFT / 4) / 32768.0        # 滿刻度正弦波 = 1.0
    db = 20.0 * np.log10(amp + 1e-7)
    return np.clip((db + 54.0) / 42.0, 0.0, 1.0)            # -54 dB → 0,-12 dB → 滿格


def vu_loop():
    t = 0.0; tl = tr = cl = cr = 0.0; nc = 0.0
    tail = np.zeros(NFFT, dtype=np.float32)
    ts = np.zeros(NB, dtype=np.float32)     # 頻譜:目標值 / 目前值
    cs = np.zeros(NB, dtype=np.float32)
    band_i = np.arange(NB, dtype=np.float32)
    fd = None; next_open = 0.0; rem = b''
    delay = collections.deque()             # (時間, L, R):延後顯示,對齊喇叭
    real_until = 0.0
    warned = False
    while True:
        now = time.time()
        # ── 讀 MPD fifo(S16LE 立體聲)──
        if fd is None and VU_FIFO and now >= next_open:
            fd = _fifo_open(); next_open = now + 5
            if fd is not None:
                print("VU:讀取 MPD fifo", VU_FIFO)
            elif not warned:
                print("VU:找不到", VU_FIFO, "→ 用模擬的 VU"); warned = True
        if fd is not None:
            try:
                data = os.read(fd, 65536)
            except BlockingIOError:
                data = b''
            except OSError:
                try: os.close(fd)
                except OSError: pass
                fd = None; data = b''
            if data:
                data = rem + data
                n = len(data) // 4
                rem = data[n * 4:]
                if n >= 64:
                    x = np.frombuffer(data[max(0, n - 4096) * 4:n * 4], dtype='<i2')
                    x = x.reshape(-1, 2).astype(np.float32)
                    rms = np.sqrt(np.mean(x * x, axis=0)) / 32768.0
                    db = 20.0 * np.log10(rms + 1e-6)
                    lv = np.clip((db + 42.0) / 39.0, 0.0, 1.0)     # -42 dB → 0,-3 dB → 滿格
                    mono = x.mean(axis=1)
                    m = len(mono)
                    tail = mono[-NFFT:].copy() if m >= NFFT else np.concatenate((tail[m:], mono))
                    sp = spectrum_levels(tail) if VU_STYLE == 'spectrum' else None
                    delay.append((now, float(lv[0]), float(lv[1]), sp))
                    real_until = now + 0.3
        with state_lock:
            playing = state['play_state'] == 'play'
            vf = state['volume'] / 100.0
        if now < real_until + VU_DELAY and delay:
            while len(delay) > 1 and delay[1][0] <= now - VU_DELAY:
                delay.popleft()
            if delay[0][0] <= now - VU_DELAY:
                tl, tr = delay[0][1], delay[0][2]
                if delay[0][3] is not None:
                    ts = delay[0][3]
            cl += (tl - cl) * (0.6 if tl > cl else 0.2)
            cr += (tr - cr) * (0.6 if tr > cr else 0.2)
            cs += (ts - cs) * np.where(ts > cs, 0.65, 0.25)
        elif playing:
            delay.clear()
            if t >= nc:
                # 模擬的頻譜:低頻高、高頻低,各頻段各自起伏
                base_s = 0.80 - 0.40 * band_i / (NB - 1)
                wob = (0.22 * np.sin(t * (2.1 + 0.37 * band_i) + band_i * 1.7)
                       + 0.16 * np.sin(t * (5.3 + 0.21 * band_i) + band_i))
                ts = np.clip((base_s + wob) * (0.35 + 0.65 * vf)
                             + np.random.uniform(-0.12, 0.12, NB), 0.05, 1.0).astype(np.float32)
                base = (math.sin(t*4.2) + math.sin(t*9.1) + math.sin(t*13.7)) / 3
                tl = max(0.15, min(1.0, (0.55 + 0.45*base)*vf + random.uniform(-0.15, 0.15)))
                tr = max(0.15, min(1.0, (0.55 + 0.45*math.sin(t*5.8+0.7))*vf + random.uniform(-0.15, 0.15)))
                nc = t + random.uniform(0.05, 0.1)
            cl += (tl - cl) * (0.5 if tl > cl else 0.15)
            cr += (tr - cr) * (0.5 if tr > cr else 0.15)
            cs += (ts - cs) * np.where(ts > cs, 0.5, 0.2)
        else:
            delay.clear()
            cl *= 0.85; cr *= 0.85
            if cl < 0.01: cl = 0.0
            if cr < 0.01: cr = 0.0
            cs *= 0.8
            cs[cs < 0.02] = 0.0
        with state_lock:
            state['vu_left'] = cl; state['vu_right'] = cr
            state['spec'] = cs.copy()
        t += 0.04
        time.sleep(0.04 if (playing or cl > 0 or cr > 0 or cs.any()) else 0.2)


# ===== 畫面分區 =====
HDR_H = 31                              # 標題列 y 0..30
INFO_Y, INFO_H = 31, 77                 # 電台 / 歌曲 y 31..107
PROG_Y, PROG_H = 108, 4                 # 分隔線或進度條 y 108..111
VU_X, VU_Y, VU_W, VU_H = 2, 112, 316, 73
BOT_Y = 185                             # 音量列 y 185..239
SEGMENTS = 14
BAR_W, BAR_H = VU_W - 56, 21
BAR_X = VU_X + 28
BAR_Y = (VU_Y + 12, VU_Y + 44)          # L, R
CLOCK_X, CLOCK_Y, CLOCK_W, CLOCK_H = 236, 4, 78, 24
BR_X, BR_Y, BR_W, BR_H = 222, BOT_Y + 12, 92, 32     # 右下:位元率 / 播放時間

_vu_cache = {}


def vu_bar_bytes(active):
    """一條 VU 在 active 格時的畫面資料(每種亮度算一次)"""
    key = (active, _bright['sw'])
    raw = _vu_cache.get(key)
    if raw is None:
        img = Image.new("RGB", (BAR_W, BAR_H), BG)
        draw = ImageDraw.Draw(img)
        seg_w = BAR_W / SEGMENTS; gap = 2
        for i in range(SEGMENTS):
            sx = int(i * seg_w); sw = int(seg_w - gap)
            if i < active:
                color = AMBER if i < SEGMENTS*0.6 else (AMBER_HI if i < SEGMENTS*0.85 else RED_VU)
            else:
                color = AMBER_VDIM
            draw.rectangle([(sx, 0), (sx + sw, BAR_H - 1)], fill=color)
        raw = img_to_rgb565(img).tobytes()
        _vu_cache[key] = raw
    return raw


def render_vu_base():
    """VU 區的固定部分:左右外框、L / R 字樣"""
    img = Image.new("RGB", (VU_W, VU_H), BG)
    draw = ImageDraw.Draw(img)
    draw.line([(0, 0), (0, VU_H-1)], fill=AMBER_DIM, width=1)
    draw.line([(VU_W-1, 0), (VU_W-1, VU_H-1)], fill=AMBER_DIM, width=1)
    draw.text((28 - 16, 12), "L", font=font_med, fill=AMBER)
    draw.text((28 - 16, 44), "R", font=font_med, fill=AMBER)
    display_region(VU_X, VU_Y, img)


def render_vu_bar(ch, active):
    display_raw(BAR_X, BAR_Y[ch], BAR_W, BAR_H, vu_bar_bytes(active))


# ----- 直的頻譜:20 條 x 10 格,只送有變的那一段 -----
SPEC_SEG = 10
SPEC_PITCH_X, SPEC_BAR_W = 15, 13
SPEC_PITCH_Y, SPEC_SEG_H = 6, 5
SPEC_W = NB * SPEC_PITCH_X
SPEC_H = SPEC_SEG * SPEC_PITCH_Y
SPEC_X = VU_X + (VU_W - SPEC_W) // 2 + 1
SPEC_Y = VU_Y + (VU_H - SPEC_H) // 2
_spec_cache = {}
_spec = {'fb': None, 'shown': [None] * NB, 'peak': [0] * NB, 'peak_t': [0.0] * NB, 'next': 0.0, 'lit': False}


def spec_col(n, p):
    """一條頻譜(n 格亮,第 p 格是峰值)的畫面資料"""
    key = (n, p, _bright['sw'])
    col = _spec_cache.get(key)
    if col is None:
        img = Image.new("RGB", (SPEC_BAR_W, SPEC_H), BG)
        draw = ImageDraw.Draw(img)
        for j in range(SPEC_SEG):
            top = SPEC_H - (j + 1) * SPEC_PITCH_Y
            if j < n:
                color = AMBER if j < SPEC_SEG*0.6 else (AMBER_HI if j < SPEC_SEG*0.8 else RED_VU)
            elif j == p - 1:
                color = AMBER_HI if j < SPEC_SEG*0.8 else RED_VU       # 峰值停留
            else:
                color = AMBER_VDIM
            draw.rectangle([(0, top), (SPEC_BAR_W - 1, top + SPEC_SEG_H - 1)], fill=color)
        col = img_to_rgb565(img)
        _spec_cache[key] = col
    return col


def render_spec_base():
    img = Image.new("RGB", (VU_W, VU_H), BG)
    draw = ImageDraw.Draw(img)
    draw.line([(0, 0), (0, VU_H-1)], fill=AMBER_DIM, width=1)
    draw.line([(VU_W-1, 0), (VU_W-1, VU_H-1)], fill=AMBER_DIM, width=1)
    display_region(VU_X, VU_Y, img)
    _spec['fb'] = np.zeros((SPEC_H, SPEC_W), dtype='>u2')
    _spec['shown'] = [None] * NB
    _spec['next'] = 0.0


def render_spec(levels, now):
    """回傳 True 表示還有亮著的格子(畫面還在動)"""
    if now < _spec['next']:                         # 約每秒 18 次就夠順了
        return _spec['lit']
    _spec['next'] = now + 0.055
    fb = _spec['fb']; shown = _spec['shown']; peak = _spec['peak']; peak_t = _spec['peak_t']
    lo = hi = None
    lit = False
    for i in range(NB):
        n = int(levels[i] * SPEC_SEG + 0.5) if levels is not None else 0
        p = peak[i]
        if n >= p:
            p = n; peak_t[i] = now + 0.6            # 峰值停 0.6 秒
        elif now >= peak_t[i]:
            p -= 1; peak_t[i] = now + 0.09          # 之後慢慢掉下來
        peak[i] = p
        if n or p:
            lit = True
        if shown[i] != (n, p):
            x = i * SPEC_PITCH_X
            fb[:, x:x + SPEC_BAR_W] = spec_col(n, p)
            shown[i] = (n, p)
            if lo is None: lo = i
            hi = i
    if lo is not None:
        x0 = lo * SPEC_PITCH_X; x1 = hi * SPEC_PITCH_X + SPEC_BAR_W
        display_raw(SPEC_X + x0, SPEC_Y, x1 - x0, SPEC_H, np.ascontiguousarray(fb[:, x0:x1]).tobytes())
    _spec['lit'] = lit
    return lit


def header_label(st):
    if st['source'] != 'ha':
        return "HI-FI RADIO"
    out = st['output']
    if out and any(w in out for w in HA_OUTPUT_MATCH):
        return fit_text(out, font_med, 150)
    return "MUSIC"


def render_header(st, clock):
    img = Image.new("RGB", (320, HDR_H), BG)
    draw = ImageDraw.Draw(img)
    draw.line([(2, 2), (317, 2)], fill=AMBER_DIM, width=1)
    draw.line([(2, 2), (2, HDR_H-1)], fill=AMBER_DIM, width=1)
    draw.line([(317, 2), (317, HDR_H-1)], fill=AMBER_DIM, width=1)
    label = header_label(st)
    draw.text((10, 6), label, font=font_med, fill=AMBER)
    lx = max(118, 10 + text_w(label, font_med) + 8)
    if st['play_state'] == 'play':
        draw.ellipse([(lx, 11), (lx + 12, 23)], fill=GREEN_LED)
    elif st['play_state'] == 'pause':
        draw.ellipse([(lx, 11), (lx + 12, 23)], fill=AMBER_MID)
    else:
        draw.ellipse([(lx, 11), (lx + 12, 23)], outline=GREY, width=1)
    draw.text((310 - text_w(clock, font_med), 6), clock, font=font_med, fill=AMBER)
    draw.line([(8, 30), (312, 30)], fill=AMBER_DIM, width=1)
    display_region(0, 0, img)


def render_clock(clock):
    img = Image.new("RGB", (CLOCK_W, CLOCK_H), BG)
    draw = ImageDraw.Draw(img)
    draw.text((310 - CLOCK_X - text_w(clock, font_med), 6 - CLOCK_Y), clock, font=font_med, fill=AMBER)
    display_region(CLOCK_X, CLOCK_Y, img)


def build_scroll(text, font, color, x, y, w, h):
    """太長的字:先畫成一長條,之後每次只送視窗那一段"""
    gap = "   •   "
    period = text_w(text + gap, font)
    full = text + gap + text
    img = Image.new("RGB", (max(text_w(full, font) + 4, period + w), h), BG)
    ImageDraw.Draw(img).text((0, 0), full, font=font, fill=color)
    return {'buf': img_to_rgb565(img), 'period': period, 'off': 0,
            'x': x, 'y': y, 'w': w, 'h': h, 'next': time.time() + 1.5}


def scroll_draw(sc):
    view = sc['buf'][:, sc['off']:sc['off'] + sc['w']]
    display_raw(sc['x'], sc['y'], sc['w'], sc['h'], np.ascontiguousarray(view).tobytes())


def render_info(st):
    """電台 / 歌曲區。回傳捲動資料(不需要捲動則是 None)"""
    img = Image.new("RGB", (320, INFO_H), BG)
    draw = ImageDraw.Draw(img)
    draw.line([(2, 0), (2, INFO_H-1)], fill=AMBER_DIM, width=1)
    draw.line([(317, 0), (317, INFO_H-1)], fill=AMBER_DIM, width=1)
    sc = None
    if st['source'] == 'ha':
        # 封面
        cx, cy = 10, 33 - INFO_Y
        draw.rectangle([(cx - 1, cy - 1), (cx + COVER, cy + COVER)], outline=AMBER_DIM)
        if st['cover'] is not None:
            img.paste(st['cover'], (cx, cy))
        else:
            nw = text_w("♪", font_huge)
            draw.text((cx + (COVER - nw)//2, cy + 14), "♪", font=font_huge, fill=AMBER_DIM)
        # 歌名 / 歌手 / 專輯
        tx, tw_area = 90, 222
        title = st['title']
        if text_w(title, font_big) <= tw_area:
            draw.text((tx, 33 - INFO_Y), title, font=font_big, fill=AMBER_HI)
        else:
            sc = build_scroll(title, font_big, AMBER_HI, tx, 33, tw_area, 30)
        if st['artist']:
            draw.text((tx, 64 - INFO_Y), fit_text(st['artist'], font_med, tw_area), font=font_med, fill=AMBER)
        if st['album']:
            draw.text((tx, 88 - INFO_Y), fit_text(st['album'], font_small, tw_area), font=font_small, fill=AMBER_MID)
    else:
        # 電台名稱
        station = st['station']
        sf = font_huge if text_w(station, font_huge) <= 300 else font_big
        station = fit_text(station, sf, 300)
        draw.text(((320 - text_w(station, sf))//2, 38 - INFO_Y), station, font=sf, fill=AMBER_HI)
        # 歌名(限制在邊框內 x:8~312)
        title = st['title']
        tw = text_w(title, font_big)
        if tw <= 304:
            draw.text(((320 - tw)//2, 78 - INFO_Y), title, font=font_big, fill=AMBER)
        else:
            sc = build_scroll(title, font_big, AMBER, 8, 78, 304, 30)
    display_region(0, INFO_Y, img)
    if sc:
        scroll_draw(sc)
    return sc


def current_pos(st, now):
    if st['pos'] is None:
        return None
    p = st['pos'] + (now - st['pos_ts'] if st['play_state'] == 'play' else 0)
    if st['dur']:
        p = min(p, st['dur'])
    return max(0.0, p)


def progress_px(st, now):
    """進度條填滿的像素(電台或沒有長度時回傳 -1 → 畫分隔線)"""
    if st['source'] != 'ha' or not st['dur']:
        return -1
    p = current_pos(st, now)
    return -1 if p is None else int(304 * p / st['dur'])


def render_progress(px):
    img = Image.new("RGB", (320, PROG_H), BG)
    draw = ImageDraw.Draw(img)
    draw.line([(2, 0), (2, PROG_H-1)], fill=AMBER_DIM, width=1)
    draw.line([(317, 0), (317, PROG_H-1)], fill=AMBER_DIM, width=1)
    if px < 0:
        draw.line([(8, 110 - PROG_Y), (312, 110 - PROG_Y)], fill=AMBER_DIM, width=1)
    else:
        draw.rectangle([(8, 1), (312, 2)], fill=AMBER_VDIM)
        if px > 0:
            draw.rectangle([(8, 1), (8 + px, 2)], fill=AMBER)
    display_region(0, PROG_Y, img)


def fmt_time(sec):
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


def bottom_right_text(st, now):
    if st['source'] == 'ha':
        p = current_pos(st, now)
        if p is not None and st['dur']:
            return f"{fmt_time(p)}/{fmt_time(st['dur'])}"
        return "LIVE" if st['play_state'] == 'play' else ""
    return f"{st['bitrate']}k" if st['bitrate'] else ""


def _draw_bottom_right(draw, text, ox, oy):
    if not text:
        return
    f = font_med if text_w(text, font_med) <= BR_W - 4 else font_small
    draw.text((310 - ox - text_w(text, f), (BOT_Y + 20 if f is font_med else BOT_Y + 23) - oy),
              text, font=f, fill=AMBER_MID)


def render_bottom(st, right_text):
    H = 240 - BOT_Y
    img = Image.new("RGB", (320, H), BG)
    draw = ImageDraw.Draw(img)
    draw.line([(8, 0), (312, 0)], fill=AMBER_DIM, width=1)
    draw.line([(2, 0), (2, H-1)], fill=AMBER_DIM, width=1)
    draw.line([(317, 0), (317, H-1)], fill=AMBER_DIM, width=1)
    draw.line([(2, H-3), (317, H-3)], fill=AMBER_DIM, width=1)
    draw.text((10, 200 - BOT_Y), f"VOL  {st['volume']:3d}", font=font_big, fill=AMBER)
    bx, by, bw, bh = 120, 210 - BOT_Y, 100, 8
    draw.rectangle([(bx, by), (bx + bw, by + bh)], outline=AMBER_DIM)
    fw = int(bw * st['volume'] / 100)
    if fw > 0:
        draw.rectangle([(bx + 1, by + 1), (bx + fw, by + bh - 1)], fill=AMBER_HI)
    _draw_bottom_right(draw, right_text, 0, BOT_Y)
    display_region(0, BOT_Y, img)


def render_bottom_right(text):
    img = Image.new("RGB", (BR_W, BR_H), BG)
    _draw_bottom_right(ImageDraw.Draw(img), text, BR_X, BR_Y)
    display_region(BR_X, BR_Y, img)


# ===== 亮度(夜間 / 待機調暗)=====
def _night(now):
    try:
        s, e = [int(v) for v in NIGHT_HOURS.split("-")]
    except Exception:
        return False
    h = datetime.datetime.fromtimestamp(now).hour
    return (s <= h < e) if s < e else (h >= s or h < e)


def wanted_brightness(playing, idle_since, now):
    if now - _input['t'] < WAKE_SEC:
        return 1.0
    if DIM_IDLE_MIN > 0 and not playing and now - idle_since >= DIM_IDLE_MIN * 60:
        return DIM_IDLE_LEVEL
    if NIGHT_HOURS and _night(now):
        return NIGHT_LEVEL
    return 1.0


def apply_brightness(level):
    """回傳 True 表示畫面需要整個重畫(軟體調暗)"""
    _bright['level'] = level
    if backlight is not None:
        backlight.value = level
        return False
    _bright['sw'] = level
    return True


# ===== Main =====
def _on_sigterm(signum, frame):
    raise KeyboardInterrupt


def main():
    try:
        signal.signal(signal.SIGTERM, _on_sigterm)     # systemctl stop 時把畫面清掉
    except ValueError:
        pass
    threading.Thread(target=ha_poll_loop, daemon=True).start()
    threading.Thread(target=mpd_poll_loop, daemon=True).start()
    threading.Thread(target=vu_loop, daemon=True).start()
    threading.Thread(target=volume_worker, daemon=True).start()
    print("Hi-Fi Radio 啟動",
          "| HA:", "有 token" if HA_TOKEN else "沒有 token(只顯示 MPD)",
          "| 調暗:", "背光 GPIO " + BL_PIN if backlight is not None else "軟體")

    def enable_input():
        time.sleep(2); _ready['ok'] = True; print("按鈕已啟用")
    threading.Thread(target=enable_input, daemon=True).start()

    force = True
    keys = {}
    sc = None
    idle_since = time.time()
    try:
        while True:
            now = time.time()
            with state_lock:
                st = dict(state)
            playing = st['play_state'] == 'play'
            if playing:
                idle_since = now

            # 亮度
            level = wanted_brightness(playing, idle_since, now)
            if level != _bright['level']:
                if apply_brightness(level):
                    force = True

            clock = datetime.datetime.fromtimestamp(now).strftime("%H:%M:%S")
            right = bottom_right_text(st, now)
            nl = int(st['vu_left'] * SEGMENTS + 0.5)
            nr = int(st['vu_right'] * SEGMENTS + 0.5)

            # 標題列:狀態變了整列重畫,否則每秒只重畫時鐘
            k = (header_label(st), st['play_state'])
            if force or keys.get('hdr') != k:
                render_header(st, clock); keys['hdr'] = k; keys['clock'] = clock
            elif keys.get('clock') != clock:
                render_clock(clock); keys['clock'] = clock

            # 電台 / 歌曲:內容變了才重畫;太長的歌名只重畫捲動那一行
            k = (st['source'], st['station'], st['title'], st['artist'], st['album'], st['cover_id'])
            if force or keys.get('info') != k:
                sc = render_info(st); keys['info'] = k
            elif sc and now >= sc['next']:
                sc['off'] = (sc['off'] + 2) % sc['period']
                scroll_draw(sc)
                sc['next'] = now + (1.5 if sc['off'] == 0 else 0.1)   # 每輪開頭停一下

            # 分隔線 / 進度條
            k = progress_px(st, now)
            if force or keys.get('prog') != k:
                render_progress(k); keys['prog'] = k

            # VU / 頻譜:格數有變才送
            if VU_STYLE == 'spectrum':
                if force:
                    render_spec_base()
                vu_lit = render_spec(st['spec'], now)
            else:
                if force:
                    render_vu_base(); keys['vl'] = keys['vr'] = None
                if keys.get('vl') != nl:
                    render_vu_bar(0, nl); keys['vl'] = nl
                if keys.get('vr') != nr:
                    render_vu_bar(1, nr); keys['vr'] = nr
                vu_lit = bool(nl or nr)

            # 音量列
            k = (st['volume'],)
            if force or keys.get('bot') != k:
                render_bottom(st, right); keys['bot'] = k; keys['right'] = right
            elif keys.get('right') != right:
                render_bottom_right(right); keys['right'] = right

            force = False
            busy = playing or sc is not None or vu_lit
            time.sleep(0.04 if busy else 0.1)
    except KeyboardInterrupt:
        print("\n結束")
        _bright['sw'] = 1.0
        display_full(Image.new("RGB", (320, 240), BG))
        spi.close()
        GPIO.cleanup()


if __name__ == "__main__":
    main()
