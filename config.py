import os

# Telegram API Credentials
API_ID = int(os.environ.get("API_ID", "15072022"))
API_HASH = os.environ.get("API_HASH", "16b9f1767df306b369039fee1202970d")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8138605317:AAHm62fVhJHSKsnPQ-JoiaepxDvjRpspzIg")

# Web Server Port for Koyeb Health Checks
PORT = int(os.environ.get("PORT", "8080"))


GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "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")
GITHUB_REPO = os.environ.get("GITHUB_REPO", "sk-deku/ToonBot") # e.g., "JohnDoe/ToonBot"

MONGO_URI = os.environ.get("MONGO_URI", "mongodb+srv://firemovies:skesavan7@cluster0.2gm7ulq.mongodb.net/?retryWrites=true&w=majority&appName=Cluster0") # Your MongoDB Connection String
CHANNEL_ID = int(os.environ.get("CHANNEL_ID", "-1002351367313")) # Ensure it starts with -100 (e.g., -100123456789)