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
        "ref": "Master", # Change to "master" if your github branch is named master
        "inputs": {
            "chat_id": str(chat_id),
            "message_id": str(message_id),
            "links_json": json.dumps(missing_links),
            "cached_json": json.dumps(cached_links),
            "bot_token": config.BOT_TOKEN,
            "mongo_uri": config.MONGO_URI or "",
            "log_channel": config.LOG_CHANNEL or ""
        }
    }
    
    print(f"📡 Sending API Request to GitHub: {url}")
    
    try:
        async with aiohttp.ClientSession(headers=headers) as session:
            async with session.post(url, json=payload) as response:
                if response.status in [200, 204]:
                    print(f"✅ GitHub Action Triggered Successfully! (Status: {response.status})")
                    return True
                else:
                    error_text = await response.text()
                    print(f"❌ GitHub API Error [{response.status}]: {error_text}")
                    return False
    except Exception as e:
        print(f"❌ Python Request Error: {str(e)}")
        return False