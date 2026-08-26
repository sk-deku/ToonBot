from pyrogram import Client, filters
from pyrogram.types import Message
from utils.bypasser import process_toonworld_link

@Client.on_message(filters.command("bypass") & filters.private)
async def bypass_command(client: Client, message: Message):
    if len(message.command) < 2:
        await message.reply_text("Please provide a link.\nUsage: `/bypass https://...`")
        return
        
    url = message.command[1]
    target_domain = "exeygo.com"
    
    status_msg = await message.reply_text(f"🔄 **Processing link...**\nTargeting: `{target_domain}`")
    
    # We no longer pass browser_context!
    success, result = await process_toonworld_link(url, target_domain)
    
    if success:
        text = f"✅ **Successfully Bypassed!**\n\n**Final Destination URL:**\n`{result}`"
    else:
        text = f"❌ **Bypass Failed:**\n`{result}`"
        
    await status_msg.edit_text(text, disable_web_page_preview=True)