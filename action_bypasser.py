import os
import requests
from seleniumbase import SB

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
REDIRECT_URL = os.environ.get("REDIRECT_URL")
QUALITY = os.environ.get("QUALITY")
BOT_TOKEN = os.environ.get("BOT_TOKEN")

def update_status(text):
    """Live updates the Telegram message."""
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText"
    payload = {
        "chat_id": CHAT_ID, 
        "message_id": MESSAGE_ID, 
        "text": text, 
        "disable_web_page_preview": True
    }
    requests.post(url, json=payload)

def bypass_link(url: str, target_domain: str):
    
    # ADDED: Stronger Stealth Args for GitHub IP Evasion
    custom_args = (
        "--disable-dev-shm-usage "
        "--disable-blink-features=AutomationControlled "
        "--disable-webrtc-hw-encoding "
        "--disable-webrtc-hw-decoding"
    )

    with SB(uc=True, headless=False, page_load_strategy="normal", chromium_arg=custom_args) as sb:
        sb.maximize_window()
        
        # Inject realistic human timezone and language (GitHub uses UTC/Server defaults usually)
        sb.execute_cdp_cmd("Emulation.setTimezoneOverride", {"timezoneId": "America/New_York"})
        
        max_retries = 8
        success = False
        domain_prefix = target_domain.split('.')[0]
        main_tab = None 
        
        update_status(f"📺 **{QUALITY}**\n🔄 Step 1: Navigating to Redirector...")
        
        def close_ads(keep_handle):
            handles = sb.driver.window_handles
            if len(handles) > 1:
                for h in handles:
                    if h != keep_handle:
                        sb.driver.switch_to.window(h)
                        sb.driver.close()
                sb.driver.switch_to.window(keep_handle)

        # STEP 1
        for attempt in range(max_retries):
            sb.uc_open_with_reconnect(url, reconnect_time=3)
            sb.sleep(2) 
            
            try:
                manual_xpath = '//div[contains(text(), "Manual System")]'
                sb.wait_for_element_visible(manual_xpath, timeout=4)
                sb.click(manual_xpath)
                sb.sleep(1)
            except: pass
            
            try:
                btn_xpath = 'button:contains("Go to Destination")'
                sb.wait_for_element_visible(btn_xpath, timeout=2)
                sb.click(btn_xpath)
            except: pass
            
            sb.sleep(5) 
            
            for _ in range(15):
                for handle in sb.driver.window_handles:
                    try:
                        sb.driver.switch_to.window(handle)
                        if domain_prefix in sb.get_current_url():
                            main_tab = handle
                            break
                    except: pass
                if main_tab: break
                sb.sleep(1)
            
            if main_tab:
                success = True
                close_ads(main_tab)
                break
                
        if not success: 
            sb.save_screenshot("screenshots/error_step1.png")
            return False, "Failed to reach target."

        # STEP 2
        update_status(f"📺 **{QUALITY}**\n⏳ Step 2: Waiting for Continue Button...")
        continue_selector = 'button[data-ref="continue"]'
        sb.wait_for_element_visible(continue_selector, timeout=10)
        sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=20)
        
        for _ in range(5):
            try: sb.click(continue_selector)
            except: sb.js_click(continue_selector)
            sb.sleep(2) 
            close_ads(main_tab)
            
            current_url = sb.get_current_url()
            if domain_prefix not in current_url:
                sb.go_back()
                sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=10)
            else:
                if not sb.is_element_visible(continue_selector): break

        # STEP 3
        update_status(f"📺 **{QUALITY}**\n🛡️ Step 3: Solving Cloudflare Turnstile...")
        cf_input = 'input[name="cf-turnstile-response"]'
        
        sb.sleep(4) 
        
        if sb.is_element_present(cf_input):
            # Take a screenshot right before attempting to click CF
            sb.save_screenshot("screenshots/1_before_cf_click.png")
            
            token_val = sb.get_attribute(cf_input, "value")
            if not (token_val and len(token_val) > 10):
                try:
                    # Execute the click
                    sb.uc_gui_click_captcha()
                    
                    # Take a screenshot immediately after clicking
                    sb.save_screenshot("screenshots/2_after_cf_click.png")
                    
                    # Wait for token
                    sb.wait_for_element_present(f'{cf_input}[value]', timeout=30)
                except Exception as e: 
                    # Take a final screenshot of the failed state
                    sb.save_screenshot("screenshots/3_cf_timeout_error.png")
                    return False, str(e)
            
            post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"], button:contains("I am not a robot")'
            try:
                sb.wait_for_element_visible(post_cf_btn, timeout=4)
                for _ in range(5):
                    try: sb.click(post_cf_btn)
                    except: sb.js_click(post_cf_btn)
                    sb.sleep(2)
                    close_ads(main_tab)
                    if not sb.is_element_visible(post_cf_btn): break
            except: pass

        # STEP 4
        update_status(f"📺 **{QUALITY}**\n⏳ Step 4: Waiting 7 seconds for 'Get Link'...")
        get_link_selector = None
        for _ in range(30): 
            if sb.is_element_visible('a:contains("Get Link")'): get_link_selector = 'a:contains("Get Link")'; break
            elif sb.is_element_visible('button:contains("Get Link")'): get_link_selector = 'button:contains("Get Link")'; break
            elif sb.is_element_visible('//a[contains(text(), "Get Link")]'): get_link_selector = '//a[contains(text(), "Get Link")]'; break
            elif sb.is_element_visible('//button[contains(text(), "Get Link")]'): get_link_selector = '//button[contains(text(), "Get Link")]'; break
            sb.sleep(0.5)
        
        if not get_link_selector: 
            sb.save_screenshot("screenshots/error_step4.png")
            return False, "Timeout waiting for Get Link."
        
        final_url = None
        for _ in range(5):
            try: sb.click(get_link_selector)
            except: sb.js_click(get_link_selector)
            sb.sleep(3) 
            close_ads(main_tab)
            
            try:
                for _ in range(15): 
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
    success, result_url = bypass_link(REDIRECT_URL, "exeygo.com")
    
    if success:
        update_status(f"✅ **{QUALITY}**\n🔗 **Target:** `{REDIRECT_URL}`\n📥 **Final Link:** `{result_url}`")
    else:
        update_status(f"❌ **{QUALITY}**\n🔗 **Target:** `{REDIRECT_URL}`\n**Error:** {result_url}")