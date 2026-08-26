from pyrogram import Client, filters
from pyrogram.types import Message, CallbackQuery
from strings import START_TEXT
from keyboards import start_keyboard

@Client.on_message(filters.command("start") & filters.private)
async def start_command(client: Client, message: Message):
    await message.reply_text(
        text=START_TEXT.format(name=message.from_user.first_name),
        reply_markup=start_keyboard()
    )

@Client.on_callback_query(filters.regex("^(help_menu|about_menu)$"))
async def callback_handlers(client: Client, query: CallbackQuery):
    if query.data == "help_menu":
        await query.answer("Future Scraping Help Menu Goes Here!", show_alert=True)
    elif query.data == "about_menu":
        await query.answer("ToonBot v1.0\nCreated for Toonworld4all.", show_alert=True)