import asyncio
import os
import re
import time
from pyrogram import Client, filters
from pyrogram.types import Message
import config
from utils.state import USER_STATE, ACTIVE_TASKS, register_task
from utils.processor import parse_file_metadata, analyze_and_remux
from utils.db import save_user_thumb, get_user_thumb

DOWNLOAD_DIR = "downloads"
THUMB_DIR = "thumbs"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
os.makedirs(THUMB_DIR, exist_ok=True)

DEBOUNCE_TASKS = {}


@Client.on_message(filters.command("clearall") & filters.private)
async def clearall_command(client: Client, message: Message):
    """Clears all pending queues/states and cancels currently running processing."""
    user_id = message.from_user.id

    # 1. Clear user state (anime files list, scrape state, overwrite state, etc.)
    USER_STATE.pop(user_id, None)

    # 2. Cancel debounce counter task if any
    if user_id in DEBOUNCE_TASKS:
        DEBOUNCE_TASKS.pop(user_id).cancel()

    # 3. Cancel all active processing tasks (downloads, ffmpeg, uploads, scrape queues)
    tasks = list(ACTIVE_TASKS.get(user_id, set()))
    cancelled_count = 0
    for task in tasks:
        if not task.done():
            task.cancel()
            cancelled_count += 1

    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)

    # 4. Clean up any leftover temp files for this user in downloads/
    for fname in os.listdir(DOWNLOAD_DIR):
        if fname.startswith(f"raw_{user_id}_"):
            try:
                os.remove(os.path.join(DOWNLOAD_DIR, fname))
            except Exception:
                pass

    if cancelled_count > 0:
        await message.reply_text("🛑 **Queue cleared & active processing cancelled!**")
    else:
        await message.reply_text("🧹 **Queue cleared!** Ready for new commands.")


@Client.on_message(filters.command(["thumbnail", "thumnail"]) & filters.private)
async def thumbnail_command(client: Client, message: Message):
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
        "status_msg_id": None
    }

    s_info = f"Season {season_override:02d}" if season_override is not None else "Extract from File Name / Caption"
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

    if state.get("step") != "COLLECTING_ANIME_FILES":
        return

    media = message.video or message.document
    if not media:
        return

    raw_file_name = media.file_name or ""
    caption_text = message.caption or ""
    display_name = raw_file_name or (caption_text.splitlines()[0] if caption_text else f"video_{message.id}.mkv")

    mime = getattr(media, "mime_type", "") or ""
    if message.document and not (mime.startswith("video/") or display_name.lower().endswith((".mkv", ".mp4", ".avi", ".webm"))):
        return

    # 1. Try extracting from File Name first
    s_fn, ep_fn, q_fn, rank_fn = parse_file_metadata(raw_file_name)

    # 2. Fallback to Caption for any missing field
    s_cap, ep_cap, q_cap, rank_cap = parse_file_metadata(caption_text)

    ep_num = ep_fn if ep_fn is not None else ep_cap
    parsed_season = s_fn if s_fn is not None else s_cap
    final_season = state["season_override"] if state["season_override"] is not None else parsed_season

    if q_fn != "Unknown":
        quality, q_rank = q_fn, rank_fn
    else:
        quality, q_rank = q_cap, rank_cap

    # Extra sorting hint if quality wasn't in filename or caption (for Telegram video messages)
    if quality == "Unknown" and message.video and message.video.height:
        vh = message.video.height
        if vh >= 2100: q_rank = 4
        elif vh >= 1000: q_rank = 3
        elif vh >= 700: q_rank = 2
        elif vh >= 450: q_rank = 1
        elif vh >= 340: q_rank = 0

    state["files"].append({
        "message": message,
        "orig_name": display_name,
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


async def _run_anime_queue(client: Client, user_id: int, message: Message, anime_name: str, files: list):
    total = len(files)
    target_channel = int(config.FILE_STORE_CHANNEL) if config.FILE_STORE_CHANNEL else user_id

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

    try:
        for idx, item in enumerate(files, 1):
            ep_num = item["ep_num"]
            season = item["season"]
            quality = item["quality"]
            orig_msg = item["message"]

            # Stop processing this file if Season or Episode failed to extract from both filename & caption
            if ep_num is None or season is None:
                missing = []
                if season is None:
                    missing.append("Season")
                if ep_num is None:
                    missing.append("Episode")
                await message.reply_text(
                    f"⛔ **Stopped [{idx}/{total}]** `{item['orig_name']}`\n"
                    f"Failed to extract **{' & '.join(missing)}** from both filename and caption."
                )
                continue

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

                # 2. FFprobe + FFmpeg Remux
                await status_msg.edit_text(
                    f"🎛 **[{idx}/{total}] Analyzing & Remuxing...**\n"
                    f"📺 Season {season} • Episode {ep_num:02d}"
                )
                output_path, final_filename, full_audios, sub_status, quality = await analyze_and_remux(
                    downloaded_path, DOWNLOAD_DIR, anime_name, season, ep_num, fallback_quality=quality
                )

                if downloaded_path and os.path.exists(downloaded_path):
                    os.remove(downloaded_path)

                # 3. Upload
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

            except asyncio.CancelledError:
                raise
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

    except asyncio.CancelledError:
        try:
            await status_msg.edit_text(f"🛑 **Cancelled!** Stopped processing `{anime_name}`.")
        except Exception:
            pass
        raise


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

    files.sort(key=lambda x: (
            x["season"] if x["season"] is not None else 999999,
            x["ep_num"] if x["ep_num"] is not None else 999999,
            x["q_rank"]
        ))
    
    # Start as a tracked background task so /clearall can cancel it anytime
    task = asyncio.create_task(
        _run_anime_queue(client, user_id, message, state["anime_name"], files)
    )
    register_task(user_id, task)