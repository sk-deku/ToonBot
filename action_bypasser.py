import os
import json
import requests
from seleniumbase import SB
from pymongo import MongoClient

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
LINKS_JSON = os.environ.get("LINKS_JSON")
CACHED_JSON = os.environ.get("CACHED_JSON", "[]")
BOT_TOKEN = os.environ.get("BOT_TOKEN")
MONGO_URI = os.environ.get("MONGO_URI")
LOG_CHANNEL = os.environ.get("LOG_CHANNEL")

links_data = json.loads(LINKS_JSON)
cached_data = json.loads(CACHED_JSON)
TARGET_DOMAIN = "exeygo.com"
DOMAIN_PREFIX = TARGET_DOMAIN.split('.')[0]

db_client = MongoClient(MONGO_URI)
links_collection = db_client['ToonBotDB']['bypassed_links']

def push_ui(tabs_state, is_done=False):
    """Updates Telegram with live progress and handles DB saving/Channel posting when done."""
    anime = links_data[0].get('anime_name', 'Unknown')
    season = links_data[0].get('season', '1')
    episode = int(links_data[0].get('episode', '1'))
    
    msg = f"🎬 **Anime:** {anime}\n**Season:** {season}\n**Episode:** {episode:02d}\n\n"
    
    # 1. Print Already Cached Links
    for c in cached_data:
        msg += f"📺 **{c['quality']}**\n🔗 `Source:` `{c['initial_url']}`\n📥 `Bypassed:` `{c['final_url']}`\n\n"
    
    # 2. Print Actively Bypassing Links
    for t in tabs_state:
        msg += f"📺 **{t['quality']}**\n"
        msg += f"🔗 `Source:` `{t['url']}`\n"
        if t['final_url']:
            msg += f"📥 `Bypassed:` `{t['final_url']}`\n\n"
        else:
            msg += f"🔄 *{t['status']}*\n\n"
            
    if is_done:
        msg += "🏁 **PROCESS COMPLETED**"
        
    # Send to User
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText"
    payload = {"chat_id": CHAT_ID, "message_id": MESSAGE_ID, "text": msg, "disable_web_page_preview": True}
    requests.post(url, json=payload)
    
    # If process is completely finished, save to DB and send to Channel
    if is_done:
        # Save newly bypassed links to DB
        for t in tabs_state:
            if t['final_url']:
                links_collection.update_one(
                    {"anime": anime, "season": season, "episode": episode, "quality": t['quality']},
                    {"$set": {"initial_url": t['url'], "final_url": t['final_url']}},
                    upsert=True
                )
                
        # Send exact same message to Log Channel
        if LOG_CHANNEL and LOG_CHANNEL.strip():
            url_channel = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
            payload_channel = {"chat_id": LOG_CHANNEL, "text": msg, "disable_web_page_preview": True}
            requests.post(url_channel, json=payload_channel)

def run_multi_tab_bypass():
    custom_args = (
        "--disable-dev-shm-usage "
        "--disable-blink-features=AutomationControlled "
        "--disable-webrtc-hw-encoding "
        "--disable-webrtc-hw-decoding"
    )

    with SB(uc=True, headless=False, page_load_strategy="normal", proxy="socks5://127.0.0.1:40000", chromium_arg=custom_args) as sb:
        sb.maximize_window()
        sb.execute_cdp_cmd("Emulation.setTimezoneOverride", {"timezoneId": "America/New_York"})
        
        tabs_state = []
        
        # Open 3 Base Tabs
        for idx, link in enumerate(links_data):
            if idx == 0:
                sb.uc_open_with_reconnect(link["url"], reconnect_time=2)
            else:
                sb.driver.execute_script("window.open('');")
                sb.switch_to_window(len(sb.driver.window_handles)-1)
                sb.uc_open_with_reconnect(link["url"], reconnect_time=2)
                
            tabs_state.append({
                "quality": link["quality"],
                "url": link["url"],
                "handle": sb.driver.current_window_handle,
                "status": "Starting...",
                "final_url": None,
                "failed": False
            })

        base_handles = [t["handle"] for t in tabs_state]
        
        def destroy_ads(active_handle):
            """Instantly destroys any tab that isn't one of our 3 base tabs."""
            ad_closed = False
            for h in sb.driver.window_handles:
                if h not in base_handles:
                    try:
                        sb.driver.switch_to.window(h)
                        sb.driver.close()
                        ad_closed = True
                    except: pass
            sb.driver.switch_to.window(active_handle)
            return ad_closed

        # ==========================================
        # STEP 1: Toonworld Redirect (No Ads)
        # ==========================================
        for t in tabs_state:
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Navigating to Redirector..."
            push_ui(tabs_state)
            
            for attempt in range(5):
                try: sb.click('//div[contains(text(), "Manual System")]', timeout=2)
                except: pass
                
                try: sb.click('button:contains("Go to Destination")', timeout=2)
                except: pass
                
                # Check if it reached Exeygo
                if DOMAIN_PREFIX in sb.get_current_url():
                    t["status"] = f"✅ Reached {TARGET_DOMAIN}"
                    break
                else:
                    sb.uc_open_with_reconnect(t["url"], reconnect_time=2)
            
            if DOMAIN_PREFIX not in sb.get_current_url():
                t["failed"] = True
                t["status"] = "❌ Failed at Step 1"

        push_ui(tabs_state)

        # ==========================================
        # STEP 2: Continue Button (AJAX - Same Page)
        # ==========================================
        continue_selector = 'button[data-ref="continue"]'
        
        for t in tabs_state:
            if t["failed"]: continue
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Clicking 'Continue'..."
            push_ui(tabs_state)
            
            try: sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=10)
            except: pass
            
            for _ in range(6):
                if not sb.is_element_visible(continue_selector):
                    t["status"] = "✅ Continue Clicked!"
                    break # Button disappeared, success!
                    
                try: sb.click(continue_selector, timeout=1)
                except: pass
                
                sb.sleep(0.5)
                # If an ad spawned, destroy it and repeat loop
                if destroy_ads(t["handle"]):
                    continue 
                
                # If button disappeared after checking ads, success!
                if not sb.is_element_visible(continue_selector):
                    t["status"] = "✅ Continue Clicked!"
                    break

        push_ui(tabs_state)

        # ==========================================
        # STEP 3: Cloudflare Widget (AJAX - Same Page)
        # ==========================================
        # Global safety wait before CF starts
        sb.sleep(3) 
        cf_input = 'input[name="cf-turnstile-response"]'
        
        for t in tabs_state:
            if t["failed"]: continue
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Checking Cloudflare..."
            push_ui(tabs_state)
            
            if sb.is_element_present(cf_input):
                token = sb.get_attribute(cf_input, "value")
                # If token is NOT generated yet
                if not (token and len(token) > 10):
                    for _ in range(4):
                        try: sb.uc_gui_click_captcha()
                        except: pass
                        sb.sleep(1)
                        if destroy_ads(t["handle"]):
                            continue # Ad blocked the click, retry!
                            
                        # Check token after click
                        token = sb.get_attribute(cf_input, "value")
                        if token and len(token) > 10:
                            break

            t["status"] = "✅ Cloudflare Passed!"
        push_ui(tabs_state)

        # ==========================================
        # STEP 4: Post-CF Submit (AJAX - Same Page)
        # ==========================================
        post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"], button:contains("I am not a robot")'
        
        for t in tabs_state:
            if t["failed"]: continue
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Submitting Captcha..."
            push_ui(tabs_state)
            
            # Verify token exists before clicking
            if sb.is_element_present(cf_input):
                token = sb.get_attribute(cf_input, "value")
                if token and len(token) > 10:
                    for _ in range(6):
                        if not sb.is_element_visible(post_cf_btn):
                            t["status"] = "✅ Form Submitted!"
                            break
                            
                        try: sb.click(post_cf_btn, timeout=1)
                        except: pass
                        
                        sb.sleep(0.5)
                        if destroy_ads(t["handle"]):
                            continue
                            
                        if not sb.is_element_visible(post_cf_btn):
                            t["status"] = "✅ Form Submitted!"
                            break
                else:
                    t["status"] = "❌ CF Token missing."
                    t["failed"] = True
                    sb.save_screenshot(f"screenshots/cf_failed_{t['quality']}.png")

        push_ui(tabs_state)

        # ==========================================
        # STEP 5: Get Link (URL Changes to Destination)
        # ==========================================
        # 🌟 Prioritized list of robust selectors for the "Get Link" button
        get_link_selectors = [
            'a.get-link',                             # Standard class
            'button#get-link',                        # Standard ID
            'form[action*="/go/"] button',            # Inside the final redirect form
            'a[href*="/go/"]',                        # Direct anchor link to destination
            'button:contains("Get Link")',            # Text fallback
            '//a[contains(text(), "Get Link")]'       # XPath text fallback
        ]
        
        # 🌟 Global Wait 10 seconds for ALL tabs countdowns to finish!
        for t in tabs_state:
            if not t["failed"]: t["status"] = "⏳ Waiting 10s for Countdown..."
        push_ui(tabs_state)
        sb.sleep(10)
        
        def attempt_get_link():
            """Loops through all active tabs and tries to click Get Link"""
            for t in tabs_state:
                if t["failed"] or t["final_url"]: continue
                
                sb.driver.switch_to.window(t["handle"])
                t["status"] = "Clicking Get Link..."
                push_ui(tabs_state)
                
                for _ in range(3):
                    # Iterate through the robust selectors until one clicks
                    for selector in get_link_selectors:
                        try:
                            if sb.is_element_visible(selector):
                                sb.click(selector, timeout=1)
                                break # Stop trying other selectors if one worked
                        except: pass
                    
                    sb.sleep(1.5) # Give the redirect network request time to process
                    destroy_ads(t["handle"])
                    
                    # 🎯 SUCCESS CHECK: The URL finally changed away from Exeygo!
                    current_url = sb.get_current_url()
                    if DOMAIN_PREFIX not in current_url and "http" in current_url:
                        t["final_url"] = current_url
                        t["status"] = "✅ Extracted!"
                        break

        # Attempt 1
        attempt_get_link()
        
        # Fallback Loop 1 (Wait 5s, retry failed)
        if any(not t["final_url"] and not t["failed"] for t in tabs_state):
            sb.sleep(5)
            attempt_get_link()
            
        # Fallback Loop 2 (Wait 5s, retry failed)
        if any(not t["final_url"] and not t["failed"] for t in tabs_state):
            sb.sleep(5)
            attempt_get_link()
            
        # Final Verification & Screenshotting
        for t in tabs_state:
            if not t["failed"] and not t["final_url"]:
                sb.driver.switch_to.window(t["handle"])
                t["status"] = "❌ Get Link Timeout"
                t["failed"] = True
                sb.save_screenshot(f"screenshots/get_link_failed_{t['quality']}.png")

        # Push Final State
        push_ui(tabs_state, is_done=True)

if __name__ == "__main__":
    run_multi_tab_bypass()