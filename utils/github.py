import aiohttp
import json
import config

async def trigger_bypass_action(chat_id: int, message_id: int, missing_links: list, cached_links: list):
    url = f"https://api.github.com/repos/{config.GITHUB_REPO}/actions/workflows/bypass.yml/dispatches"
    
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "Authorization": f"token {config.GITHUB_TOKEN}"
    }
    
    payload = {
        "ref": "Master", 
        "inputs": {
            "chat_id": str(chat_id),
            "message_id": str(message_id),
            "links_json": json.dumps(missing_links),
            "cached_json": json.dumps(cached_links),
            "bot_token": config.BOT_TOKEN,
            "mongo_uri": config.MONGO_URI,
            "log_channel": config.LOG_CHANNEL
        }
    }
    
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.post(url, json=payload) as response:
            return response.status in [200, 204]