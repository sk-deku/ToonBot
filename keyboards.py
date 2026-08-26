from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton

def start_keyboard():
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Help", callback_data="help_menu"),
                InlineKeyboardButton("About", callback_data="about_menu")
            ]
        ]
    )