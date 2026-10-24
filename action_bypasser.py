import os
import json
import requests
import traceback
from pymongo import MongoClient
from seleniumbase import SB

print("🚀 Starting Bypasser Script...")

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
LINKS_JSON = os.environ.get("LINKS_JSON", "[]")
CACHED_JSON = os.environ.get("CACHED_JSON", "[]")
BOT_TOKEN = os.environ.get("BOT_TOKEN")
MONGO_URI = os.environ.get("MONGO_URI")
LOG_CHANNEL = os.environ.get("LOG_CHANNEL")

links_data = json.loads(LINKS_JSON) if LINKS_JSON else []
cached_data = json.loads(CACHED_JSON) if CACHED_JSON else []

TARGET_DOMAIN = "exeygo.com"
DOMAIN_PREFIX = TARGET_DOMAIN.split('.')[0]

db_client = MongoClient(MONGO_URI)
links_collection = db_client['ToonBotDB']['bypassed_links']

def push_ui(tabs_state, is_done=False, fatal_error=None):
    if not links_data and not cached_data: return
    
    ref_data = links_data[0] if links_data else cached_data[0]
    anime = ref_data.get('anime_name', 'Unknown')
    season = ref_data.get('season', '1')
    episode = int(ref_data.get('episode', '1'))
    
    msg = f"🎬 <b>{anime}</b>\n┈┈┈┈┈┈┈┈┈\n📺 Season {season} • Episode {episode:02d}\n\n"
    
    # 1. Print Already Cached Links
    for c in cached_data:
        msg += f"🎞 <b>{c['quality']}</b>\n"
        msg += f"└ 🔗 <a href='{c['initial_url']}'>Source</a>\n"
        msg += f"└ 📥 Bypassed - <code>{c['final_url']}</code>\n\n"
    
    # 2. Print Actively Bypassing Links
    for t in tabs_state:
        msg += f"🎞 <b>{t['quality']}</b>\n"
        msg += f"└ 🔗 <a href='{t['url']}'>Source</a>\n"
        if t['final_url']:
            msg += f"└ 📥 Bypassed - <code>{t['final_url']}</code>\n\n"
        else:
            msg += f"└ 🔄 <i>{t['status']}</i>\n\n"
            
    msg += "━━━━━━━━━━━━━━\n"

    if fatal_error:
        msg += f"❌ <b>FATAL ERROR:</b>\n`{fatal_error}`\n\n"

    if is_done:
        msg += "🏁 <b>PROCESS COMPLETED</b>"
        
    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText", 
            json={"chat_id": CHAT_ID, "message_id": MESSAGE_ID, "text": msg, "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=10
        )
    except: pass
    
    if is_done and not fatal_error:
        for t in tabs_state:
            if t.get('final_url'):
                links_collection.update_one(
                    {"anime": anime, "season": season, "episode": episode, "quality": t['quality']},
                    {"$set": {"initial_url": t['url'], "final_url": t['final_url']}},
                    upsert=True
                )
                
        if LOG_CHANNEL and LOG_CHANNEL.strip():
            try:
                requests.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", 
                    json={"chat_id": LOG_CHANNEL, "text": msg, "parse_mode": "HTML", "disable_web_page_preview": True},
                    timeout=10
                )
            except: pass


def run_multi_tab_bypass():
    custom_args = (
        "--disable-dev-shm-usage "
        "--disable-blink-features=AutomationControlled "
        "--disable-webrtc-hw-encoding "
        "--disable-webrtc-hw-decoding "
        "--disable-extensions"
    )

    # 🛑 EAGER LOAD: Stops waiting for ads to finish loading
    with SB(uc=True, headless=False, page_load_strategy="eager", proxy="socks5://127.0.0.1:40000", chromium_arg=custom_args) as sb:
        
        # 🛑 TIMEOUTS: Kills deadlocked network requests after 15 seconds
        sb.driver.set_page_load_timeout(15)
        
        sb.maximize_window()
        sb.execute_cdp_cmd("Emulation.setTimezoneOverride", {"timezoneId": "America/New_York"})
        sb.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
            "source": """
                Object.defineProperty(window, '__vhitBlocked', {get: () => 0, set: () => {}});
                Object.defineProperty(window, 'adblock_allowed', {get: () => true, set: () => {}});
            """
        })
        
        tabs_state = []
        for idx, link in enumerate(links_data):
            try:
                if idx == 0:
                    sb.uc_open_with_reconnect(link["url"], reconnect_time=3)
                else:
                    sb.driver.execute_script(f"window.open('{link['url']}', '_blank');")
                    sb.switch_to_window(len(sb.driver.window_handles)-1)
                    sb.sleep(1)
            except Exception as e:
                print(f"Warning: Timeout opening {link['quality']}")
                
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
        # STEP 1: Toonworld Redirect 
        # ==========================================
        for t in tabs_state:
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Navigating to Redirector..."
            push_ui(tabs_state)
            
            for _ in range(5):
                try: sb.click('//div[contains(text(), "Manual System")]', timeout=2)
                except: pass
                
                try: sb.click('button:contains("Go to Destination")', timeout=2)
                except: pass
                
                if DOMAIN_PREFIX in sb.get_current_url():
                    t["status"] = f"✅ Reached {TARGET_DOMAIN}"
                    break
                else:
                    # Non-blocking JS redirect so it doesn't freeze!
                    sb.execute_script(f"window.location.href = '{t['url']}';")
                    sb.sleep(2)
            
            if DOMAIN_PREFIX not in sb.get_current_url():
                t["failed"] = True
                t["status"] = "❌ Failed at Step 1"
                sb.save_screenshot(f"screenshots/fail_step1_{t['quality']}.png")

        push_ui(tabs_state)

        # ==========================================
        # STEP 2: Continue Button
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
                    break 
                
                try: sb.execute_script(f'document.querySelector("{continue_selector}").removeAttribute("disabled");')
                except: pass

                try: sb.click(continue_selector, timeout=1)
                except: 
                    try: sb.js_click(continue_selector)
                    except: pass
                
                sb.sleep(1)
                if destroy_ads(t["handle"]): continue 
                
                if not sb.is_element_visible(continue_selector):
                    t["status"] = "✅ Continue Clicked!"
                    break

        push_ui(tabs_state)

        # ==========================================
        # STEP 3: Cloudflare Widget
        # ==========================================
        sb.sleep(3) 
        cf_input = 'input[name="cf-turnstile-response"]'
        
        for t in tabs_state:
            if t["failed"]: continue
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Checking Cloudflare..."
            push_ui(tabs_state)
            
            if sb.is_element_present(cf_input):
                token = sb.get_attribute(cf_input, "value")
                if not (token and len(token) > 10):
                    for _ in range(4):
                        try: sb.uc_gui_click_captcha()
                        except: pass
                        sb.sleep(2)
                        
                        if destroy_ads(t["handle"]): continue 
                            
                        token = sb.get_attribute(cf_input, "value")
                        if token and len(token) > 10: break

            t["status"] = "✅ Cloudflare Passed!"
        push_ui(tabs_state)

        # ==========================================
        # STEP 4: Post-CF Submit
        # ==========================================
        post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"], button:contains("I am not a robot")'
        
        for t in tabs_state:
            if t["failed"]: continue
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Submitting Captcha..."
            push_ui(tabs_state)
            
            if sb.is_element_present(cf_input):
                token = sb.get_attribute(cf_input, "value")
                if token and len(token) > 10:
                    for _ in range(6):
                        if not sb.is_element_visible(post_cf_btn):
                            t["status"] = "✅ Form Submitted!"
                            break
                            
                        try: sb.click(post_cf_btn, timeout=1)
                        except: 
                            try: sb.js_click(post_cf_btn)
                            except: pass
                        
                        sb.sleep(1)
                        if destroy_ads(t["handle"]): continue
                            
                        if not sb.is_element_visible(post_cf_btn):
                            t["status"] = "✅ Form Submitted!"
                            break
                else:
                    t["status"] = "❌ CF Token missing."
                    t["failed"] = True
                    sb.save_screenshot(f"screenshots/cf_failed_{t['quality']}.png")

        push_ui(tabs_state)

        # ==========================================
        # STEP 5: Get Link
        # ==========================================
        get_link_selectors = [
            'a.get-link',                             
            'button#get-link',                        
            'form[action*="/go/"] button',            
            'a[href*="/go/"]',                        
            'button:contains("Get Link")',            
            '//a[contains(text(), "Get Link")]'       
        ]
        
        for t in tabs_state:
            if not t["failed"]: t["status"] = "⏳ Waiting 10s for Countdown..."
        push_ui(tabs_state)
        sb.sleep(10)
        
        def attempt_get_link():
            for t in tabs_state:
                if t["failed"] or t["final_url"]: continue
                
                sb.driver.switch_to.window(t["handle"])
                t["status"] = "Clicking Get Link..."
                push_ui(tabs_state)
                
                for _ in range(3):
                    for selector in get_link_selectors:
                        try:
                            if sb.is_element_visible(selector):
                                sb.click(selector, timeout=1)
                                break 
                        except: pass
                    
                    sb.sleep(1.5) 
                    destroy_ads(t["handle"])
                    
                    current_url = sb.get_current_url()
                    if DOMAIN_PREFIX not in current_url and "http" in current_url:
                        t["final_url"] = current_url
                        t["status"] = "✅ Extracted!"
                        break

        attempt_get_link()
        
        if any(not t["final_url"] and not t["failed"] for t in tabs_state):
            sb.sleep(5)
            attempt_get_link()
            
        if any(not t["final_url"] and not t["failed"] for t in tabs_state):
            sb.sleep(5)
            attempt_get_link()
            
        for t in tabs_state:
            if not t["failed"] and not t["final_url"]:
                sb.driver.switch_to.window(t["handle"])
                t["status"] = "❌ Get Link Timeout"
                t["failed"] = True
                sb.save_screenshot(f"screenshots/get_link_failed_{t['quality']}.png")

        push_ui(tabs_state, is_done=True)


if __name__ == "__main__":
    if links_data:
        try:
            run_multi_tab_bypass()
        except Exception as e:
            # 🛑 MASTER ERROR CATCHER: Sends catastrophic failures to Telegram
            error_trace = traceback.format_exc()
            print(f"FATAL ERROR:\n{error_trace}")
            
            # Save crash screenshot
            try:
                import pyscreenshot
                img = pyscreenshot.grab()
                img.save("screenshots/fatal_crash.png")
            except: pass
            
            # We don't have tabs_state locally here, so just send a blank one with the error
            push_ui([], is_done=True, fatal_error=str(e))
    else:
        push_ui([], is_done=True)