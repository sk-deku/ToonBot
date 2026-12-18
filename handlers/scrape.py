import re
import asyncio
from pyrogram import Client, filters
from pyrogram.types import Message, CallbackQuery
from utils.scraper import search_toonworld, get_episodes, get_direct_links
from utils.state import SEARCH_CACHE, QUERY_CACHE, USER_STATE
from keyboards import search_results_keyboard, confirm_anime_keyboard, cache_decision_keyboard
from utils.github import trigger_bypass_action
from utils.db import get_cached_episode, save_bypassed_link
import config
import html
from pyrogram.enums import ParseMode
import uuid

# ==========================================
# 1. SEARCHING (/scrape & /batch)
# ==========================================
@Client.on_message(filters.command(["scrape", "batch"]) & filters.private)
async def search_command(client: Client, message: Message):
    if len(message.command) < 2:
        await message.reply_text(f"Please provide an anime name.\nUsage: `{message.command[0]} Naruto`")
        return
        
    mode = message.command[0]
    query = " ".join(message.command[1:])
    status_msg = await message.reply_text(f"🔍 Searching for **{query}**...")
    
    results, has_next = await search_toonworld(query, page=1)
    
    if not results:
        await status_msg.edit_text(f"❌ No results found for **{query}**.")
        return
        
    query_id = str(uuid.uuid4())[:8]
    QUERY_CACHE[query_id] = query
    
    keyboard = search_results_keyboard(results, query_id, 1, has_next, mode)
    await status_msg.edit_text(f"✅ **Search Results for:** `{query}`\nSelect one below:", reply_markup=keyboard)

@Client.on_callback_query(filters.regex(r"^pg_(scrape|batch)_"))
async def pagination_handler(client: Client, query: CallbackQuery):
    _, mode, query_id, page = query.data.split("_")
    page = int(page)
    
    original_query = QUERY_CACHE.get(query_id)
    if not original_query:
        return await query.answer("Session expired.", show_alert=True)
        
    results, has_next = await search_toonworld(original_query, page=page)
    keyboard = search_results_keyboard(results, query_id, page, has_next, mode)
    await query.message.edit_text(f"✅ **Search Results for:** `{original_query}` (Page {page})", reply_markup=keyboard)

# ==========================================
# 2. TITLE PARSING & CONFIRMATION
# ==========================================
@Client.on_callback_query(filters.regex(r"^dl_(scrape|batch)_"))
async def selection_handler(client: Client, query: CallbackQuery):
    _, mode, item_id = query.data.split("_")
    item_data = SEARCH_CACHE.get(item_id)
    
    if not item_data:
        return await query.answer("Session expired.", show_alert=True)
        
    raw_title = item_data['title']
    
    match = re.search(r'^(.*?)\s+Season\s+(\d+)', raw_title, re.IGNORECASE)
    if match:
        anime_name = match.group(1).strip()
        season = match.group(2).strip()
    else:
        anime_name = raw_title.split('[')[0].strip()
        season = "1"
        
    USER_STATE[query.from_user.id] = {
        "step": "CONFIRM_TITLE",
        "mode": mode,
        "url": item_data['url'],
        "anime_name": anime_name,
        "season": season,
        "raw_title": raw_title
    }
    
    text = f"**Extracted Info:**\n\nAnime Name - `{anime_name}`\nSeason - `{season}`\nMode - `{mode.upper()}`\n\nAre these correct?"
    await query.message.edit_text(text, reply_markup=confirm_anime_keyboard(item_id))

# ==========================================
# 3. EPISODE LISTING / BATCH QUEUING
# ==========================================
async def proceed_to_episodes(client: Client, user_id: int, state: dict, message_obj):
    """Helper function to fetch episodes after title is confirmed/overwritten."""
    episodes = await get_episodes(state["url"])
    if not episodes:
        return await message_obj.reply_text("❌ Failed to find any episodes on this page.")
        
    state["episodes"] = episodes
    mode = state["mode"]
    
    if mode == "scrape":
        state["step"] = "AWAITING_EPISODES"
        ep_text = "**Available Episodes:**\n\n"
        for ep_num, ep_data in sorted(episodes.items()):
            ep_text += f"**Ep {ep_num}:** {ep_data['title']}\n"
            
        ep_text += "\n✍️ **Send the episode numbers you want to process.**\n*(Example: `1,2,3` or `1-4`)*"
        
        if len(ep_text) > 4000:
            for i in range(0, len(ep_text), 4000):
                await client.send_message(user_id, ep_text[i:i+4000])
        else:
            await client.send_message(user_id, ep_text)
            
    elif mode == "batch":
        valid_eps = sorted(list(episodes.items()))
        # Automatically select all episode numbers
        valid_eps_nums = sorted(list(episodes.keys()))
        USER_STATE.pop(user_id, None)
        msg = await client.send_message(user_id, f"🚀 **BATCH MODE ACTIVATED**\nQueuing all {len(valid_eps_nums)} episodes...")
        await execute_scraping_process(client, user_id, state, valid_eps_nums, "refetch", msg)

@Client.on_callback_query(filters.regex(r"^confirm_"))
async def confirm_handler(client: Client, query: CallbackQuery):
    user_id = query.from_user.id
    state = USER_STATE.get(user_id)
    
    if not state or state["step"] != "CONFIRM_TITLE":
        return await query.answer("Invalid session.", show_alert=True)
        
    await query.message.edit_text("⏳ Scraping episodes list...")
    await proceed_to_episodes(client, user_id, state, query.message)

@Client.on_callback_query(filters.regex(r"^overwrite_"))
async def overwrite_handler(client: Client, query: CallbackQuery):
    """Handles the Overwrite button click."""
    user_id = query.from_user.id
    state = USER_STATE.get(user_id)
    
    if not state or state["step"] != "CONFIRM_TITLE":
        return await query.answer("Invalid session.", show_alert=True)
        
    state["step"] = "AWAITING_OVERWRITE"
    await query.message.edit_text(
        "✏️ **Overwrite Mode**\n\nPlease send the correct Anime Name and Season separated by a `|` symbol.\n\n"
        "**Example:** `Naruto Shippuden | 10`"
    )

# ==========================================
# 4. PROCESS QUEUE & GITHUB TRIGGER
# ==========================================
async def execute_scraping_process(client: Client, user_id: int, state: dict, valid_eps: list, fetch_mode: str, message: Message):
    anime_name = state["anime_name"]
    season = state["season"]
    episodes = state["episodes"]

    semaphore = asyncio.Semaphore(3)
    ep_results = {}
    ep_events = {ep: asyncio.Event() for ep in valid_eps}

    async def process_single_episode(ep_num):
        try:
            async with semaphore:
                ep_data = episodes[ep_num]

                scraped_links = await get_direct_links(ep_data["url"])
                if not scraped_links:
                    await client.send_message(user_id, f"❌ Failed to extract links for Episode {ep_num}.")
                    return

                cached_data_dict = await get_cached_episode(anime_name, season, ep_num)
                missing_links = []
                cached_links_list = []

                for link in scraped_links:
                    q = link["quality"]
                    link["anime_name"] = anime_name
                    link["season"] = season
                    link["episode"] = ep_num

                    if fetch_mode == "missing" and q in cached_data_dict:
                        cached_links_list.append({
                            "quality": q,
                            "initial_url": link["url"],
                            "final_url": cached_data_dict[q]["final_url"],
                        })
                    else:
                        missing_links.append(link)

                if not missing_links:
                    e_anime = html.escape(str(anime_name))
                    e_season = html.escape(str(season))
                    msg_text = f"🎬 <b>{e_anime}</b>\n┈┈┈┈┈┈┈┈┈\n📺 Season {e_season} • Episode {ep_num:02d}\n\n"
                    for c in cached_links_list:
                        e_q = html.escape(str(c["quality"]))
                        e_src = html.escape(str(c["initial_url"]), quote=True)
                        e_fin = html.escape(str(c["final_url"]))
                        msg_text += f'🎞 {e_q}\n└ 🔗 <a href="{e_src}">Source</a>\n└ 📥 Bypassed - {e_fin}\n\n'
                    msg_text += "━━━━━━━━━━━━━━\n⚡ <i>(Loaded instantly from Database)</i>"

                    # Queue for strict ordered posting
                    ep_results[ep_num] = {"html": msg_text, "send_dm": True}
                else:
                    msg = await client.send_message(
                        user_id,
                        f"🎬 {anime_name}\n┈┈┈┈┈┈┈┈┈\n📺 Season {season} • Episode {ep_num:02d}\n\n"
                        f"*(Found {len(cached_links_list)} in DB, {len(missing_links)} need bypassing)*\n⏳ *Booting GitHub Cloud Server...*"
                    )
                    success = await trigger_bypass_action(user_id, msg.id, missing_links, cached_links_list)

                    if not success:
                        await msg.edit_text("❌ **Failed to trigger GitHub Action.**\nPlease check Koyeb logs for the API Error.")
                        return

                    while True:
                        await asyncio.sleep(8)
                        updated_msg = await client.get_messages(user_id, message_ids=msg.id)
                        if not updated_msg or not updated_msg.text:
                            break
                        if "🏁" in updated_msg.text:
                            ep_results[ep_num] = {"html": updated_msg.text.html, "send_dm": False}
                            break
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"❌ Error processing Episode {ep_num}: {e}")
        finally:
            # Always unblock the next episode in order, even if this episode failed
            ep_events[ep_num].set()

    async def ordered_publisher():
        """Posts completed episodes strictly in ascending episode order."""
        for ep_num in valid_eps:
            await ep_events[ep_num].wait()
            res = ep_results.get(ep_num)
            if not res:
                continue

            if res.get("send_dm"):
                await client.send_message(
                    user_id, res["html"], parse_mode=ParseMode.HTML, disable_web_page_preview=True
                )

            if config.LOG_CHANNEL:
                await client.send_message(
                    int(config.LOG_CHANNEL), res["html"], parse_mode=ParseMode.HTML, disable_web_page_preview=True
                )

    try:
        worker_tasks = [process_single_episode(ep) for ep in valid_eps]
        await asyncio.gather(*worker_tasks, ordered_publisher())
        await client.send_message(user_id, "🎉 **All requested episodes have been fully processed!**")
    except asyncio.CancelledError:
        await client.send_message(user_id, "🛑 **Scrape queue cancelled!**")
        raise

@Client.on_message(filters.text & filters.private & ~filters.regex(r"^/"))
async def handle_text_inputs(client: Client, message: Message):
    user_id = message.from_user.id
    state = USER_STATE.get(user_id)
    
    if not state: return 
    
    # --- HANDLE OVERWRITE TEXT INPUT ---
    if state["step"] == "AWAITING_OVERWRITE":
        if "|" not in message.text:
            return await message.reply_text("❌ Invalid format. Please use `Anime Name | Season` (e.g., `Naruto | 1`)")
            
        parts = message.text.split("|")
        state["anime_name"] = parts[0].strip()
        state["season"] = parts[1].strip()
        
        await message.reply_text(f"✅ Updated to:\n**Anime:** {state['anime_name']}\n**Season:** {state['season']}\n\n⏳ Scraping episodes list...")
        
        # Proceed as if they had clicked confirm
        await proceed_to_episodes(client, user_id, state, message)
        return
        
    # --- HANDLE EPISODE SELECTION TEXT INPUT ---
    elif state["step"] == "AWAITING_EPISODES":
        input_text = message.text.strip()
        ep_indices = set()
        
        try:
            for part in input_text.split(","):
                if "-" in part:
                    start, end = map(int, part.split("-"))
                    ep_indices.update(range(start, end + 1))
                else:
                    ep_indices.add(int(part))
        except ValueError:
            return await message.reply_text("❌ Invalid format. Use `1,2,3` or `1-4`.")

        episodes = state["episodes"]
        valid_eps = sorted([i for i in ep_indices if i in episodes])
        
        if not valid_eps:
            return await message.reply_text("❌ No valid episodes found matching those numbers.")
            
        has_cache = False
        for ep_num in valid_eps:
            cached_data = await get_cached_episode(state["anime_name"], state["season"], ep_num)
            if cached_data:
                has_cache = True
                break
                
        if has_cache:
            state["valid_eps"] = valid_eps
            state["step"] = "CACHE_DECISION"
            await message.reply_text(
                "🔍 **Cached links found!**\nDo you want to Refetch all qualities from scratch, or only fetch the Missing ones?",
                reply_markup=cache_decision_keyboard()
            )
        else:
            USER_STATE.pop(user_id, None)
            await message.reply_text(f"🚀 Queuing {len(valid_eps)} episodes...")
            await execute_scraping_process(client, user_id, state, valid_eps, "missing", message)

@Client.on_callback_query(filters.regex(r"^cache_(refetch|missing)$"))
async def cache_decision_handler(client: Client, query: CallbackQuery):
    user_id = query.from_user.id
    state = USER_STATE.get(user_id)
    
    if not state or state.get("step") != "CACHE_DECISION":
        return await query.answer("Session expired.", show_alert=True)
        
    fetch_mode = query.data.split("_")[1]
    valid_eps = state.get("valid_eps", [])
    
    USER_STATE.pop(user_id, None)
    await query.message.edit_text(f"🚀 Queuing {len(valid_eps)} episodes. (Mode: {fetch_mode.title()})...")
    await execute_scraping_process(client, user_id, state, valid_eps, fetch_mode, query.message)