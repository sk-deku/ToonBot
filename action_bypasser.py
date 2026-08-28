import os
import json
import requests
from seleniumbase import SB
from pyvirtualdisplay import Display

# Load inputs passed from Koyeb via GitHub API
CHAT_ID = os.environ.get("CHAT_ID")
ANIME_NAME = os.environ.get("ANIME_NAME")
SEASON = os.environ.get("SEASON")
EPISODE = os.environ.get("EPISODE")
LINKS_JSON = os.environ.get("LINKS_JSON")
BOT_TOKEN = os.environ.get("BOT_TOKEN")

def send_telegram_message(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": text, "disable_web_page_preview": True}
    requests.post(url, json=payload)

def bypass_link(url: str, target_domain: str):
    """The exact fast-polling SB logic that works perfectly."""
    with Display(visible=0, size=(1280, 720)):
        
        # Added GitHub/Docker memory flags: no_sandbox, disable_dev_shm_usage
        with SB(uc=True, headless=False, page_load_strategy="none", no_sandbox=True, disable_dev_shm_usage=True) as sb:
            max_retries = 8
            success = False
            domain_prefix = target_domain.split('.')[0]
            main_tab = None 
            
            def close_ads(keep_handle):
                handles = sb.driver.window_handles
                if len(handles) > 1:
                    for h in handles:
                        if h != keep_handle:
                            sb.driver.switch_to.window(h)
                            sb.driver.close()
                    sb.driver.switch_to.window(keep_handle)

            # STEP 1: Redirect
            for attempt in range(max_retries):
                sb.uc_open_with_reconnect(url, reconnect_time=2)
                try:
                    manual_xpath = '//div[contains(text(), "Manual System")]'
                    sb.wait_for_element_visible(manual_xpath, timeout=3)
                    sb.click(manual_xpath)
                except: pass
                
                try:
                    btn_xpath = 'button:contains("Go to Destination")'
                    sb.wait_for_element_visible(btn_xpath, timeout=2)
                    sb.click(btn_xpath)
                except: pass
                
                for _ in range(20):
                    for handle in sb.driver.window_handles:
                        try:
                            sb.driver.switch_to.window(handle)
                            if domain_prefix in sb.get_current_url():
                                main_tab = handle
                                break
                        except: pass
                    if main_tab: break
                    sb.sleep(0.5)
                
                if main_tab:
                    success = True
                    close_ads(main_tab)
                    break
                    
            if not success: return False, "Failed to reach target."

            # STEP 2: Continue
            continue_selector = 'button[data-ref="continue"]'
            sb.wait_for_element_visible(continue_selector, timeout=10)
            sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=15)
            
            for _ in range(5):
                try: sb.click(continue_selector)
                except: sb.js_click(continue_selector)
                sb.sleep(0.5) 
                close_ads(main_tab)
                
                current_url = sb.get_current_url()
                if domain_prefix not in current_url:
                    sb.go_back()
                    sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=10)
                else:
                    if not sb.is_element_visible(continue_selector): break

            # STEP 3: Cloudflare
            cf_input = 'input[name="cf-turnstile-response"]'
            sb.sleep(1) 
            if sb.is_element_present(cf_input):
                token_val = sb.get_attribute(cf_input, "value")
                if not (token_val and len(token_val) > 10):
                    try:
                        sb.uc_gui_click_captcha()
                        sb.wait_for_element_present(f'{cf_input}[value]', timeout=25)
                    except Exception as e: return False, str(e)
                
                post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"]'
                try:
                    sb.wait_for_element_visible(post_cf_btn, timeout=3)
                    for _ in range(5):
                        try: sb.click(post_cf_btn)
                        except: sb.js_click(post_cf_btn)
                        sb.sleep(0.5)
                        close_ads(main_tab)
                        if not sb.is_element_visible(post_cf_btn): break
                except: pass

            # STEP 4: Get Link
            get_link_selector = None
            for _ in range(40):
                if sb.is_element_visible('a:contains("Get Link")'): get_link_selector = 'a:contains("Get Link")'; break
                elif sb.is_element_visible('button:contains("Get Link")'): get_link_selector = 'button:contains("Get Link")'; break
                elif sb.is_element_visible('//a[contains(text(), "Get Link")]'): get_link_selector = '//a[contains(text(), "Get Link")]'; break
                elif sb.is_element_visible('//button[contains(text(), "Get Link")]'): get_link_selector = '//button[contains(text(), "Get Link")]'; break
                sb.sleep(0.5)
            
            if not get_link_selector: return False, "Timeout waiting for Get Link."
            
            final_url = None
            for _ in range(5):
                try: sb.click(get_link_selector)
                except: sb.js_click(get_link_selector)
                sb.sleep(1)
                close_ads(main_tab)
                
                try:
                    for _ in range(10): 
                        current_url = sb.get_current_url()
                        if "http" in current_url and domain_prefix not in current_url:
                            final_url = current_url
                            break
                        sb.sleep(0.5)
                    if final_url: break
                except: pass
                    
            if not final_url: final_url = sb.get_current_url()
            return True, final_url

if __name__ == "__main__":
    links = json.loads(LINKS_JSON)
    
    # Initialize the final message string
    ep_number = int(EPISODE)
    final_msg = f"🎬 **Anime:** {ANIME_NAME}\n**Season:** {SEASON}\n**Episode:** {ep_number:02d}\n\n"
    
    for link in links:
        quality = link['quality']
        redirect_url = link['url']
        
        # Run Bypasser
        success, result_url = bypass_link(redirect_url, "exeygo.com")
        
        final_msg += f"📺 **{quality}**\n"
        
        if success:
            final_msg += f"📥 **Download:** `{result_url}`\n\n"
        else:
            final_msg += f"❌ **Failed:** {result_url}\n\n"
            
    # Send the final composed message to Telegram via API
    send_telegram_message(final_msg)