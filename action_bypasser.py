import os
import requests
import logging
from seleniumbase import SB

# Configure robust logging for GitHub Actions terminal
logging.basicConfig(level=logging.INFO, format='%(asctime)s - [%(levelname)s] - %(message)s')
logger = logging.getLogger(__name__)

CHAT_ID = os.environ.get("CHAT_ID")
MESSAGE_ID = os.environ.get("MESSAGE_ID")
REDIRECT_URL = os.environ.get("REDIRECT_URL")
QUALITY = os.environ.get("QUALITY")
BOT_TOKEN = os.environ.get("BOT_TOKEN")

def update_status(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText"
    requests.post(url, json={"chat_id": CHAT_ID, "message_id": MESSAGE_ID, "text": text, "disable_web_page_preview": True})

def bypass_link(url: str, target_domain: str):
    logger.info(f"Starting Bypass for {QUALITY}: {url}")
    
    with SB(
        uc=True, 
        headless=False, 
        page_load_strategy="normal", 
        proxy="socks5://127.0.0.1:40000",
        chromium_arg="--disable-dev-shm-usage --no-sandbox"
    ) as sb:
        sb.maximize_window()
        max_retries = 8
        success = False
        domain_prefix = target_domain.split('.')[0]
        main_tab = None 
        
        update_status(f"📺 **{QUALITY}**\n🔄 Step 1: Navigating to Redirector...")
        
        def close_ads(keep_handle):
            if len(sb.driver.window_handles) > 1:
                logger.info("Closing ad popup...")
                for h in sb.driver.window_handles:
                    if h != keep_handle:
                        sb.driver.switch_to.window(h)
                        sb.driver.close()
                sb.driver.switch_to.window(keep_handle)

        # ==========================================
        # STEP 1: INITIAL REDIRECT (DYNAMIC WAIT)
        # ==========================================
        for attempt in range(max_retries):
            logger.info(f"Attempt {attempt+1} to load redirector...")
            sb.uc_open_with_reconnect(url, reconnect_time=3)
            
            # Click Manual System instantly if it appears
            if sb.is_element_visible('//div[contains(text(), "Manual System")]'):
                sb.click('//div[contains(text(), "Manual System")]')
            
            # Click Go To Destination instantly if it appears
            if sb.is_element_visible('button:contains("Go to Destination")'):
                sb.click('button:contains("Go to Destination")')
            
            # Wait dynamically up to 15s for the URL to contain Exeygo in ANY tab
            logger.info("Waiting for redirect to Exeygo...")
            for _ in range(30):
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
                logger.info("Successfully reached Exeygo!")
                break
                
        if not success: 
            sb.save_screenshot("screenshots/error_step1.png")
            return False, "Failed to reach target shortener."

        # ==========================================
        # STEP 2: CONTINUE BUTTON
        # ==========================================
        logger.info("Step 2: Clicking Continue...")
        update_status(f"📺 **{QUALITY}**\n⏳ Step 2: Clicking Continue...")
        continue_selector = 'button[data-ref="continue"]'
        
        # Waits instantly for it to become enabled
        try:
            sb.wait_for_element_visible(continue_selector, timeout=10)
            sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=15)
        except Exception as e:
            sb.save_screenshot("screenshots/error_step2_timeout.png")
            return False, "Continue button did not enable."
        
        for _ in range(5):
            try: sb.click(continue_selector)
            except: sb.js_click(continue_selector)
            
            sb.sleep(1) # Give ad time to spawn
            close_ads(main_tab)
            
            if domain_prefix not in sb.get_current_url():
                sb.go_back()
                sb.wait_for_attribute_not_present(continue_selector, 'disabled', timeout=10)
            else:
                if not sb.is_element_visible(continue_selector): 
                    logger.info("Form 1 Submitted!")
                    break

        # ==========================================
        # STEP 3: CLOUDFLARE SHIELD
        # ==========================================
        logger.info("Step 3: Cloudflare processing...")
        update_status(f"📺 **{QUALITY}**\n🛡️ Step 3: Solving Cloudflare Turnstile...")
        cf_input = 'input[name="cf-turnstile-response"]'
        
        # Wait up to 10 seconds for Cloudflare iframe to appear in DOM
        sb.wait_for_element_present(cf_input, timeout=10)
        
        if sb.is_element_present(cf_input):
            token_val = sb.get_attribute(cf_input, "value")
            if not (token_val and len(token_val) > 10):
                cf_solved = False
                
                for cf_attempt in range(5):
                    logger.info(f"Clicking Turnstile (Attempt {cf_attempt+1})")
                    pages_before = len(sb.driver.window_handles)
                    
                    try: sb.uc_gui_click_captcha()
                    except: pass
                        
                    sb.sleep(1.5) 
                    
                    if len(sb.driver.window_handles) > pages_before:
                        logger.info("Ad intercepted CF click. Closing ad and retrying...")
                        close_ads(main_tab)
                        continue 
                    
                    # Poll dynamically for token generation (max 15s wait per click attempt)
                    for _ in range(15): 
                        token_val = sb.get_attribute(cf_input, "value")
                        if token_val and len(token_val) > 10:
                            cf_solved = True
                            break
                        sb.sleep(1)
                        
                    if cf_solved: 
                        logger.info("Cloudflare Token Verified!")
                        break
                        
                if not cf_solved:
                    sb.save_screenshot("screenshots/error_step3_cf.png")
                    return False, "Cloudflare Verification Blocked by IP or Ads."
            
            post_cf_btn = 'button#invisibleCaptchaShortlink, button[data-ref="captcha"], button:contains("I am not a robot")'
            try:
                sb.wait_for_element_visible(post_cf_btn, timeout=5)
                for _ in range(5):
                    try: sb.click(post_cf_btn)
                    except: sb.js_click(post_cf_btn)
                    sb.sleep(1)
                    close_ads(main_tab)
                    if not sb.is_element_visible(post_cf_btn): break
            except: pass

        # ==========================================
        # STEP 4: GET LINK (DYNAMIC POLL)
        # ==========================================
        logger.info("Step 4: Waiting for Get Link...")
        update_status(f"📺 **{QUALITY}**\n⏳ Step 4: Awaiting 'Get Link'...")
        
        get_link_selector = None
        for _ in range(40): # Poll for 20 seconds maximum
            if sb.is_element_visible('a:contains("Get Link")'): get_link_selector = 'a:contains("Get Link")'; break
            elif sb.is_element_visible('button:contains("Get Link")'): get_link_selector = 'button:contains("Get Link")'; break
            elif sb.is_element_visible('//a[contains(text(), "Get Link")]'): get_link_selector = '//a[contains(text(), "Get Link")]'; break
            elif sb.is_element_visible('//button[contains(text(), "Get Link")]'): get_link_selector = '//button[contains(text(), "Get Link")]'; break
            sb.sleep(0.5)
        
        if not get_link_selector: 
            sb.save_screenshot("screenshots/error_step4.png")
            return False, "Timeout waiting for Get Link button."
        
        final_url = None
        for _ in range(5):
            logger.info("Clicking Get Link...")
            try: sb.click(get_link_selector)
            except: sb.js_click(get_link_selector)
            sb.sleep(1.5) 
            close_ads(main_tab)
            
            # Dynamically wait for URL to escape Exeygo (max 10 seconds)
            for _ in range(20): 
                current_url = sb.get_current_url()
                if "http" in current_url and domain_prefix not in current_url:
                    final_url = current_url
                    break
                sb.sleep(0.5)
            if final_url: break
                
        if not final_url: final_url = sb.get_current_url()
        return True, final_url

if __name__ == "__main__":
    try:
        success, result_url = bypass_link(REDIRECT_URL, "exeygo.com")
        if success:
            logger.info(f"SUCCESS: {result_url}")
            update_status(f"✅ **{QUALITY}**\n🔗 **Target:** `{REDIRECT_URL}`\n📥 **Final Link:** `{result_url}`")
        else:
            logger.error(f"FAILED: {result_url}")
            update_status(f"❌ **{QUALITY}**\n🔗 **Target:** `{REDIRECT_URL}`\n**Error:** {result_url}")
    except Exception as e:
        logger.error(f"CRITICAL CRASH: {str(e)}")
        update_status(f"❌ **{QUALITY}**\n**Critical Error:** {str(e)}")