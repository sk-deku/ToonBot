import aiohttp
import config

async def trigger_bypass_action(chat_id: int, message_id: int, redirect_url: str, quality: str):
    """Triggers 1 GitHub Action Job per Quality."""
    url = f"https://api.github.com/repos/{config.GITHUB_REPO}/actions/workflows/bypass.yml/dispatches"
    
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "Authorization": f"token {config.GITHUB_TOKEN}"
    }
    
    payload = {
        "ref": "main", 
        "inputs": {
            "chat_id": str(chat_id),
            "message_id": str(message_id),
            "redirect_url": redirect_url,
            "quality": quality,
            "bot_token": config.BOT_TOKEN 
        }
    }
    
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.post(url, json=payload) as response:
            return response.status in [200, 204]