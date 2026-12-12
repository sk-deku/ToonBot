import os

# Telegram API Credentials
API_ID = int(os.environ.get("API_ID", ""))
API_HASH = os.environ.get("API_HASH", "")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")

# Web Server Port for Koyeb Health Checks
PORT = int(os.environ.get("PORT", "8080"))

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GITHUB_REPO = os.environ.get("GITHUB_REPO", "") # e.g., "JohnDoe/ToonBot"

MONGO_URI = os.environ.get("MONGO_URI", "") # Your MongoDB Connection String
LOG_CHANNEL = os.environ.get("LOG_CHANNEL", "-") # e.g., "-100123456789"
FILE_STORE_CHANNEL = os.environ.get("FILE_STORE_CHANNEL", "")