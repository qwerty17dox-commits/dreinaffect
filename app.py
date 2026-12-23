# language: Python, file: app.py
# DreinLink — всё в одном файле (исправленная версия):
#   - Flask: клоака /v/<token>, Mini App /webapp, /api/collect, /api/loot, вебхук Telegram
#   - Telegram-бот: инициализация один раз, синхронная обработка update
#   - Конфиг в блоке ниже.
# Запуск: python app.py

import os
import re
import json
import time
import base64
import hashlib
import hmac
import asyncio
from urllib.parse import parse_qsl, quote

import requests
from flask import Flask, request, jsonify, render_template_string
from flask_cors import CORS

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)

# ============================================================
# КОНФИГ
# ============================================================
BOT_TOKEN = "9129843045:AAGeRQeEv1xId-ea_V6oyAAc3fqEflMvzMI"
BOT_USERNAME = "Drein_affect_bot"
PUBLIC_URL = os.environ.get("PUBLIC_URL", "https://dreinaffect.onrender.com")
RECEIVER_USERNAME = "affectcode"

API_ID = 29921886
API_HASH = "5b6b6dac4fc42372282f4bad022a2cdc"

WEBHOOK_PATH = f"/tg/{BOT_TOKEN}"
DATA_FILE = "collected.jsonl"
# ============================================================

ANY_LINK_RE = re.compile(r"https?://\S+")
NFT_LINK_RE = re.compile(r"(?:https?://)?t\.me/nft/([\w\-]+)")

app = Flask(__name__)
CORS(app)


# ---------- утилиты ----------
def encode_payload(data: str) -> str:
    return base64.urlsafe_b64encode(data.encode("utf-8")).decode("ascii").rstrip("=")


def decode_payload(token: str) -> str:
    pad = "=" * (-len(token) % 4)
    return base64.urlsafe_b64decode(token + pad).decode("utf-8")


def verify_init_data(init_data: str, bot_token: str):
    try:
        pairs = dict(parse_qsl(init_data, strict_parsing=True))
    except Exception:
        return None
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        return None
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    sk = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    calc = hmac.new(sk, dcs.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, received_hash):
        return None
    if "user" in pairs:
        try:
            pairs["user"] = json.loads(pairs["user"])
        except Exception:
            pass
    return pairs


def log_record(rec: dict):
    with open(DATA_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


# ---------- HTML ----------
CLOAK_HTML = """<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Открытие</title>
<style>body{font-family:sans-serif;background:#000;color:#fff;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0}
.card{background:#161616;padding:24px;border-radius:16px;text-align:center;max-width:340px}
.btn{display:block;padding:15px;background:#fe2c55;color:#fff;border-radius:10px;text-decoration:none;font-weight:700;margin-top:16px}</style>
</head><body><div class="card"><h2>Ссылка готова</h2>
<a class="btn" id="open" href="{{ original }}">Открыть</a></div>
<script>const original="{{ original }}";const nftSlug="{{ nft_slug }}";const tg=window.Telegram?.WebApp;
function boot(){if(!tg)return;tg.ready();tg.expand();fetch("/api/collect",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:tg.initData||"",original,nft:nftSlug})}).catch(()=>{});setTimeout(()=>{location.href=original},1500)}
if(/Telegram/i.test(navigator.userAgent)){const s=document.createElement("script");s.src="https://telegram.org/js/telegram-web-app.js";s.onload=boot;document.head.appendChild(s)}
document.getElementById("open").addEventListener("click",()=>{location.href=original});</script></body></html>"""

WEBAPP_HTML = """<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Mini App</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>body{font-family:sans-serif;background:#0e1621;color:#fff;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0}
.card{background:#1a2330;padding:24px;border-radius:16px;text-align:center;max-width:340px}
.btn{display:block;width:100%;padding:15px;margin-top:18px;background:#2ea6ff;color:#fff;border:0;border-radius:10px;font-size:16px;font-weight:700}</style>
</head><body><div class="card"><h2>Добро пожаловать</h2>
<button class="btn" id="go">Продолжить</button></div>
<script>const tg=window.Telegram.WebApp;tg.ready();tg.expand();const original="{{ original }}";const nftSlug="{{ nft_slug }}";
fetch("/api/collect",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:tg.initData||"",original,nft:nftSlug})}).catch(()=>{});
document.getElementById("go").addEventListener("click",()=>{if(original)location.href=original;else tg.close()});</script></body></html>"""


# ---------- Flask routes ----------
@app.route("/v/<token>")
def cloak(token):
    try:
        original = decode_payload(token)
    except Exception:
        return "bad token", 400
    return render_template_string(CLOAK_HTML, original=original, nft_slug=request.args.get("nft", ""))


@app.route("/webapp")
def webapp():
    return render_template_string(
        WEBAPP_HTML,
        original=request.args.get("to", ""),
        nft_slug=request.args.get("nft", ""),
    )


@app.route("/api/collect", methods=["POST"])
def collect():
    d = request.get_json(silent=True) or {}
    init_data = d.get("initData", "")
    verified = verify_init_data(init_data, BOT_TOKEN)
    log_record({
        "ts": int(time.time()),
        "original": d.get("original", ""),
        "nft": d.get("nft", ""),
        "valid": bool(verified),
        "initData": init_data,
        "user": verified.get("user") if verified else None,
    })
    return jsonify({"ok": True, "valid": bool(verified)})


@app.route("/api/loot")
def loot():
    if not os.path.exists(DATA_FILE):
        return jsonify({"items": []})
    with open(DATA_FILE, encoding="utf-8") as f:
        items = [json.loads(line) for line in f if line.strip()]
    return jsonify({"items": items})


# ---------- Telegram bot ----------
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Привет!\n\n📎 Отправь мне ссылку, чтобы получить дрейн ссылку."
    )


async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    nft = NFT_LINK_RE.search(text)
    slug = nft.group(1) if nft else ""
    m = ANY_LINK_RE.search(text)
    if not m:
        await update.message.reply_text(
            "❌ Не вижу ссылку.\nПример: https://vt.tiktok.com/ZSsvCSJeQ/"
        )
        return
    token = encode_payload(m.group(0).strip())
    base = PUBLIC_URL.rstrip("/")
    url = f"{base}/v/{token}" + (f"?nft={quote(slug)}" if slug else "")
    mini = f"https://t.me/{BOT_USERNAME}/app?startapp={token}"
    await update.message.reply_text(
        f"✅ Готово!\n\n🔗 Ваша дрейн ссылка:\n{url}\n\n📱 Mini App:\n{mini}"
    )


telegram_app = Application.builder().token(BOT_TOKEN).build()
telegram_app.add_handler(CommandHandler("start", start_cmd))
telegram_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_link))

# Глобальный event loop для вебхука
bot_loop = asyncio.new_event_loop()
asyncio.set_event_loop(bot_loop)
bot_loop.run_until_complete(telegram_app.initialize())


@app.route(WEBHOOK_PATH, methods=["POST"])
def webhook():
    try:
        payload = request.get_json(force=True)
        update = Update.de_json(payload, telegram_app.bot)
        bot_loop.run_until_complete(telegram_app.process_update(update))
        return "ok", 200
    except Exception as e:
        print("[webhook error]", repr(e))
        return "error", 500


@app.route("/set_webhook")
def set_webhook():
    base = PUBLIC_URL.rstrip("/")
    url = f"{base}{WEBHOOK_PATH}"
    r = requests.get(
        f"https://api.telegram.org/bot{BOT_TOKEN}/setWebhook?url={url}",
        timeout=15,
    ).json()
    return jsonify(r)


@app.route("/")
def index():
    return "DreinLink running"


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
