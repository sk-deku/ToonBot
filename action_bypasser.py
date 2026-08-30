import os
import json
import requests
from seleniumbase import SB

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
LINKS_JSON = os.environ.get("LINKS_JSON")
BOT_TOKEN = os.environ.get("BOT_TOKEN")

links_data = json.loads(LINKS_JSON)
TARGET_DOMAIN = "exeygo.com"
DOMAIN_PREFIX = TARGET_DOMAIN.split('.')[0]

def push_ui(tabs_state, is_done=False):
    """Dynamically builds and updates the Telegram message for all 3 qualities."""
    if not links_data: return
    
    anime = links_data[0].get('anime_name', 'Unknown')
    season = links_data[0].get('season', '1')
    episode = int(links_data[0].get('episode', '1'))
    
    msg = f"🎬 **Anime:** {anime}\n**Season:** {season}\n**Episode:** {episode:02d}\n\n"
    
    for t in tabs_state:
        msg += f"📺 **{t['quality']}**\n"
        if t['final_url']:
            msg += f"📥 `{t['final_url']}`\n\n"
        else:
            msg += f"🔄 *{t['status']}*\n\n"
            
    if is_done:
        msg += "🏁 **PROCESS COMPLETED**"
        
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText"
    payload = {
        "chat_id": CHAT_ID, 
        "message_id": MESSAGE_ID, 
        "text": msg, 
        "disable_web_page_preview": True
    }
    requests.post(url, json=payload)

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
        
        # 1. Open all links in background tabs
        for idx, link in enumerate(links_data):
            if idx == 0:
                sb.uc_open_with_reconnect(link["url"], reconnect_time=2)
            else:
                # Open new tab and switch to it
                sb.driver.execute_script(f"window.open('{link['url']}', '_blank');")
                sb.switch_to_window(len(sb.driver.window_handles)-1)
                sb.sleep(1)
                
            tabs_state.append({
                "quality": link["quality"],
                "handle": sb.driver.current_window_handle,
                "status": "Starting...",
                "final_url": None
            })

        # Base handles are the 3 real tabs we care about
        base_handles = [t["handle"] for t in tabs_state]
        
        def destroy_ads(active_handle):
            """Obliterates any tab that isn't one of our 3 main tabs."""
            for h in sb.driver.window_handles:
                if h not in base_handles:
                    try:
                        sb.driver.switch_to.window(h)
                        sb.driver.close()
                    except: pass
            sb.driver.switch_to.window(active_handle)

        # ==========================================
        # STEP 1: Toonworld Redirect (Cycle Tabs)
        # ==========================================
        for t in tabs_state:
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Navigating to Target..."
            push_ui(tabs_state)
            
            try: sb.click('//div[contains(text(), "Manual System")]', timeout=3)
            except: pass
            
            try: sb.click('button:contains("Go to Destination")', timeout=2)
            except: pass
            destroy_ads(t["handle"])
            
        sb.sleep(3) # Let all 3 tabs redirect in the background

        # ==========================================
        # STEP 2: Aggressive Continue (Cycle Tabs)
        # ==========================================
        continue_selector = 'button[data-ref="continue"]'
        
        for t in tabs_state:
            sb.driver.switch_to.window(t["handle"])
            
            # If it didn't reach the target, skip
            if DOMAIN_PREFIX not in sb.get_current_url():
                t["status"] = "❌ Failed to reach Exeygo."
                continue
                
            t["status"] = "Attacking 'Continue' Button..."
            push_ui(tabs_state)
            
            # Aggressive Instant Clicking Loop
            clicked_successfully = False
            for _ in range(6):
                try: sb.click(continue_selector, timeout=1)
                except: 
                    destroy_ads(t["handle"])
                    # try: sb.js_click(continue_selector)
                    # except: pass
                    
                # sb.sleep(0.5)
                # destroy_ads(t["handle"])
                
                # Check if it submitted
                if not sb.is_element_visible(continue_selector):
                    clicked_successfully = True
                    break
                    
            # Fallback: Wait for 'disabled' attribute to leave and try once more
            if not clicked_successfully and sb.is_element_visible(continue_selector):
                try:
                    sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=10)
                    sb.click(continue_selector)
                    sb.sleep(1)
                    destroy_ads(t["handle"])
                except: pass

        # ==========================================
        # STEP 3: Cloudflare Turnstile (Cycle Tabs)
        # ==========================================
        cf_input = 'input[name="cf-turnstile-response"]'
        post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"], button:contains("I am not a robot")'
        
        for t in tabs_state:
            if "❌" in t["status"]: continue
            
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Bypassing Cloudflare..."
            push_ui(tabs_state)
            
            sb.sleep(2)
            if sb.is_element_present(cf_input):
                # Check if token is there
                token = sb.get_attribute(cf_input, "value")
                if not (token and len(token) > 10):
                    sb.sleep(5)
                    for _ in range(5): # Attack CF 3 times per tab
                        try: sb.uc_gui_click_captcha()
                        except: pass
                        sb.sleep(2)
                        destroy_ads(t["handle"])
                        
                        token = sb.get_attribute(cf_input, "value")
                        if token and len(token) > 10: break
                        
                # Click Post CF Button Aggressively
                for _ in range(5):
                    try: sb.click(post_cf_btn, timeout=1)
                    except: 
                        try: sb.js_click(post_cf_btn)
                        except: pass
                    sb.sleep(1)
                    destroy_ads(t["handle"])
                    if not sb.is_element_visible(post_cf_btn): break

        # ==========================================
        # STEP 4: Get Link (Cycle Tabs)
        # ==========================================
        get_link_selector = 'button:contains("Get Link"), a:contains("Get Link"), //a[contains(text(), "Get Link")]'
        
        for t in tabs_state:
            if "❌" in t["status"]: continue
            
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Snatching Final Link..."
            push_ui(tabs_state)
            
            try:
                sb.wait_for_element_visible(get_link_selector, timeout=15)
                
                # Attack Get Link Button
                for _ in range(5):
                    try: sb.click(get_link_selector, timeout=1)
                    except: 
                        try: sb.js_click(get_link_selector)
                        except: pass
                    
                    sb.sleep(1.5)
                    destroy_ads(t["handle"])
                    
                    curr_url = sb.get_current_url()
                    if "http" in curr_url and DOMAIN_PREFIX not in curr_url:
                        t["final_url"] = curr_url
                        t["status"] = "✅ Extracted!"
                        break
                        
                # Fallback if the loop failed but it actually redirected
                if not t["final_url"]:
                    t["final_url"] = sb.get_current_url()
                    t["status"] = "✅ Extracted (Fallback)!"
                    
            except Exception as e:
                t["status"] = "❌ Timeout waiting for Get Link."
                sb.save_screenshot(f"screenshots/fail_{t['quality']}.png")
                
        # Final UI Push (Appends the Checkered Flag)
        push_ui(tabs_state, is_done=True)

if __name__ == "__main__":
    run_multi_tab_bypass()