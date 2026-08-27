# Caches search results to bypass Telegram's 64-byte callback limit
SEARCH_CACHE = {}
QUERY_CACHE = {}

# Caches user states for conversational bot flows
# Structure: USER_STATE[user_id] = {"step": "...", "data": {...}}
USER_STATE = {}