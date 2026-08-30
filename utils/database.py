from motor.motor_asyncio import AsyncIOMotorClient
import config

if config.MONGO_URI:
    client = AsyncIOMotorClient(config.MONGO_URI)
    db = client.get_database("ToonBot")
    episodes_collection = db.get_collection("episodes")
else:
    episodes_collection = None

async def get_episode(anime: str, season: str, episode: int):
    if not episodes_collection: return None
    return await episodes_collection.find_one({"anime": anime, "season": season, "episode": episode})

async def save_episode(anime: str, season: str, episode: int, qualities_data: dict, channel_msg_link: str = None):
    if not episodes_collection: return
    doc = {
        "anime": anime,
        "season": season,
        "episode": episode,
        "qualities": qualities_data,
        "channel_msg_link": channel_msg_link
    }
    await episodes_collection.update_one(
        {"anime": anime, "season": season, "episode": episode},
        {"$set": doc},
        upsert=True
    )