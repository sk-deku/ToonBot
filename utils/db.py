import motor.motor_asyncio
import config

# Initialize MongoDB
client = motor.motor_asyncio.AsyncIOMotorClient(config.MONGO_URI)
db = client['ToonBotDB']
links_collection = db['bypassed_links']

async def get_cached_episode(anime: str, season: str, episode: int):
    """Fetches all bypassed qualities for a specific episode."""
    cursor = links_collection.find({"anime": anime, "season": season, "episode": episode})
    docs = await cursor.to_list(length=None)
    
    # Return as a dictionary mapped by Quality for easy checking
    return {doc["quality"]: doc for doc in docs}

async def save_bypassed_link(anime: str, season: str, episode: int, quality: str, initial_url: str, final_url: str):
    """Saves or updates a bypassed link in the DB."""
    await links_collection.update_one(
        {"anime": anime, "season": season, "episode": episode, "quality": quality},
        {"$set": {
            "initial_url": initial_url,
            "final_url": final_url
        }},
        upsert=True
    )