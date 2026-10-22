import re
import asyncio
from pyrogram import Client, filters
from pyrogram.enums import ParseMode
from pyrogram.types import Message, CallbackQuery
from utils.scraper import search_toonworld, get_episodes, get_direct_links
from utils.state import SEARCH_CACHE, QUERY_CACHE, USER_STATE
from keyboards import search_results_keyboard, confirm_anime_keyboard, cache_decision_keyboard
from utils.github import trigger_bypass_action
from utils.db import get_cached_episode, save_bypassed_link
import config
import uuid

# ==========================================
# 1. SEARCHING (/scrape & /batch)
# ==========================================
@Client.on_message(filters.command(["scrape", "batch"]) & filters.private)
async def search_command(client: Client, message: Message):
    if len(message.command) < 2:
        await message.reply_text(f"Please provide an anime name.\nUsage: `{message.command[0]} Naruto`")
        return
        
    mode = message.command[0] # 'scrape' or 'batch'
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
@Client.on_callback_query(filters.regex(r"^confirm_"))
async def confirm_handler(client: Client, query: CallbackQuery):
    user_id = query.from_user.id
    state = USER_STATE.get(user_id)
    
    if not state or state["step"] != "CONFIRM_TITLE":
        return await query.answer("Invalid session.", show_alert=True)
        
    await query.message.edit_text("⏳ Scraping episodes list...")
    
    episodes = await get_episodes(state["url"])
    if not episodes:
        return await query.message.edit_text("❌ Failed to find any episodes on this page.")
        
    state["episodes"] = episodes
    mode = state["mode"]
    
    if mode == "scrape":
        state["step"] = "AWAITING_EPISODES"
        ep_text = "**Available Episodes:**\n\n"
        for ep_num, ep_data in sorted(episodes.items()):
            ep_text += f"**Ep {ep_num}:** {ep_data['title']}\n"
            
        ep_text += "\n✍️ **Send the episode numbers you want to process.**\n*(Example: `1,2,3` or `1-4`)*"
        
        if len(ep_text) > 4000:
            parts = [ep_text[i:i+4000] for i in range(0, len(ep_text), 4000)]
            for part in parts:
                await query.message.reply_text(part)
        else:
            await query.message.edit_text(ep_text)
            
    elif mode == "batch":
        # Automatically select all episodes and force "refetch"
        valid_eps = sorted(list(episodes.keys()))
        USER_STATE.pop(user_id, None)
        await query.message.edit_text(f"🚀 **BATCH MODE ACTIVATED**\nQueuing all {len(valid_eps)} episodes...")
        await execute_scraping_process(client, user_id, state, valid_eps, "refetch", query.message)

# ==========================================
# 4. PROCESS QUEUE & GITHUB TRIGGER
# ==========================================
async def execute_scraping_process(client: Client, user_id: int, state: dict, valid_eps: list, fetch_mode: str, message: Message):
    anime_name = state["anime_name"]
    season = state["season"]
    episodes = state["episodes"]
    
    semaphore = asyncio.Semaphore(3)

    async def process_single_episode(ep_num):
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
                q = link['quality']
                link['anime_name'] = anime_name
                link['season'] = season
                link['episode'] = ep_num
                
                if fetch_mode == "missing" and q in cached_data_dict:
                    cached_links_list.append({
                        "quality": q,
                        "initial_url": link['url'],
                        "final_url": cached_data_dict[q]["final_url"]
                    })
                else:
                    missing_links.append(link)

            if not missing_links:
                # 🌟 HTML FORMATTING FOR INSTANT DB CACHE 🌟
                msg_text = f"🎬 <b>{anime_name}</b>\n┈┈┈┈┈┈┈┈┈\n📺 Season {season} • Episode {ep_num:02d}\n\n"
                for c in cached_links_list:
                    msg_text += f"🎞 <b>{c['quality']}</b>\n"
                    msg_text += f"└ 🔗 <a href='{c['initial_url']}'>Source</a>\n"
                    msg_text += f"└ 📥 Bypassed - <code>{c['final_url']}</code>\n\n"
                msg_text += "━━━━━━━━━━━━━━\n⚡ <i>(Loaded instantly from Database)</i>"
                
                await client.send_message(
                    user_id, 
                    msg_text, 
                    parse_mode=ParseMode.HTML, 
                    disable_web_page_preview=True
                )
                if config.LOG_CHANNEL:
                    await client.send_message(
                        int(config.LOG_CHANNEL), 
                        msg_text, 
                        parse_mode=ParseMode.HTML, 
                        disable_web_page_preview=True
                    )
            else:
                # TRIGGER GITHUB
                msg = await client.send_message(
                    user_id, 
                    f"🎬 <b>{anime_name}</b>\n┈┈┈┈┈┈┈┈┈\n📺 Season {season} • Episode {ep_num:02d}\n\n<i>(Found {len(cached_links_list)} in DB, {len(missing_links)} need bypassing)</i>\n⏳ <i>Booting GitHub Cloud Server...</i>",
                    parse_mode=ParseMode.HTML
                )
                await trigger_bypass_action(user_id, msg.id, missing_links, cached_links_list)

                while True:
                    await asyncio.sleep(8)
                    updated_msg = await client.get_messages(user_id, message_ids=msg.id)
                    if "🏁" in updated_msg.text:
                        break

    tasks = [process_single_episode(ep) for ep in valid_eps]
    await asyncio.gather(*tasks)
    await client.send_message(user_id, "🎉 <b>All requested episodes have been fully processed!</b>", parse_mode=ParseMode.HTML)

@Client.on_message(filters.text & filters.private)
async def handle_episode_input(client: Client, message: Message):
    user_id = message.from_user.id
    state = USER_STATE.get(user_id)
    
    if not state or state.get("step") != "AWAITING_EPISODES": return 
        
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