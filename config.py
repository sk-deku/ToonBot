import os

# Telegram API Credentials
API_ID = int(os.environ.get("API_ID", "15072022"))
API_HASH = os.environ.get("API_HASH", "16b9f1767df306b369039fee1202970d")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8138605317:AAHm62fVhJHSKsnPQ-JoiaepxDvjRpspzIg")

# Web Server Port for Koyeb Health Checks
PORT = int(os.environ.get("PORT", "8080"))

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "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")
GITHUB_REPO = os.environ.get("GITHUB_REPO", "sk-deku/ToonBot") # e.g., "JohnDoe/ToonBot"

MONGO_URI = os.environ.get("MONGO_URI", "mongodb+srv://sivakumaramutha05:Skesavan7@cluster0.dqvefw3.mongodb.net/?appName=Cluster0") # Your MongoDB Connection String
LOG_CHANNEL = os.environ.get("LOG_CHANNEL", "-1002534246826") # e.g., "-100123456789"
FILE_STORE_CHANNEL = os.environ.get("FILE_STORE_CHANNEL", "-1002183653862")