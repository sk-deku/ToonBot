import aiohttp
import json
import config

async def trigger_bypass_action(chat_id: int, message_id: int, links: list):
    """Triggers 1 GitHub Action Job per EPISODE."""
    url = f"https://api.github.com/repos/{config.GITHUB_REPO}/actions/workflows/bypass.yml/dispatches"
    
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "Authorization": f"token {config.GITHUB_TOKEN}"
    }
    
    # ⚠️ IMPORTANT: If your GitHub repo uses 'master' instead of 'main', change this!
    payload = {
        "ref": "Master", 
        "inputs": {
            "chat_id": str(chat_id),
            "message_id": str(message_id),
            "links_json": json.dumps(links),
            "bot_token": config.BOT_TOKEN 
        }
    }
    
    print(f"📡 Sending API Request to GitHub: {url}")
    
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.post(url, json=payload) as response:
            if response.status in [200, 204]:
                print(f"✅ GitHub Action Triggered Successfully! (Status: {response.status})")
                return True
            else:
                error_text = await response.text()
                print(f"❌ GitHub API Error [{response.status}]: {error_text}")
                return False