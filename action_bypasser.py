import os
import json
import requests
from seleniumbase import SB

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
ANIME_NAME = os.environ.get("ANIME_NAME")
SEASON = os.environ.get("SEASON")
EPISODE = os.environ.get("EPISODE")
LINKS_JSON = os.environ.get("LINKS_JSON")
BOT_TOKEN = os.environ.get("BOT_TOKEN")

def update_status(text):
    requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText", 
        json={"chat_id": CHAT_ID, "message_id": MESSAGE_ID, "text": text, "disable_web_page_preview": True}
    )

def bypass_all_links(links, target_domain):
    custom_args = "--disable-dev-shm-usage --no-sandbox"
    
    with SB(uc=True, headless=False, page_load_strategy="normal", proxy="socks5://127.0.0.1:40000", chromium_arg=custom_args) as sb:
        sb.maximize_window()
        sb.execute_cdp_cmd("Emulation.setTimezoneOverride", {"timezoneId": "America/New_York"})
        
        domain_prefix = target_domain.split('.')[0]
        tabs = []
        
        ep_num = int(EPISODE)
        base_msg = f"🎬 **{ANIME_NAME}**\n**Season:** {SEASON} | **Episode:** {ep_num:02d}\n\n"
        
        update_status(base_msg + "🔄 **Opening all links in parallel tabs...**")

        # ==========================================
        # INITIALIZATION: Open all tabs
        # ==========================================
        for i, link in enumerate(links):
            if i > 0:
                sb.execute_script("window.open('');")
                sb.switch_to_window(i)
            
            sb.uc_open_with_reconnect(link['url'], reconnect_time=2)
            tabs.append({
                "quality": link['quality'],
                "original_url": link['url'],
                "handle": sb.driver.current_window_handle,
                "final_url": None,
                "failed": False
            })

        # List of our legitimate tabs. Anything else is an ad!
        safe_handles = [t["handle"] for t in tabs]

        def close_ads(active_handle):
            """Closes any window that is not in our safe list."""
            handles = sb.driver.window_handles
            if len(handles) > len(safe_handles):
                for h in handles:
                    if h not in safe_handles:
                        try:
                            sb.driver.switch_to.window(h)
                            sb.driver.close()
                        except: pass
                sb.driver.switch_to.window(active_handle)

        # ==========================================
        # STEP 1: Redirect Phase (Round Robin)
        # ==========================================
        update_status(base_msg + "🔄 **Phase 1:** Processing initial redirects...")
        for tab in tabs:
            sb.driver.switch_to.window(tab["handle"])
            try:
                if sb.is_element_visible('//div[contains(text(), "Manual System")]', timeout=1):
                    sb.click('//div[contains(text(), "Manual System")]')
            except: pass
            try:
                if sb.is_element_visible('button:contains("Go to Destination")', timeout=1):
                    sb.click('button:contains("Go to Destination")')
            except: pass

        # Let all tabs redirect simultaneously in the background!
        sb.sleep(6) 

        for tab in tabs:
            sb.driver.switch_to.window(tab["handle"])
            close_ads(tab["handle"])
            if domain_prefix not in sb.get_current_url():
                tab["failed"] = True

        # ==========================================
        # STEP 2: Continue Button (Aggressive Click)
        # ==========================================
        update_status(base_msg + "⏳ **Phase 2:** Bypassing ad overlays...")
        continue_selector = 'button[data-ref="continue"]'
        
        for tab in [t for t in tabs if not t["failed"]]:
            sb.driver.switch_to.window(tab["handle"])
            
            for _ in range(6):
                try:
                    # AGGRESSIVE: Try instantly
                    sb.click(continue_selector, timeout=0.5)
                except:
                    # FALLBACK: Wait up to 10s if button isn't loaded yet
                    try:
                        sb.wait_for_element_visible(continue_selector, timeout=10)
                        sb.click(continue_selector)
                    except:
                        try: sb.js_click(continue_selector)
                        except: pass
                
                sb.sleep(1)
                close_ads(tab["handle"])
                
                if domain_prefix not in sb.get_current_url():
                    sb.go_back()
                    sb.sleep(1)
                else:
                    if not sb.is_element_visible(continue_selector):
                        break

        # ==========================================
        # STEP 3: Cloudflare Verification
        # ==========================================
        update_status(base_msg + "🛡️ **Phase 3:** Solving Cloudflare in all tabs...")
        cf_input = 'input[name="cf-turnstile-response"]'
        
        for tab in [t for t in tabs if not t["failed"]]:
            sb.driver.switch_to.window(tab["handle"])
            sb.sleep(2)
            
            if sb.is_element_present(cf_input):
                val = sb.get_attribute(cf_input, "value")
                if not (val and len(val) > 10):
                    for cf_att in range(4):
                        try: sb.uc_gui_click_captcha()
                        except: pass
                        sb.sleep(2)
                        close_ads(tab["handle"])
                        
                        # Wait a bit for token
                        for _ in range(5):
                            val = sb.get_attribute(cf_input, "value")
                            if val and len(val) > 10: break
                            sb.sleep(1)
                        if val and len(val) > 10: break

                post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"], button:contains("I am not a robot")'
                for _ in range(4):
                    try:
                        sb.click(post_cf_btn, timeout=1)
                    except:
                        try: sb.js_click(post_cf_btn)
                        except: pass
                    sb.sleep(1)
                    close_ads(tab["handle"])
                    if not sb.is_element_visible(post_cf_btn): break

        # ==========================================
        # STEP 4: Get Link (Aggressive Click)
        # ==========================================
        update_status(base_msg + "⏳ **Phase 4:** Grabbing final destination links...")
        
        for tab in [t for t in tabs if not t["failed"]]:
            sb.driver.switch_to.window(tab["handle"])
            get_link_selector = None
            
            for _ in range(20): # Fast poll (10s)
                if sb.is_element_visible('a:contains("Get Link")'): get_link_selector = 'a:contains("Get Link")'; break
                elif sb.is_element_visible('button:contains("Get Link")'): get_link_selector = 'button:contains("Get Link")'; break
                elif sb.is_element_visible('//a[contains(text(), "Get Link")]'): get_link_selector = '//a[contains(text(), "Get Link")]'; break
                sb.sleep(0.5)

            if get_link_selector:
                for _ in range(5):
                    try:
                        sb.click(get_link_selector, timeout=0.5)
                    except:
                        try: sb.js_click(get_link_selector)
                        except: pass
                    
                    sb.sleep(2)
                    close_ads(tab["handle"])
                    
                    curr = sb.get_current_url()
                    if "http" in curr and domain_prefix not in curr:
                        tab["final_url"] = curr
                        break

        # Compile final results
        final_msg = base_msg + "✅ **Processing Complete!**\n\n"
        for tab in tabs:
            final_msg += f"📺 **{tab['quality']}**\n"
            if tab["final_url"]:
                final_msg += f"📥 **Download:** `{tab['final_url']}`\n\n"
            else:
                final_msg += f"❌ **Failed:** Cloudflare or Ad Blocked.\n\n"
                
        update_status(final_msg)

if __name__ == "__main__":
    links = json.loads(LINKS_JSON)
    bypass_all_links(links, "exeygo.com")