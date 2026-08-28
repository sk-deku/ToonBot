import aiohttp
import json
import config

async def trigger_bypass_action(chat_id: int, anime_name: str, season: str, episode: int, links: list):
    """Triggers the GitHub Action workflow to bypass links."""
    
    url = f"https://api.github.com/repos/{config.GITHUB_REPO}/actions/workflows/bypass.yml/dispatches"
    
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "Authorization": f"token {config.GITHUB_TOKEN}"
    }
    
    # We pass the BOT_TOKEN so GitHub can reply to the user directly!
    payload = {
        "ref": "main", # Or your default branch name
        "inputs": {
            "chat_id": str(chat_id),
            "anime_name": anime_name,
            "season": str(season),
            "episode": str(episode),
            "links_json": json.dumps(links),
            "bot_token": config.BOT_TOKEN 
        }
    }
    
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.post(url, json=payload) as response:
            if response.status in [200, 204]:
                return True
            else:
                print(f"GitHub API Error: {await response.text()}")
                return False