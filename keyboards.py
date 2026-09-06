from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton

def start_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Help", callback_data="help_menu"),
         InlineKeyboardButton("About", callback_data="about_menu")]
    ])

def search_results_keyboard(results, query_id, current_page, has_next, mode="scrape"):
    """Creates a keyboard for scraped results with pagination and mode tracking."""
    buttons = []
    
    for item in results:
        # callback: dl_scrape_ID or dl_batch_ID
        buttons.append([InlineKeyboardButton(item['title'], callback_data=f"dl_{mode}_{item['id']}")])
    
    nav_buttons = []
    if current_page > 1:
        nav_buttons.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"pg_{mode}_{query_id}_{current_page - 1}"))
    if has_next:
        nav_buttons.append(InlineKeyboardButton("Next ➡️", callback_data=f"pg_{mode}_{query_id}_{current_page + 1}"))
        
    if nav_buttons:
        buttons.append(nav_buttons)
        
    return InlineKeyboardMarkup(buttons)

def confirm_anime_keyboard(item_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Confirm", callback_data=f"confirm_{item_id}"),
            InlineKeyboardButton("✏️ Overwrite", callback_data=f"overwrite_{item_id}")
        ]
    ])

def cache_decision_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔄 Refetch All", callback_data="cache_refetch"),
            InlineKeyboardButton("✅ Fetch Missing", callback_data="cache_missing")
        ]
    ])