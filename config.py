import os

# Telegram API Credentials
API_ID = int(os.environ.get("API_ID", "15072022"))
API_HASH = os.environ.get("API_HASH", "16b9f1767df306b369039fee1202970d")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8155999912:AAFW1O8iTvxo20KlJ60wkhg0tZwsgzy4sRo")

# Web Server Port for Koyeb Health Checks
PORT = int(os.environ.get("PORT", "8080"))
