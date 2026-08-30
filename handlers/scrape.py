import re, asyncio, json
from pyrogram import Client, filters
from pyrogram.types import Message, CallbackQuery
from utils.scraper import search_toonworld, get_episodes, get_direct_links
from utils.state import SEARCH_CACHE, QUERY_CACHE, USER_STATE
from keyboards import search_results_keyboard, confirm_anime_keyboard
from utils.bypasser import process_toonworld_link
from utils.database import get_episode, save_episode
from utils.github import trigger_bypass_action

# ---------------------------------------------
# 1. SEARCHING
# ---------------------------------------------
@Client.on_message(filters.command("scrape") & filters.private)
async def scrape_command(client: Client, message: Message):
    if len(message.command) < 2:
        await message.reply_text("Please provide an anime name.\nUsage: `/scrape Naruto`")
        return
        
    query = " ".join(message.command[1:])
    status_msg = await message.reply_text(f"🔍 Searching for **{query}**...")
    
    results, has_next = await search_toonworld(query, page=1)
    
    if not results:
        await status_msg.edit_text(f"❌ No results found for **{query}**.")
        return
        
    import uuid
    query_id = str(uuid.uuid4())[:8]
    QUERY_CACHE[query_id] = query
    
    keyboard = search_results_keyboard(results, query_id, 1, has_next)
    await status_msg.edit_text(f"✅ **Search Results for:** `{query}`\nSelect one below:", reply_markup=keyboard)

@Client.on_callback_query(filters.regex(r"^pg_"))
async def pagination_handler(client: Client, query: CallbackQuery):
    _, query_id, page = query.data.split("_")
    page = int(page)
    
    original_query = QUERY_CACHE.get(query_id)
    if not original_query:
        await query.answer("Session expired.", show_alert=True)
        return
        
    results, has_next = await search_toonworld(original_query, page=page)
    keyboard = search_results_keyboard(results, query_id, page, has_next)
    await query.message.edit_text(f"✅ **Search Results for:** `{original_query}` (Page {page})", reply_markup=keyboard)


# ---------------------------------------------
# 2. TITLE PARSING & CONFIRMATION
# ---------------------------------------------
@Client.on_callback_query(filters.regex(r"^dl_"))
async def selection_handler(client: Client, query: CallbackQuery):
    _, item_id = query.data.split("_")
    item_data = SEARCH_CACHE.get(item_id)
    
    if not item_data:
        await query.answer("Session expired.", show_alert=True)
        return
        
    raw_title = item_data['title']
    
    # Regex to extract "Name Season X"
    match = re.search(r'^(.*?)\s+Season\s+(\d+)', raw_title, re.IGNORECASE)
    if match:
        anime_name = match.group(1).strip()
        season = match.group(2).strip()
    else:
        anime_name = raw_title.split('[')[0].strip()
        season = "1"
        
    # Save to user state
    USER_STATE[query.from_user.id] = {
        "step": "CONFIRM_TITLE",
        "url": item_data['url'],
        "anime_name": anime_name,
        "season": season,
        "raw_title": raw_title
    }
    
    text = f"**Extracted Info:**\n\nAnime Name - `{anime_name}`\nSeason - `{season}`\n\nAre these correct?"
    await query.message.edit_text(text, reply_markup=confirm_anime_keyboard(item_id))


# ---------------------------------------------
# 3. EPISODE LISTING
# ---------------------------------------------
@Client.on_callback_query(filters.regex(r"^confirm_"))
async def confirm_handler(client: Client, query: CallbackQuery):
    user_id = query.from_user.id
    state = USER_STATE.get(user_id)
    
    if not state or state["step"] != "CONFIRM_TITLE":
        await query.answer("Invalid session.", show_alert=True)
        return
        
    await query.message.edit_text("⏳ Scraping episodes list...")
    
    episodes = await get_episodes(state["url"])
    if not episodes:
        await query.message.edit_text("❌ Failed to find any episodes on this page.")
        return
        
    state["episodes"] = episodes
    state["step"] = "AWAITING_EPISODES"
    
    # Format episodes text
    ep_text = "**Available Episodes:**\n\n"
    
    # Sorts the dictionary by episode number so they display in order
    for ep_num, ep_data in sorted(episodes.items()):
        ep_text += f"**Ep {ep_num}:** {ep_data['title']}\n"
        
    ep_text += "\n✍️ **Send the episode numbers you want to process.**\n*(Example: `1,2,3` or `1-4`)*"
    
    # Telegram max length is 4096. Split if necessary.
    if len(ep_text) > 4000:
        parts = [ep_text[i:i+4000] for i in range(0, len(ep_text), 4000)]
        for part in parts:
            await query.message.reply_text(part)
    else:
        await query.message.edit_text(ep_text)


# ---------------------------------------------
# 4. PROCESSING & TRIGGERING GITHUB ACTIONS
# ---------------------------------------------
@Client.on_message(filters.text & filters.private)
async def process_episodes(client: Client, message: Message):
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
        await message.reply_text("❌ Invalid format. Use `1,2,3` or `1-4`.")
        return

    episodes = state["episodes"]
    valid_eps = sorted([i for i in ep_indices if i in episodes])
    
    if not valid_eps:
        await message.reply_text("❌ No valid episodes found.")
        return
        
    USER_STATE.pop(user_id, None)
    await message.reply_text(f"🚀 Queuing {len(valid_eps)} episodes. (Max 3 concurrently)...")
    
    anime_name = state["anime_name"]
    season = state["season"]
    semaphore = asyncio.Semaphore(3)

    async def process_single_episode(ep_num):
        async with semaphore:
            # 🛑 1. Check MongoDB First!
            cached_data = await get_episode(anime_name, season, ep_num)
            if cached_data and cached_data.get("qualities"):
                text = f"⚡ **INSTANT CACHE FETCH**\n🎬 **{anime_name} - S{season} E{ep_num:02d}**\n\n"
                for q, data in cached_data["qualities"].items():
                    text += f"📺 **{q}**\n📥 [Download Link]({data['final_url']})\n\n"
                if cached_data.get("channel_msg_link"):
                    text += f"📢 **Channel Post:** [View Here]({cached_data['channel_msg_link']})"
                
                await client.send_message(user_id, text, disable_web_page_preview=True)
                return

            # 2. Not in DB. Scrape redirect links
            ep_data = episodes[ep_num]
            links = await get_direct_links(ep_data["url"])
            if not links:
                await client.send_message(user_id, f"❌ Failed to extract links for Episode {ep_num}.")
                return

            tracker_messages = []
            job_payload = []
            
            for link in links:
                msg = await client.send_message(
                    user_id, 
                    f"🎬 **{anime_name} - S{season} E{ep_num:02d}**\n📺 **{link['quality']}**\n⏳ *Booting GitHub Matrix Node...*"
                )
                tracker_messages.append(msg)
                job_payload.append({
                    "quality": link['quality'],
                    "url": link['url'],
                    "msg_id": msg.id
                })

            success = await trigger_bypass_action(user_id, json.dumps(job_payload))
            if not success:
                for m in tracker_messages:
                    await m.edit_text("❌ Failed to trigger GitHub Action.")
                return

            # 3. Poll Telegram Messages until GitHub finishes
            while True:
                await asyncio.sleep(8) 
                updated_msgs = await client.get_messages(user_id, message_ids=[m.id for m in tracker_messages])
                
                all_done = True
                for um in updated_msgs:
                    if um.text and "✅" not in um.text and "❌" not in um.text:
                        all_done = False
                        break
                if all_done: break

            # 🛑 4. Extract Final Links, Send to Channel, and Save to DB!
            qualities_data = {}
            for um in updated_msgs:
                if not um.text or "✅" not in um.text: continue
                
                q_match = re.search(r'📺 \*\*(.*?)\*\*', um.text)
                r_match = re.search(r'🔗 \*\*Target:\*\* `(.*?)`', um.text)
                f_match = re.search(r'📥 \*\*Final Link:\*\* `(.*?)`', um.text)
                
                if q_match and r_match and f_match:
                    qualities_data[q_match.group(1)] = {
                        "redirect_url": r_match.group(1),
                        "final_url": f_match.group(1)
                    }

            if qualities_data:
                # Format Channel Message
                chan_msg = f"🎬 **{anime_name}**\n**Season:** {season} | **Episode:** {ep_num:02d}\n\n"
                for q, urls in qualities_data.items():
                    chan_msg += f"📺 **{q}**\n📥 **Download:** [Click Here]({urls['final_url']})\n\n"
                
                channel_link = None
                if config.CHANNEL_ID:
                    try:
                        sent_msg = await client.send_message(config.CHANNEL_ID, chan_msg, disable_web_page_preview=True)
                        channel_link = sent_msg.link
                    except Exception as e:
                        print(f"Failed to send to channel: {e}")
                
                # Save to MongoDB
                await save_episode(anime_name, season, ep_num, qualities_data, channel_link)
                await client.send_message(user_id, f"✅ Episode {ep_num} saved to Database!")

    tasks = [process_single_episode(ep) for ep in valid_eps]
    await asyncio.gather(*tasks)
    await message.reply_text("🎉 **All requested episodes have been fully processed!**")