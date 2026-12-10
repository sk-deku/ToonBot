import os
import json
import html
import requests
from pymongo import MongoClient

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
LINKS_JSON = os.environ.get("LINKS_JSON", "[]")
CACHED_JSON = os.environ.get("CACHED_JSON", "[]")
BOT_TOKEN = os.environ.get("BOT_TOKEN")
MONGO_URI = os.environ.get("MONGO_URI", "")
LOG_CHANNEL = os.environ.get("LOG_CHANNEL", "")

links_data = json.loads(LINKS_JSON) if LINKS_JSON else []
cached_data = json.loads(CACHED_JSON) if CACHED_JSON else []

if not links_data and not cached_data:
    raise SystemExit(0)

ref_data = links_data[0] if links_data else cached_data[0]
anime = ref_data.get("anime_name", "Unknown")
season = ref_data.get("season", "1")
episode = int(ref_data.get("episode", 1))

results_by_idx = {}
for idx in range(len(links_data)):
    path = f"results/result_{idx}.json"
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            results_by_idx[idx] = json.load(f)
    else:
        results_by_idx[idx] = {
            "quality": links_data[idx]["quality"],
            "url": links_data[idx]["url"],
            "final_url": None,
            "status": "❌ VM Failed / Timed Out",
        }

e_anime = html.escape(str(anime))
e_season = html.escape(str(season))

msg = f"🎬 <b>{e_anime}</b>\n┈┈┈┈┈┈┈┈┈\n📺 Season {e_season} • Episode {episode:02d}\n\n"

for c in cached_data:
    e_q = html.escape(str(c["quality"]))
    e_src = html.escape(str(c["initial_url"]), quote=True)
    e_fin = html.escape(str(c["final_url"]))
    msg += f"🎞 {e_q}\n"
    msg += f'└ 🔗 <a href="{e_src}">Source</a>\n'
    msg += f"└ 📥 Bypassed - {e_fin}\n\n"

for idx in range(len(links_data)):
    r = results_by_idx[idx]
    e_q = html.escape(str(r["quality"]))
    e_src = html.escape(str(r["url"]), quote=True)
    msg += f"🎞 {e_q}\n"
    msg += f'└ 🔗 <a href="{e_src}">Source</a>\n'
    if r.get("final_url"):
        e_fin = html.escape(str(r["final_url"]))
        msg += f"└ 📥 Bypassed - {e_fin}\n\n"
    else:
        e_stat = html.escape(str(r["status"]))
        msg += f"└ 🔄 <i>{e_stat}</i>\n\n"

msg += "━━━━━━━━━━━━━━\n🏁 <b>PROCESS COMPLETED</b>"

# 1. Update Telegram Message (HTML Parse Mode)
requests.post(
    f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText",
    json={
        "chat_id": CHAT_ID,
        "message_id": MESSAGE_ID,
        "text": msg,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    },
    timeout=10,
)

# 2. Save successful links to MongoDB
if MONGO_URI and MONGO_URI.strip():
    db_client = MongoClient(MONGO_URI)
    links_collection = db_client["ToonBotDB"]["bypassed_links"]
    for idx in range(len(links_data)):
        r = results_by_idx[idx]
        if r.get("final_url"):
            links_collection.update_one(
                {
                    "anime": anime,
                    "season": str(season),
                    "episode": episode,
                    "quality": r["quality"],
                },
                {"$set": {"initial_url": r["url"], "final_url": r["final_url"]}},
                upsert=True,
            )

# 3. Post to Log Channel (HTML Parse Mode)
if LOG_CHANNEL and LOG_CHANNEL.strip():
    requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        json={
            "chat_id": LOG_CHANNEL,
            "text": msg,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=10,
    )