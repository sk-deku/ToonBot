import aiohttp
import config

async def trigger_bypass_action(chat_id: int, payload_json: str):
    """Triggers 1 GitHub Action Workflow that splits into 3 Parallel Matrix Jobs."""
    url = f"https://api.github.com/repos/{config.GITHUB_REPO}/actions/workflows/bypass.yml/dispatches"
    
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "Authorization": f"token {config.GITHUB_TOKEN}"
    }
    
    payload = {
        "ref": "main", 
        "inputs": {
            "chat_id": str(chat_id),
            "bot_token": config.BOT_TOKEN,
            "payload_json": payload_json # Contains [{quality, url, msg_id}, ...]
        }
    }
    
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.post(url, json=payload) as response:
            if response.status not in [200, 204]:
                print(f"GitHub Error: {await response.text()}")
            return response.status in [200, 204]