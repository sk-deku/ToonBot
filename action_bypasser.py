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
    """Dynamically builds and updates the Telegram message."""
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
        base_handles = []
        
        # ==========================================
        # CYCLE 0: Open Tabs
        # ==========================================
        for idx, link in enumerate(links_data):
            if idx == 0:
                sb.uc_open_with_reconnect(link["url"], reconnect_time=3)
            else:
                sb.driver.execute_script(f"window.open('{link['url']}', '_blank');")
                sb.switch_to_window(idx)
                sb.sleep(1)
                
            handle = sb.driver.current_window_handle
            base_handles.append(handle)
            tabs_state.append({
                "quality": link["quality"],
                "handle": handle,
                "status": "Starting...",
                "final_url": None
            })

        def destroy_ads(active_handle):
            """Instantly kills any tab that isn't one of our 3 original tabs."""
            handles = sb.driver.window_handles
            if len(handles) > len(base_handles):
                print("🚫 Ad detected! Closing popups...")
                for h in handles:
                    if h not in base_handles:
                        try:
                            sb.driver.switch_to.window(h)
                            sb.driver.close()
                        except: pass
                sb.driver.switch_to.window(active_handle)

        def ad_safe_click(selector, max_tries=6):
            """
            Clicks an element. If a new tab opens (ad), it closes it and retries.
            If no new tab opens, it assumes the click successfully hit the button.
            """
            for _ in range(max_tries):
                try: 
                    sb.wait_for_element_visible(selector, timeout=3)
                    sb.click(selector)
                except: 
                    try: sb.js_click(selector)
                    except: pass
                
                sb.sleep(0.5)
                
                if len(sb.driver.window_handles) > len(base_handles):
                    destroy_ads(sb.driver.current_window_handle)
                    # Ad was clicked. Loop restarts to try clicking the real button again!
                    continue
                else:
                    # No ad popped up! Click registered.
                    break

        # ==========================================
        # CYCLE 1: Toonworld Redirect
        # ==========================================
        for t in tabs_state:
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Clicking Go to Destination..."
            push_ui(tabs_state)
            
            ad_safe_click('//div[contains(text(), "Manual System")]', max_tries=3)
            ad_safe_click('button:contains("Go to Destination")', max_tries=5)

        print("⏳ Waiting for all tabs to redirect to Exeygo...")
        sb.sleep(5) 

        # ==========================================
        # CYCLE 2: First "Continue" Button
        # ==========================================
        for t in tabs_state:
            sb.driver.switch_to.window(t["handle"])
            
            if DOMAIN_PREFIX not in sb.get_current_url():
                t["status"] = "❌ Failed to reach Exeygo."
                continue
                
            t["status"] = "Clicking Continue..."
            push_ui(tabs_state)
            
            try: sb.wait_for_attribute_not_present('button[data-ref="continue"]', 'disabled', timeout=10)
            except: pass
            
            ad_safe_click('button[data-ref="continue"]')

        # ==========================================
        # CYCLE 3: Cloudflare Turnstile Checkbox
        # ==========================================
        print("⏳ Waiting 3 seconds for Cloudflare to load safely across all tabs...")
        sb.sleep(3)
        
        cf_input = 'input[name="cf-turnstile-response"]'
        
        for t in tabs_state:
            if "❌" in t["status"]: continue
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Checking Cloudflare..."
            push_ui(tabs_state)
            
            if sb.is_element_present(cf_input):
                token = sb.get_attribute(cf_input, "value")
                if not (token and len(token) > 10):
                    print("🪄 Clicking CF Checkbox...")
                    try: sb.uc_gui_click_captcha()
                    except: pass
                    sb.sleep(1)
                    destroy_ads(t["handle"])

        # ==========================================
        # CYCLE 4: Post-CF Submit Button
        # ==========================================
        post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"], button:contains("I am not a robot")'
        
        for t in tabs_state:
            if "❌" in t["status"]: continue
            sb.driver.switch_to.window(t["handle"])
            t["status"] = "Submitting CF Verification..."
            push_ui(tabs_state)
            
            # Ensure token generated before clicking submit
            try: sb.wait_for_element_present(f'{cf_input}[value]', timeout=15)
            except: pass 
            
            ad_safe_click(post_cf_btn)

        # ==========================================
        # CYCLE 5: Get Link & Retry Loop
        # ==========================================
        print("⏳ Global Wait: 10 seconds for 'Get Link' countdown...")
        t["status"] = "Waiting 10s for Final Link..."
        push_ui(tabs_state)
        sb.sleep(10)
        
        get_link_selector = 'a:contains("Get Link"), button:contains("Get Link"), //a[contains(text(), "Get Link")]'
        
        # 3 Retry Attempts, with 5 seconds wait between retries
        for attempt in range(3):
            failed_tabs = [t for t in tabs_state if not t["final_url"] and "❌" not in t["status"]]
            
            if not failed_tabs:
                break # All tabs succeeded!
                
            if attempt > 0:
                print(f"⏳ Waiting 5 seconds before Retry Attempt {attempt + 1}...")
                sb.sleep(5)
                
            for t in failed_tabs:
                sb.driver.switch_to.window(t["handle"])
                t["status"] = f"Extracting Link (Try {attempt + 1}/3)..."
                push_ui(tabs_state)
                
                ad_safe_click(get_link_selector)
                sb.sleep(2) # Give the browser a second to process the redirect
                
                curr_url = sb.get_current_url()
                if DOMAIN_PREFIX not in curr_url and "http" in curr_url:
                    t["final_url"] = curr_url
                    t["status"] = "✅ Extracted!"
                else:
                    t["status"] = "⚠️ Still on shortener. Retrying..."

        # ==========================================
        # FINISH: Screenshots for Failed Tabs
        # ==========================================
        for t in tabs_state:
            if not t["final_url"]:
                sb.driver.switch_to.window(t["handle"])
                safe_name = t['quality'].replace(' ', '_')
                sb.save_screenshot(f"screenshots/fail_{safe_name}.png")
                t["status"] = "❌ Failed. See GitHub Screenshots."
                
        # Final UI Push
        push_ui(tabs_state, is_done=True)

if __name__ == "__main__":
    run_multi_tab_bypass()