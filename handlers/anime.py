import asyncio
import os
import re
import time
from pyrogram import Client, filters
from pyrogram.types import Message
import config
from utils.state import USER_STATE
from utils.processor import parse_file_metadata, analyze_and_remux
from utils.db import save_user_thumb, get_user_thumb

DOWNLOAD_DIR = "downloads"
THUMB_DIR = "thumbs"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
os.makedirs(THUMB_DIR, exist_ok=True)

DEBOUNCE_TASKS = {}


@Client.on_message(filters.command(["thumbnail", "thumnail"]) & filters.private)
async def thumbnail_command(client: Client, message: Message):
    """Asks user for an image to set as the upload thumbnail."""
    USER_STATE[message.from_user.id] = {"step": "AWAITING_THUMBNAIL"}
    await message.reply_text("🖼 **Send an image** to set it as the thumbnail for renamed files.")


@Client.on_message(filters.command("anime") & filters.private)
async def anime_command(client: Client, message: Message):
    raw_args = message.text.split(None, 1)
    if len(raw_args) < 2:
        await message.reply_text(
            "Please provide an anime name.\n"
            "**Usage:** `/anime \"Naruto\"`\n"
            "**With Season:** `/anime \"Naruto\" | 1`"
        )
        return

    arg_text = raw_args[1].strip()
    season_override = None

    if "|" in arg_text:
        parts = arg_text.split("|", 1)
        anime_name = parts[0].strip().strip('"\'')
        s_match = re.search(r'(\d+)', parts[1])
        if s_match:
            season_override = int(s_match.group(1))
    else:
        anime_name = arg_text.strip().strip('"\'')

    USER_STATE[message.from_user.id] = {
        "step": "COLLECTING_ANIME_FILES",
        "anime_name": anime_name,
        "season_override": season_override,
        "files": [],
        "status_msg_id": None,
        "seq_counter": 1
    }

    s_info = f"Season {season_override:02d}" if season_override else "Auto-detect (or S01)"
    await message.reply_text(
        f"🎬 **Anime Set:** `{anime_name}`\n"
        f"📺 **Season:** `{s_info}`\n\n"
        "Forward all the video files now, then send `/done` when finished."
    )


@Client.on_message((filters.document | filters.video | filters.photo) & filters.private)
async def handle_anime_media(client: Client, message: Message):
    user_id = message.from_user.id
    state = USER_STATE.get(user_id)
    if not state:
        return

    # 1. Handle Thumbnail Image Upload
    if state.get("step") == "AWAITING_THUMBNAIL":
        is_image_doc = (
            message.document
            and (message.document.mime_type or "").startswith("image/")
        )
        if not message.photo and not is_image_doc:
            await message.reply_text("❌ Please send a valid image/photo.")
            return

        thumb_path = os.path.join(THUMB_DIR, f"thumb_{user_id}.jpg")
        await client.download_media(message, file_name=thumb_path)

        file_id = message.photo.file_id if message.photo else message.document.file_id
        await save_user_thumb(user_id, file_id)

        USER_STATE.pop(user_id, None)
        await message.reply_text("✅ **Thumbnail saved successfully!** It will be attached to all renamed uploads.")
        return

    # 2. Handle Forwarded Anime Video Files
    if state.get("step") != "COLLECTING_ANIME_FILES":
        return

    media = message.video or message.document
    if not media:
        return

    file_name = media.file_name or (message.caption.splitlines()[0] if message.caption else f"video_{message.id}.mkv")
    mime = getattr(media, "mime_type", "") or ""
    if message.document and not (mime.startswith("video/") or file_name.lower().endswith((".mkv", ".mp4", ".avi", ".webm"))):
        return

    season, ep_num, quality, q_rank = parse_file_metadata(file_name)

    if ep_num is None:
        ep_num = state["seq_counter"]
        state["seq_counter"] += 1

    final_season = state["season_override"] if state["season_override"] is not None else (season or 1)

    state["files"].append({
        "message": message,
        "orig_name": file_name,
        "season": final_season,
        "ep_num": ep_num,
        "quality": quality,
        "q_rank": q_rank,
        "size": media.file_size
    })

    if user_id in DEBOUNCE_TASKS:
        DEBOUNCE_TASKS[user_id].cancel()

    async def update_counter():
        await asyncio.sleep(1.5)
        count = len(state["files"])
        text = f"📥 **Queued {count} file(s)** for `{state['anime_name']}`.\nKeep forwarding or send `/done` to start processing."
        try:
            if state["status_msg_id"]:
                await client.edit_message_text(user_id, state["status_msg_id"], text)
            else:
                m = await message.reply_text(text)
                state["status_msg_id"] = m.id
        except Exception:
            pass

    DEBOUNCE_TASKS[user_id] = asyncio.create_task(update_counter())


@Client.on_message(filters.command("done") & filters.private)
async def done_anime_command(client: Client, message: Message):
    user_id = message.from_user.id
    state = USER_STATE.get(user_id)

    if not state or state.get("step") != "COLLECTING_ANIME_FILES":
        await message.reply_text("❌ No active `/anime` session. Start one with `/anime \"Anime Name\"`.")
        return

    files = state["files"]
    if not files:
        await message.reply_text("❌ No files were forwarded! Forward files first or start over with `/anime`.")
        return

    USER_STATE.pop(user_id, None)
    if user_id in DEBOUNCE_TASKS:
        DEBOUNCE_TASKS.pop(user_id).cancel()

    # Sort strictly by Episode (1, 2, 3...) then Quality (480p -> 720p -> 1080p)
    files.sort(key=lambda x: (x["ep_num"], x["q_rank"]))

    anime_name = state["anime_name"]
    total = len(files)
    target_channel = int(config.FILE_STORE_CHANNEL) if config.FILE_STORE_CHANNEL else user_id

    # Restore thumbnail from MongoDB if Koyeb container restarted and wiped local disk
    thumb_path = os.path.join(THUMB_DIR, f"thumb_{user_id}.jpg")
    if not os.path.exists(thumb_path):
        thumb_file_id = await get_user_thumb(user_id)
        if thumb_file_id:
            try:
                await client.download_media(thumb_file_id, file_name=thumb_path)
            except Exception:
                thumb_path = None
        else:
            thumb_path = None

    status_msg = await message.reply_text(f"🚀 **Processing {total} files** for `{anime_name}`...")

    for idx, item in enumerate(files, 1):
        ep_num = item["ep_num"]
        season = item["season"]
        quality = item["quality"]
        orig_msg = item["message"]

        temp_input = os.path.join(DOWNLOAD_DIR, f"raw_{user_id}_{idx}_{item['orig_name']}")
        output_path = None

        try:
            last_edit = [0.0]

            async def progress_cb(current, total_bytes, action_label):
                now = time.time()
                if now - last_edit[0] >= 5 or current == total_bytes:
                    last_edit[0] = now
                    pct = (current / total_bytes) * 100 if total_bytes else 0
                    try:
                        await status_msg.edit_text(
                            f"⚙️ **[{idx}/{total}] {anime_name}**\n"
                            f"📺 Season {season} • Episode {ep_num:02d} ({quality})\n"
                            f"{action_label}: `{pct:.1f}%`"
                        )
                    except Exception:
                        pass

            # 1. Download
            await status_msg.edit_text(
                f"⬇️ **[{idx}/{total}] Downloading...**\n"
                f"📺 Season {season} • Episode {ep_num:02d} ({quality})"
            )
            downloaded_path = await client.download_media(
                orig_msg,
                file_name=temp_input,
                progress=progress_cb,
                progress_args=("⬇️ Downloading",)
            )

            # 2. FFprobe + FFmpeg Remux (Tamil default + English-only Subtitles)
            await status_msg.edit_text(
                f"🎛 **[{idx}/{total}] Analyzing & Remuxing...**\n"
                f"📺 Season {season} • Episode {ep_num:02d} ({quality})"
            )
            output_path, final_filename, full_audios, sub_status = await analyze_and_remux(
                downloaded_path, DOWNLOAD_DIR, anime_name, season, ep_num, quality
            )

            if downloaded_path and os.path.exists(downloaded_path):
                os.remove(downloaded_path)

            # 3. Upload with exact caption format & thumbnail
            q_display = quality if quality != "Unknown" else "HD"
            caption = (
                f"{anime_name}\n"
                f"Season {int(season)} Episode {int(ep_num)} {q_display}\n"
                f"Audios - {full_audios}\n"
                f"Sub - {sub_status}"
            )

            send_kwargs = {
                "chat_id": target_channel,
                "document": output_path,
                "file_name": final_filename,
                "caption": caption,
                "force_document": True,
                "progress": progress_cb,
                "progress_args": ("⬆️ Uploading",)
            }
            if thumb_path and os.path.exists(thumb_path):
                send_kwargs["thumb"] = thumb_path

            await client.send_document(**send_kwargs)

        except Exception as e:
            await message.reply_text(
                f"❌ **Failed [{idx}/{total}]** (S{season:02d}E{ep_num:02d} {quality}):\n`{str(e)}`"
            )
        finally:
            if os.path.exists(temp_input):
                os.remove(temp_input)
            if output_path and os.path.exists(output_path):
                os.remove(output_path)

    await status_msg.edit_text(f"🎉 **Completed!** All {total} files for `{anime_name}` have been processed and uploaded.")