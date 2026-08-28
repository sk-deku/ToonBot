import re
from pyrogram import Client, filters
from pyrogram.types import Message, CallbackQuery
from utils.scraper import search_toonworld, get_episodes, get_direct_links
from utils.state import SEARCH_CACHE, QUERY_CACHE, USER_STATE
from keyboards import search_results_keyboard, confirm_anime_keyboard
from utils.bypasser import process_toonworld_link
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
    for i, ep in enumerate(episodes, 1):
        ep_text += f"{i}. {ep['title']}\n"
        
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
    
    if not state or state.get("step") != "AWAITING_EPISODES":
        return 
        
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
    valid_indices = sorted([i for i in ep_indices if 1 <= i <= len(episodes)])
    
    if not valid_indices:
        await message.reply_text("❌ No valid episodes selected.")
        return
        
    await message.reply_text(f"🚀 Scraping links for {len(valid_indices)} episodes...")
    
    anime_name = state["anime_name"]
    season = state["season"]
    
    for idx in valid_indices:
        ep_data = episodes[idx - 1]
        status = await message.reply_text(f"🔄 Extracting shortener links for **Episode {idx}**...")
        
        # 1. Scrape the redirect links from WordPress
        links = await get_direct_links(ep_data["url"])
        
        if not links:
            await status.edit_text(f"❌ Failed to find expected qualities for Episode {idx}.")
            continue
            
        # 2. Fire the heavy bypassing task to GitHub Actions!
        await status.edit_text(f"☁️ Links extracted for Episode {idx}!\nSending to **GitHub Actions Cloud** for Cloudflare Bypass...")
        
        success = await trigger_bypass_action(
            chat_id=user_id,
            anime_name=anime_name,
            season=season,
            episode=idx,
            links=links
        )
        
        if success:
            await status.edit_text(f"✅ **Episode {idx} processing in Cloud.**\n\nGitHub will send you the final links automatically once bypassed (Usually takes 30-60 seconds)!")
        else:
            await status.edit_text(f"❌ Failed to trigger GitHub Actions for Episode {idx}. Check Koyeb logs.")
        
    USER_STATE.pop(user_id, None)