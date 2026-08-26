import asyncio
asyncio.set_event_loop(asyncio.new_event_loop())

from pyrogram import Client
import config
from web_server import start_web_server

class ToonBot(Client):
    def __init__(self):
        super().__init__(
            name="ToonBotSession",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            bot_token=config.BOT_TOKEN,
            plugins=dict(root="handlers")
        )

    async def start(self):
        await super().start()
        me = await self.get_me()
        print(f"Bot started successfully as @{me.username}.")
        
        # Start web server for Koyeb Health Checks
        await start_web_server()

    async def stop(self, *args):
        await super().stop()
        print("Bot stopped.")

if __name__ == "__main__":
    print("Starting Bot...")
    bot = ToonBot()
    bot.run()