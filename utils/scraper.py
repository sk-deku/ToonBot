import aiohttp
from bs4 import BeautifulSoup
import uuid
import json
import re
from utils.state import SEARCH_CACHE

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
}

async def search_toonworld(query: str, page: int = 1):
    url = f"https://toonworld4all.me/page/{page}/?s={query.replace(' ', '+')}" if page > 1 else f"https://toonworld4all.me/?s={query.replace(' ', '+')}"

    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.get(url) as response:
            if response.status != 200:
                return [], False
            
            html = await response.text()
            soup = BeautifulSoup(html, "html.parser")
            results = []
            
            for article in soup.find_all("article"):
                title_tag = article.find("h2")
                if not title_tag: continue
                a_tag = title_tag.find("a")
                
                if a_tag and a_tag.get("href"):
                    title = a_tag.text.strip()
                    link = a_tag.get("href")
                    
                    short_id = str(uuid.uuid4())[:8]
                    SEARCH_CACHE[short_id] = {"title": title, "url": link}
                    results.append({"id": short_id, "title": title})

            has_next = bool(soup.find("a", class_="next page-numbers"))
            return results, has_next

async def get_episodes(anime_url: str):
    """Extracts episodes and maps them to their REAL episode number."""
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.get(anime_url) as response:
            soup = BeautifulSoup(await response.text(), "html.parser")
            episodes = {}
            
            for item in soup.find_all("div", class_="mks_accordion_item"):
                heading = item.find("div", class_="mks_accordion_heading")
                title = heading.text.strip() if heading else ""
                
                # Looks for 'E198', 'Ep 198', or 'Episode 198'
                match = re.search(r'(?:E|Ep|Episode)\s*0*(\d+)', title, re.IGNORECASE)
                if match:
                    ep_num = int(match.group(1))
                else:
                    continue # Skip if we can't find a number
                
                btn = item.find("a", class_="mks_button")
                if btn and btn.get("href"):
                    episodes[ep_num] = {
                        "title": title,
                        "url": btn.get("href")
                    }
            return episodes

async def get_direct_links(episode_url: str):
    """Parses the React __PROPS__ JSON to extract specific qualities and hosts."""
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.get(episode_url) as response:
            html = await response.text()
            
            # Find the JSON data embedded in the page
            match = re.search(r'window\.__PROPS__\s*=\s*(\{.*?\});', html)
            if not match:
                return []
                
            data = json.loads(match.group(1))
            encodes = data.get("data", {}).get("data", {}).get("encodes", [])
            
            selected_links = []
            
            # Helper to find the first matching quality
            def get_encode(codec_list):
                for c in codec_list:
                    for enc in encodes:
                        if enc.get("readable", {}).get("codec") == c:
                            return enc
                return None
                
            # Requested order logic
            targets = [
                get_encode(["480p x264"]),
                get_encode(["720p HEVC 10bit", "720p x264"]),
                get_encode(["1080p HEVC 10bit", "1080p x264"])
            ]
            
            for enc in targets:
                if not enc: continue
                
                quality_name = enc.get("readable", {}).get("codec")
                files = enc.get("files", [])
                
                # Priority: HubCloud -> Filepress
                target_file = next((f for f in files if f.get("host") == "HubCloud"), None)
                if not target_file:
                    target_file = next((f for f in files if f.get("host") == "Filepress"), None)
                
                if target_file:
                    selected_links.append({
                        "quality": quality_name,
                        "host": target_file.get("host"),
                        "url": "https://archive.toonworld4all.me" + target_file.get("link")
                    })
                    
            return selected_links