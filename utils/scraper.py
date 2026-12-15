import aiohttp
from bs4 import BeautifulSoup
import uuid
import json
import re
from utils.state import SEARCH_CACHE

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
}
host_priority = ["hubcloud", "mega", "gdflix", "filepress"]
async def search_toonworld(query: str, page: int = 1):
    url = f"https://toonworld4all.me/page/{page}/?s={query.replace(' ', '+')}" if page > 1 else f"https://toonworld4all.me/?s={query.replace(' ', '+')}"
    
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.get(url) as response:
            if response.status != 200: return [], False
            
            soup = BeautifulSoup(await response.text(), "html.parser")
            results = []
            
            for article in soup.find_all("article"):
                title_tag = article.find("h2")
                if not title_tag: continue
                a_tag = title_tag.find("a")
                
                if a_tag and a_tag.get("href"):
                    title = a_tag.text.strip()
                    short_id = str(uuid.uuid4())[:8]
                    SEARCH_CACHE[short_id] = {"title": title, "url": a_tag.get("href")}
                    results.append({"id": short_id, "title": title})
                    
            has_next = bool(soup.find("a", class_="next page-numbers"))
            return results, has_next

async def get_episodes(anime_url: str):
    """Extracts episodes and maps them to their REAL episode number flawlessly."""
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.get(anime_url) as response:
            soup = BeautifulSoup(await response.text(), "html.parser")
            episodes = {}
            fallback_counter = 1
            
            for item in soup.find_all("div", class_="mks_accordion_item"):
                heading = item.find("div", class_="mks_accordion_heading")
                title = heading.text.strip() if heading else f"Episode {fallback_counter}"
                
                btn = item.find("a", class_="mks_button")
                if not btn or not btn.get("href"):
                    continue 
                
                # Regex looks for 'E198', 'Ep 198', or 'Episode 198'
                match = re.search(r'(?:E|Ep|Episode)\s*0*(\d+)', title, re.IGNORECASE)
                
                # If found, use that number. If not, use our fallback sequential counter!
                ep_num = int(match.group(1)) if match else fallback_counter
                
                episodes[ep_num] = {
                    "title": title,
                    "url": btn.get("href")
                }
                fallback_counter += 1
                
            return episodes

async def get_direct_links(episode_url: str):
    """Parses JSON cleanly to grab requested qualities and HubCloud -> Filepress -> GDFlix hosts."""
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.get(episode_url) as response:
            html = await response.text()
            
            match = re.search(r'window\.__PROPS__\s*=\s*(\{.*?\});', html)
            if not match:
                return []
                
            data = json.loads(match.group(1))
            encodes = data.get("data", {}).get("data", {}).get("encodes", [])
            selected_links = []
            
            def get_encode(codec_list):
                for c in codec_list:
                    for enc in encodes:
                        if enc.get("readable", {}).get("codec") == c: 
                            return enc
                return None
                
            targets = [
                get_encode(["480p x264"]),
                get_encode(["720p HEVC 10bit", "720p x264"]),
                get_encode(["1080p HEVC 10bit", "1080p x264"])
            ]

            host_priority = ["hubcloud", "mega", "gdflix", "appdrive"] 
            
            for enc in targets:
                if not enc:
                    continue
                
                quality_name = enc.get("readable", {}).get("codec")
                files = enc.get("files", [])
                
                # Priority mapping: HubCloud -> Filepress -> GDFlix
                target_file = None
                for preferred in host_priority:
                    target_file = next(
                        (
                            f for f in files
                            if preferred in (f.get("host") or "").lower()
                            or preferred in (f.get("short") or "").lower()
                        ),
                        None
                    )
                    if target_file:
                        break
                
                if target_file and target_file.get("link"):
                    raw_link = target_file.get("link")
                    full_url = raw_link if raw_link.startswith("http") else f"https://archive.toonworld4all.me{raw_link}"
                    selected_links.append({
                        "quality": quality_name,
                        "url": full_url
                    })
                    
            return selected_links