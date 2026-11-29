import motor.motor_asyncio
import config

client = motor.motor_asyncio.AsyncIOMotorClient(config.MONGO_URI) if config.MONGO_URI else None
db = client['ToonBotDB'] if client else None
links_collection = db['bypassed_links'] if db is not None else None
settings_collection = db['user_settings'] if db is not None else None

async def get_cached_episode(anime: str, season: str, episode: int):
    if links_collection is None:
        return {}
    cursor = links_collection.find({"anime": anime, "season": season, "episode": episode})
    docs = await cursor.to_list(length=None)
    return {doc["quality"]: doc for doc in docs}

async def save_bypassed_link(anime: str, season: str, episode: int, quality: str, initial_url: str, final_url: str):
    if links_collection is None:
        return
    await links_collection.update_one(
        {"anime": anime, "season": season, "episode": episode, "quality": quality},
        {"$set": {"initial_url": initial_url, "final_url": final_url}},
        upsert=True
    )

async def save_user_thumb(user_id: int, file_id: str):
    if settings_collection is None:
        return
    await settings_collection.update_one(
        {"user_id": user_id},
        {"$set": {"thumb_file_id": file_id}},
        upsert=True
    )

async def get_user_thumb(user_id: int):
    if settings_collection is None:
        return None
    doc = await settings_collection.find_one({"user_id": user_id})
    return doc.get("thumb_file_id") if doc else None