import os
import json
import re
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Dict, Any
from loguru import logger
from playwright.async_api import Page, TimeoutError
from apply.form_filler import FormFiller
from apply.questionnaire import QuestionnaireHandler
from utils.database import JobRepository, Application

ROOT = Path(__file__).resolve().parent.parent
SCREENSHOT_DIR = ROOT / "screenshots"
SCREENSHOT_DIR.mkdir(exist_ok=True)

class EasyApplier:
    def __init__(self, settings: Dict[str, Any], resume_profile: Dict[str, Any], input_handler=None, user_id=None):
        self.settings = settings
        self.resume_profile = resume_profile
        self.handler = QuestionnaireHandler(settings, resume_profile)
        self.input_handler = input_handler
        self.user_id = user_id

    async def get_user_input_with_timeout(self, prompt: str, timeout: float = 20.0, options: list = None) -> str:
        """Prompt user with a timeout. If timeout is reached, return empty string to reuse cached answer."""
        import sys
        import time
        import inspect
        
        if self.input_handler:
            try:
                sig = inspect.signature(self.input_handler)
                if 'timeout' in sig.parameters:
                    return await self.input_handler(prompt, options=options, timeout=timeout)
                else:
                    try:
                        return await asyncio.wait_for(self.input_handler(prompt, options=options), timeout=timeout)
                    except asyncio.TimeoutError:
                        logger.warning(f"Timeout of {timeout}s reached waiting for input handler. Automatically resuming...")
                        return ""
            except Exception as e:
                logger.error(f"Error calling input handler with timeout: {e}")
                return ""
        else:
            # Fallback to console input with timeout.
            # Handle platform differences to avoid leaving blocked threads on stdin.
            if sys.platform == 'win32':
                import msvcrt
                print(prompt + " ", end="", flush=True)
                start_time = time.time()
                input_chars = []
                while True:
                    if time.time() - start_time >= timeout:
                        print()
                        logger.warning(f"Timeout of {timeout}s reached. Automatically resuming with cached answer from DB memory.")
                        return ""
                    if msvcrt.kbhit():
                        ch = msvcrt.getwche() # read character and echo it
                        if ch in ('\r', '\n'):
                            print()
                            break
                        elif ch == '\b': # Backspace
                            if input_chars:
                                input_chars.pop()
                                # Erase character on terminal
                                print(" \b", end="", flush=True)
                        else:
                            input_chars.append(ch)
                    await asyncio.sleep(0.05)
                return "".join(input_chars).strip()
            else:
                import select
                print(prompt + " ", end="", flush=True)
                start_time = time.time()
                while True:
                    if time.time() - start_time >= timeout:
                        print()
                        logger.warning(f"Timeout of {timeout}s reached. Automatically resuming with cached answer.")
                        return ""
                    r, _, _ = select.select([sys.stdin], [], [], 0.05)
                    if r:
                        line = sys.stdin.readline()
                        return line.strip()
                    await asyncio.sleep(0.05)

    async def human_click(self, locator: Any):
        """Simulate mouse hover, random delay, and click to mimic human behaviour."""
        import random
        try:
            await locator.scroll_into_view_if_needed()
            await locator.hover()
            await asyncio.sleep(random.uniform(0.15, 0.45))
            await locator.click()
        except Exception:
            # Direct fallback click if hover fails
            await locator.click()

    async def human_type(self, locator: Any, text: str):
        """Simulate human typing with random delay intervals between characters."""
        import random
        try:
            await locator.scroll_into_view_if_needed()
            await self.human_click(locator)
            
            tag_name = await locator.evaluate("el => el.tagName.toLowerCase()")
            is_contenteditable = await locator.evaluate("el => el.hasAttribute('contenteditable') && el.getAttribute('contenteditable') === 'true' || el.getAttribute('role') === 'textbox'")
            
            if is_contenteditable or (tag_name not in ["input", "textarea"]):
                await locator.evaluate("el => el.innerHTML = ''")
                await locator.evaluate("el => el.innerText = ''")
            else:
                await locator.fill("")
                
            # Random delay per character typing
            await locator.type(text, delay=random.randint(60, 160))
        except Exception as e:
            logger.warning(f"Error typing into input element: {e}")
        
    def load_qa_cache(self) -> dict:
        if self.user_id is None:
            from utils.database import get_default_user_id
            self.user_id = get_default_user_id()
            
        from utils.database import QARepository
        try:
            cache = QARepository.get_user_qa_cache(self.user_id)
            # Fallback pre-population from JSON file if the database cache is empty
            if not cache:
                qa_file = ROOT / "data" / str(self.user_id) / "qa_answers.json"
                if not qa_file.exists() and self.user_id == 1:
                    qa_file = ROOT / "data" / "qa_answers.json"
                if qa_file.exists():
                    try:
                        with open(qa_file, "r", encoding="utf-8") as f:
                            json_cache = json.load(f)
                            for q, a in json_cache.items():
                                QARepository.save_user_qa(self.user_id, q, a)
                            cache = json_cache
                            logger.info(f"Imported {len(cache)} QA items from JSON file to DB for user ID {self.user_id}")
                    except Exception as e:
                        logger.error(f"Error importing JSON QA cache file to DB: {e}")
            return cache
        except Exception as e:
            logger.error(f"Error loading QA cache from database: {e}")
            return {}

    def save_qa_cache(self, cache: dict):
        if self.user_id is None:
            from utils.database import get_default_user_id
            self.user_id = get_default_user_id()
            
        from utils.database import QARepository
        try:
            for q, a in cache.items():
                QARepository.save_user_qa(self.user_id, q, a)
            logger.info(f"Saved {len(cache)} QA cache items to database for user ID {self.user_id}")
        except Exception as e:
            logger.error(f"Error saving QA cache to database: {e}")

    def normalize_question(self, q_text: str) -> str:
        q = q_text.lower().strip()
        q = re.sub(r'\s+', ' ', q)
        q = re.sub(r'[?.!,:;]$', '', q)
        return q.strip()

    def find_cached_question_match(self, new_q: str, qa_cache: dict) -> tuple:
        """Find the best matching question in the cache based on contextual similarity."""
        import re
        
        # Clean and get normalized question
        normalized_new = self.normalize_question(new_q)
        
        # Direct exact match check
        if normalized_new in qa_cache:
            return qa_cache[normalized_new], 1.0
            
        # Contextual/Keyword similarity match
        stop_words = {
            "how", "many", "years", "of", "do", "you", "have", "in", "please", "the", "and", "with",
            "worked", "for", "is", "are", "what", "mention", "hands", "on", "experience", "to", "your",
            "using", "work", "has", "been", "a", "an", "at", "about", "give", "details"
        }
        
        new_words = set(re.findall(r'[a-z0-9]+', normalized_new.lower())) - stop_words
        if not new_words:
            return None, 0.0
            
        best_match = None
        best_score = 0.0
        
        for cached_q, ans in qa_cache.items():
            cached_words = set(re.findall(r'[a-z0-9]+', cached_q.lower())) - stop_words
            if not cached_words:
                continue
                
            # Jaccard Similarity
            intersection = new_words.intersection(cached_words)
            union = new_words.union(cached_words)
            jaccard = len(intersection) / len(union) if union else 0.0
            
            # Overlap relative to the smaller set
            denom = min(len(new_words), len(cached_words))
            overlap = len(intersection) / denom if denom > 0 else 0.0
            
            # Combine scores: use weighted average of Jaccard and overlap to penalize large length differences
            score = jaccard * 0.4 + overlap * 0.6
            if score > best_score:
                best_score = score
                best_match = ans
                
        # Similarity threshold: 0.75 (75% match)
        if best_score >= 0.75:
            return best_match, best_score
            
        return None, 0.0

    async def click_save_button(self, page: Page, chatbot: Any) -> bool:
        """Find and click the Save/Next/Submit/Continue button in the chatbot container."""
        save_selectors = [
            "button:has-text('Save')", "button:has-text('Next')", "button:has-text('Submit')", "button:has-text('Continue')",
            "[role='button']:has-text('Save')", "[role='button']:has-text('Next')", "[role='button']:has-text('Submit')",
            "div[class*='btn']:has-text('Save')", "div[class*='button']:has-text('Save')",
            "div:has-text('Save')", "span:has-text('Save')",
            r"text=/^(Save|Next|Submit|Continue|Save\s*&\s*Next)$/i",
            ".save-button", ".next-button", ".submit-button",
            "button", "[class*='save']", "[class*='next']"
        ]
        for sel in save_selectors:
            btn_loc = chatbot.locator(sel).first
            if await btn_loc.count() > 0 and await btn_loc.is_visible():
                try:
                    await self.human_click(btn_loc)
                    return True
                except Exception as e:
                    logger.warning(f"Failed to click button matching selector {sel}: {e}")
                    
        # Fallback: Press Enter key
        try:
            await page.keyboard.press("Enter")
            logger.info("Pressed Enter key on page as fallback.")
            return True
        except Exception as e:
            logger.warning(f"Failed to press Enter key: {e}")
            
        return False

    async def type_in_input(self, input_element: Any, text: str):
        """Type text into standard input, textarea, or contenteditable elements with human emulation."""
        await self.human_type(input_element, text)

    async def handle_chatbot_loop(self, page: Page, chatbot: Any, job_title: str, jd: str) -> str:
        """Handle chatbot sequential screening questions."""
        answered_log = []
        loop_answered_questions = {}
        max_questions = 20
        
        for step in range(max_questions):
            await page.wait_for_timeout(1500)
            if not await chatbot.is_visible():
                logger.info("Chatbot container is no longer visible. Exiting loop.")
                break
                
            try:
                # Scroll chatbot container to bottom to ensure elements are rendered and visible in headless mode
                await chatbot.evaluate("el => { el.scrollTop = el.scrollHeight; const scrollable = el.querySelector('[class*=\"scroll\"], [class*=\"body\"], [class*=\"chat-list\"], div[class*=\"message\"]'); if (scrollable) scrollable.scrollTop = scrollable.scrollHeight; }")
                last_child = chatbot.locator("xpath=./*").last
                if await last_child.count() > 0:
                    await last_child.scroll_into_view_if_needed()
                await page.wait_for_timeout(500)
            except Exception:
                pass
                
            # Find the active question text. Get the last visible bubble.
            question_text = ""
            q_selectors = [
                ".chat-message-container.received .chat-message-bubble-text",
                ".chat-message-container.received [class*='bubble']",
                ".received [class*='bubble']",
                ".received [class*='text']",
                ".question-text", ".questionText", ".msg-text", ".msgText", 
                ".bot-question", ".question", ".chat-question", ".chat-text",
                "[class*='question']", "[class*='msg']"
            ]
            for sel in q_selectors:
                loc = chatbot.locator(sel)
                count = await loc.count()
                if count > 0:
                    for idx in range(count - 1, -1, -1):
                        item = loc.nth(idx)
                        if await item.is_visible():
                            txt = (await item.inner_text()).strip()
                            if txt:
                                question_text = txt
                                break
                    if question_text:
                        break
            
            if not question_text:
                logger.warning("Could not identify question text in chatbot. Retrying...")
                continue
                
            # Prevent infinite loop on the same question by tracking how many times it's been asked.
            # In manual/edit flows, the chatbot can ask the same question multiple times.
            # We allow up to 3 attempts before declaring an infinite loop.
            question_count = loop_answered_questions.get(question_text, 0)
            if question_count >= 3:
                logger.warning(f"Question '{question_text}' already processed 3 times. Breaking loop to prevent infinite cycle.")
                break
            loop_answered_questions[question_text] = question_count + 1
            
            logger.info(f"Chatbot Question [{step+1}]: {question_text}")
            
            # Load QA cache
            qa_cache = self.load_qa_cache()
            normalized_q = self.normalize_question(question_text)
            
            # Check cached answer or profile match (using contextual matching)
            saved_answer, similarity = self.find_cached_question_match(question_text, qa_cache)
            if saved_answer:
                logger.info(f"Reusing cached answer for '{question_text}' (similarity: {similarity:.2f}) -> '{saved_answer}'")
            else:
                placeholder_text = ""
                try:
                    inputs_temp = chatbot.locator("input[type='text'], textarea, input[type='number']")
                    temp_count = await inputs_temp.count()
                    for ti in range(temp_count):
                        temp_inp = inputs_temp.nth(ti)
                        try:
                            await temp_inp.scroll_into_view_if_needed()
                        except Exception:
                            pass
                        if await temp_inp.is_visible() and await temp_inp.is_enabled():
                            placeholder_text = await temp_inp.get_attribute("placeholder") or ""
                            break
                except Exception:
                    pass
                simple_ans = self.handler.match_simple_question(question_text, placeholder_text)
                if simple_ans:
                    logger.info(f"Matched simple profile question: '{question_text}' (placeholder: '{placeholder_text}') -> '{simple_ans}'")
                    saved_answer = simple_ans
                    qa_cache[normalized_q] = simple_ans
                    self.save_qa_cache(qa_cache)
            
            # Identify inputs/options
            options = []
            inputs = chatbot.locator("input[type='radio'], input[type='checkbox']")
            input_count = await inputs.count()
            for i in range(input_count):
                inp = inputs.nth(i)
                try:
                    await inp.scroll_into_view_if_needed()
                except Exception:
                    pass
                id_attr = await inp.get_attribute("id")
                label_text = ""
                click_target = inp
                
                # Check for associated label
                if id_attr:
                    lbl_loc = chatbot.locator(f"label[for='{id_attr}']").first
                    if await lbl_loc.count() > 0:
                        try:
                            await lbl_loc.scroll_into_view_if_needed()
                        except Exception:
                            pass
                        if await lbl_loc.is_visible():
                            label_text = await lbl_loc.inner_text()
                            click_target = lbl_loc
                        
                # Fallback to parent/sibling text if label not found by 'for'
                if not label_text:
                    try:
                        parent = inp.locator("xpath=..")
                        try:
                            await parent.scroll_into_view_if_needed()
                        except Exception:
                            pass
                        if await parent.is_visible():
                            label_text = await parent.inner_text()
                            click_target = parent
                    except Exception:
                        pass
                        
                label_text = label_text.strip()
                if label_text:
                    options.append((label_text, click_target))
                        
            if not options:
                choice_selectors = [
                    "label", "li[role='radio']", "li[role='checkbox']",
                    ".radio-option", ".checkbox-option", "[class*='option']",
                    "div[role='button']", "button", "a",
                    "[class*='chip']", "[class*='pill']", "[class*='choice']",
                    "[class*='btn']", ".chip", ".pill", ".btn"
                ]
                for sel in choice_selectors:
                    loc = chatbot.locator(sel)
                    cnt = await loc.count()
                    for i in range(cnt):
                        item = loc.nth(i)
                        try:
                            await item.scroll_into_view_if_needed()
                        except Exception:
                            pass
                        if await item.is_visible():
                            txt = (await item.inner_text()).strip()
                            if txt and txt.lower() not in ["save", "submit", "back", "next", "close", "cancel"] and len(txt) < 100 and txt.lower() != question_text.lower() and question_text.lower() not in txt.lower():
                                options.append((txt, item))
                        
            # Deduplicate options
            unique_options = []
            seen_opts = set()
            for t, l in options:
                if t not in seen_opts:
                    seen_opts.add(t)
                    unique_options.append((t, l))
            options = unique_options
            
            # Text inputs
            text_inputs = chatbot.locator("input[type='text'], textarea, input[type='number'], div[contenteditable='true'], [role='textbox'], [contenteditable]")
            visible_text_input = None
            text_count = await text_inputs.count()
            for i in range(text_count):
                inp = text_inputs.nth(i)
                if await inp.is_visible() and await inp.is_enabled():
                    visible_text_input = inp
                    break
            
            # Dropdowns
            dropdowns = chatbot.locator("select")
            visible_dropdown = None
            dd_count = await dropdowns.count()
            for i in range(dd_count):
                dd = dropdowns.nth(i)
                if await dd.is_visible() and await dd.is_enabled():
                    visible_dropdown = dd
                    break
            # Check for any checkboxes in the chatbot
            checkboxes = chatbot.locator("input[type='checkbox']")
            chk_count = await checkboxes.count()
            has_visible_chk = False
            for idx in range(chk_count):
                if await checkboxes.nth(idx).is_visible():
                    has_visible_chk = True
                    break
            
            if not has_visible_chk:
                chk_roles = chatbot.locator("[role='checkbox'], .checkbox-option, [class*='checkbox']")
                chk_role_count = await chk_roles.count()
                for idx in range(chk_role_count):
                    if await chk_roles.nth(idx).is_visible():
                        has_visible_chk = True
                        break

            if has_visible_chk and not options:
                logger.warning(f"\n[QUESTIONNAIRE] {question_text}")
                logger.warning("[MANUAL ACTION REQUIRED] Requesting manual action to continue. Checkbox or mouse action detected in panel.")
                prompt_str = "Please complete the manual action in the browser and press Enter here to resume..."
                if self.input_handler:
                    await self.input_handler(prompt_str)
                else:
                    await asyncio.to_thread(input, prompt_str)
                answered_log.append(f"{question_text}: Manual action completed by user")
                
                logger.info("Advancing chatbot after manual action...")
                await self.click_save_button(page, chatbot)
                await page.wait_for_timeout(2000)
                continue

            if not visible_text_input and not options and not visible_dropdown:
                logger.warning(f"\n[QUESTIONNAIRE] {question_text}")
                logger.warning("[MANUAL ACTION REQUIRED] Requesting manual action to continue. No standard interactive fields identified.")
                prompt_str = "Please complete the manual action in the browser and press Enter here to resume..."
                if self.input_handler:
                    await self.input_handler(prompt_str)
                else:
                    await asyncio.to_thread(input, prompt_str)
                answered_log.append(f"{question_text}: Manual action completed by user")
                
                logger.info("Advancing chatbot after manual action...")
                await self.click_save_button(page, chatbot)
                await page.wait_for_timeout(2000)
                continue

            # Act based on cached answer or prompt user
            if saved_answer:
                # Ask user if they want to reuse or edit/change
                logger.warning(f"\n[QUESTIONNAIRE] {question_text}")
                logger.warning(f"  Cached answer found: '{saved_answer}'")
                
                # If there are options, print them so the user knows what choices are available
                if options:
                    for idx, (opt_txt, _) in enumerate(options):
                        logger.warning(f"    {idx + 1}. {opt_txt}")
                elif visible_dropdown:
                    select_options = []
                    try:
                        option_locs = visible_dropdown.locator("option")
                        opt_count = await option_locs.count()
                        for idx in range(opt_count):
                            o_txt = (await option_locs.nth(idx).inner_text()).strip()
                            if o_txt:
                                select_options.append(o_txt)
                        for idx, opt_txt in enumerate(select_options):
                            logger.warning(f"    {idx + 1}. {opt_txt}")
                    except Exception:
                        pass

                prompt_str = f"Press Enter to reuse '{saved_answer}', or type a new answer/select option:"
                user_in = await self.get_user_input_with_timeout(prompt_str, timeout=20.0, options=options)
                
                if not user_in or user_in.lower() in ["y", "yes"]:
                    # Keep saved_answer
                    pass
                else:
                    # User wants to change/edit the answer
                    if options:
                        if user_in.isdigit():
                            choice_idx = int(user_in) - 1
                            if 0 <= choice_idx < len(options):
                                saved_answer = options[choice_idx][0]
                            else:
                                logger.warning(f"Invalid option index. Falling back to input: {user_in}")
                                saved_answer = user_in
                        else:
                            matched_opt = None
                            for opt_txt, opt_loc in options:
                                if user_in.lower() in opt_txt.lower():
                                    matched_opt = opt_txt
                                    break
                            if matched_opt:
                                saved_answer = matched_opt
                            else:
                                saved_answer = user_in
                    elif visible_dropdown:
                        if user_in.isdigit():
                            choice_idx = int(user_in) - 1
                            if 0 <= choice_idx < len(select_options):
                                saved_answer = select_options[choice_idx]
                            else:
                                logger.warning(f"Invalid option index. Falling back to input: {user_in}")
                                saved_answer = user_in
                        else:
                            matched_opt = None
                            for opt_txt in select_options:
                                if user_in.lower() in opt_txt.lower():
                                    matched_opt = opt_txt
                                    break
                            if matched_opt:
                                saved_answer = matched_opt
                            else:
                                saved_answer = user_in
                    else:
                        saved_answer = user_in
                    
                    # Save the updated answer to cache
                    qa_cache[normalized_q] = saved_answer
                    self.save_qa_cache(qa_cache)
                    logger.info(f"Updated cached answer to: '{saved_answer}'")

            if saved_answer:
                if visible_text_input:
                    await self.type_in_input(visible_text_input, saved_answer)
                    answered_log.append(f"{question_text}: {saved_answer}")
                elif options:
                    matched_opt = None
                    for opt_txt, opt_loc in options:
                        if opt_txt.lower() == saved_answer.lower():
                            matched_opt = opt_loc
                            break
                    if not matched_opt:
                        for opt_txt, opt_loc in options:
                            if saved_answer.lower() in opt_txt.lower() or opt_txt.lower() in saved_answer.lower():
                                matched_opt = opt_loc
                                break
                    if matched_opt:
                        await self.human_click(matched_opt)
                        answered_log.append(f"{question_text}: {saved_answer}")
                    else:
                        logger.warning(f"Saved answer '{saved_answer}' not matched in options. Prompting user...")
                        saved_answer = None
                elif visible_dropdown:
                    try:
                        await visible_dropdown.select_option(label=saved_answer)
                        answered_log.append(f"{question_text}: {saved_answer}")
                    except Exception:
                        saved_answer = None
                else:
                    logger.warning("Saved answer exists but no matching fields found.")
                    saved_answer = None
                    
            if not saved_answer:
                # Prompt user in terminal
                if options:
                    logger.warning(f"\n[QUESTIONNAIRE] {question_text}")
                    for idx, (opt_txt, _) in enumerate(options):
                        logger.warning(f"  {idx + 1}. {opt_txt}")
                    
                    while True:
                        prompt_str = f"Select option for: '{question_text}'"
                        if self.input_handler:
                            user_in = (await self.input_handler(prompt_str, options=[o[0] for o in options])).strip()
                        else:
                            user_in = (await asyncio.to_thread(input, "Select option number or enter answer text: ")).strip()
                        if not user_in:
                            continue
                        if user_in.isdigit():
                            choice_idx = int(user_in) - 1
                            if 0 <= choice_idx < len(options):
                                answer_text, selected_loc = options[choice_idx]
                                await self.human_click(selected_loc)
                                qa_cache[normalized_q] = answer_text
                                self.save_qa_cache(qa_cache)
                                answered_log.append(f"{question_text}: {answer_text}")
                                break
                            else:
                                logger.warning("Invalid number. Please try again.")
                        else:
                            matched_opt = None
                            for opt_txt, opt_loc in options:
                                if user_in.lower() in opt_txt.lower():
                                    matched_opt = (opt_txt, opt_loc)
                                    break
                            if matched_opt:
                                answer_text, selected_loc = matched_opt
                                await self.human_click(selected_loc)
                                qa_cache[normalized_q] = answer_text
                                self.save_qa_cache(qa_cache)
                                answered_log.append(f"{question_text}: {answer_text}")
                                break
                            else:
                                if visible_text_input:
                                    await self.type_in_input(visible_text_input, user_in)
                                    qa_cache[normalized_q] = user_in
                                    self.save_qa_cache(qa_cache)
                                    answered_log.append(f"{question_text}: {user_in}")
                                    break
                                else:
                                    logger.warning("Answer does not match options and no text input is available.")
                elif visible_text_input:
                    logger.warning(f"\n[QUESTIONNAIRE] {question_text}")
                    prompt_str = f"Enter answer text for: '{question_text}'"
                    if self.input_handler:
                        user_in = (await self.input_handler(prompt_str)).strip()
                    else:
                        user_in = (await asyncio.to_thread(input, "Enter answer text: ")).strip()
                    await self.type_in_input(visible_text_input, user_in)
                    qa_cache[normalized_q] = user_in
                    self.save_qa_cache(qa_cache)
                    answered_log.append(f"{question_text}: {user_in}")
                elif visible_dropdown:
                    select_options = []
                    option_locs = visible_dropdown.locator("option")
                    opt_count = await option_locs.count()
                    for idx in range(opt_count):
                        o_txt = (await option_locs.nth(idx).inner_text()).strip()
                        if o_txt:
                            select_options.append(o_txt)
                    
                    logger.warning(f"\n[QUESTIONNAIRE] {question_text}")
                    for idx, opt_txt in enumerate(select_options):
                        logger.warning(f"  {idx + 1}. {opt_txt}")
                        
                    while True:
                        prompt_str = f"Select dropdown option for: '{question_text}'"
                        if self.input_handler:
                            user_in = (await self.input_handler(prompt_str, options=select_options)).strip()
                        else:
                            user_in = (await asyncio.to_thread(input, "Select option number or enter option text: ")).strip()
                        if not user_in:
                            continue
                        if user_in.isdigit():
                            choice_idx = int(user_in) - 1
                            if 0 <= choice_idx < len(select_options):
                                answer_text = select_options[choice_idx]
                                await visible_dropdown.select_option(label=answer_text)
                                qa_cache[normalized_q] = answer_text
                                self.save_qa_cache(qa_cache)
                                answered_log.append(f"{question_text}: {answer_text}")
                                break
                            else:
                                logger.warning("Invalid number.")
                        else:
                            matched_opt = None
                            for opt_txt in select_options:
                                if user_in.lower() in opt_txt.lower():
                                    matched_opt = opt_txt
                                    break
                            if matched_opt:
                                await visible_dropdown.select_option(label=matched_opt)
                                qa_cache[normalized_q] = matched_opt
                                self.save_qa_cache(qa_cache)
                                answered_log.append(f"{question_text}: {matched_opt}")
                                break
                            else:
                                logger.warning("Option not found in dropdown.")
                else:
                    logger.warning("No interactive option/text/select elements found for question.")
            
            # Click Save/Next/Submit button
            clicked = await self.click_save_button(page, chatbot)
            if clicked:
                await page.wait_for_timeout(2000)
            else:
                logger.warning("No Save/Next button clicked or found. Checking if panel closed.")
                await page.wait_for_timeout(1000)
                
        return ", ".join(answered_log) if answered_log else "None answered."

    async def handle_naukri_apply_questions(self, page: Page, job_title: str, jd: str) -> str:
        """Scan page for common questions, dropdowns, and text fields, and fill them."""
        answered_log = []
        try:
            # Check if chatbot container is present
            chatbot = page.locator(".chatbot-container, div[class*='chatbot'], [class*='chatbot-container'], .chatbot-dialog-container, .drawer-wrapper, div[class*='drawer-wrapper']").first
            if await chatbot.count() > 0 and await chatbot.is_visible():
                logger.info("Sequential chatbot questionnaire detected. Processing chatbot loop...")
                return await self.handle_chatbot_loop(page, chatbot, job_title, jd)

            # Look for popup dialogs/modals containing forms
            dialog = page.locator(".apply-questions-modal, .form-container, div[class*='modal']").first
            if await dialog.count() == 0:
                return "No questionnaire modals found."
                
            # Loop and fill text fields, textareas, selectors
            input_fields = page.locator("input[type='text'], textarea, select")
            inputs_count = await input_fields.count()
            
            for idx in range(inputs_count):
                item = input_fields.nth(idx)
                if not await item.is_visible():
                    continue
                    
                # Find label associated with this input
                placeholder = await item.get_attribute("placeholder") or ""
                name = await item.get_attribute("name") or ""
                
                label_text = placeholder or name
                if not label_text:
                    try:
                        parent = item.locator("xpath=..")
                        label_text = await parent.inner_text()
                    except Exception:
                        pass
                        
                label_text = label_text.split("\n")[0].strip() or "Question"
                
                # Check value already filled
                curr_val = await item.input_value()
                if curr_val:
                    continue
                    
                # Try cached answer first (using contextual matching)
                qa_cache = self.load_qa_cache()
                normalized_q = self.normalize_question(label_text)
                answer, similarity = self.find_cached_question_match(label_text, qa_cache)
                if answer:
                    logger.warning(f"\n[FORM FIELD] {label_text}")
                    logger.warning(f"  Cached answer found: '{answer}'")
                    prompt_str = f"Press Enter to reuse '{answer}', or type a new answer:"
                    user_in = await self.get_user_input_with_timeout(prompt_str, timeout=20.0)
                    
                    if user_in and user_in.lower() not in ["y", "yes"]:
                        answer = user_in
                        qa_cache[normalized_q] = answer
                        self.save_qa_cache(qa_cache)
                        logger.info(f"Updated cached answer to: '{answer}'")
                else:
                    answer = await self.handler.answer_question(label_text, job_title, jd)
                    # Cache the answer
                    qa_cache[normalized_q] = answer
                    self.save_qa_cache(qa_cache)
                
                tag_name = await item.evaluate("el => el.tagName.toLowerCase()")
                if tag_name == "select":
                    await FormFiller.select_option(page, f"input[name='{name}'], select", answer)
                else:
                    await item.fill(answer)
                    
                answered_log.append(f"{label_text}: {answer}")
                
            # Look for checkboxes (e.g. Terms, declaration)
            checkboxes = page.locator("input[type='checkbox']")
            chk_count = await checkboxes.count()
            for c_idx in range(chk_count):
                chk = checkboxes.nth(c_idx)
                if await chk.is_visible() and not await chk.is_checked():
                    await self.human_click(chk)
                    answered_log.append("Checked checkbox terms.")
                    
        except Exception as e:
            logger.warning(f"Error while filling questionnaire form fields: {e}")
            
        return ", ".join(answered_log) if answered_log else "None answered."

    async def apply(self, page: Page, job_id: int) -> bool:
        """Run application steps for a single job."""
        from sqlmodel import Session
        from utils.database import engine, Job
        
        with Session(engine) as session:
            job = session.get(Job, job_id)
            if not job:
                logger.error(f"Job ID {job_id} not found in database.")
                return False
            # Cache standard attributes to local variables to prevent DetachedInstanceError
            job_title = job.title
            job_company = job.company
            job_url = job.job_url
            job_description = job.description
            
        logger.info(f"Applying to job ID {job_id}: {job_title} at {job_company}...")
        
        # Navigate to job URL
        try:
            await page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(2000)
            
            # Check for CAPTCHA
            from browser.captcha_handler import CaptchaHandler
            await CaptchaHandler.solve_or_wait(page, timeout_seconds=15)
            
            # Check if already applied on page
            already_applied_selectors = [
                "text=Already Applied", 
                "button:has-text('Applied')", 
                ".already-applied"
            ]
            for sel in already_applied_selectors:
                if await page.locator(sel).count() > 0:
                    logger.info(f"Already applied on Naukri site directly for: {job_title}")
                    JobRepository.update_job_status(job_id, "applied")
                    JobRepository.save_application(Application(
                        user_id=self.user_id or 1,
                        job_id=job_id,
                        company_name=job_company,
                        status="applied",
                        applied_at=datetime.utcnow(),
                        error_message="Detected prior application status on page."
                    ))
                    return True
            
            # Find and click primary Apply button
            # Usually Naukri has 'Apply' button. If it redirects to external website, skip it
            apply_btn = page.locator("button.apply-button, button:has-text('Apply'), button:has-text('I am interested'), button:has-text('Interested'), a.apply-button, a:has-text('Apply'), a:has-text('I am interested'), a:has-text('Interested'), button#apply-button").first
            if await apply_btn.count() == 0:
                logger.warning("Apply button not found on page.")
                JobRepository.update_job_status(job_id, "skipped")
                return False
                
            btn_text = (await apply_btn.inner_text()).lower()
            if "company" in btn_text or "external" in btn_text or "redirect" in btn_text:
                logger.info(f"Skipping external job application: {job_title} requires applying on company site.")
                JobRepository.update_job_status(job_id, "skipped")
                JobRepository.save_application(Application(
                    user_id=self.user_id or 1,
                    job_id=job_id,
                    company_name=job_company,
                    status="skipped",
                    applied_at=datetime.utcnow(),
                    error_message="Skipped external/company site redirection application."
                ))
                return False
                
            # Execute apply click
            await self.human_click(apply_btn)
            await page.wait_for_timeout(3000)
            
            # Questionnaire step
            answers_summary = await self.handle_naukri_apply_questions(page, job_title, job_description)
            
            # Confirm / Submit apply popup
            submit_btn = page.locator("button:has-text('Submit'), button:has-text('Apply Without Resume'), button:has-text('Confirm Apply')").first
            if await submit_btn.count() > 0 and await submit_btn.is_visible():
                await self.human_click(submit_btn)
                await page.wait_for_timeout(3000)
                
            # Wait for success confirmation text/banner (e.g. "Applied to", "applied successfully", etc.) or title/URL change
            success_text_found = False
            try:
                logger.info("Waiting for application confirmation text, title, or URL...")
                for _ in range(20): # Check every 500ms up to 10 seconds
                    title = await page.title()
                    url = page.url
                    # Check tab title or redirect URL
                    if "apply confirmation" in title.lower() or "saveapply" in url.lower():
                        success_text_found = True
                        logger.info(f"Success confirmed by page title: '{title}' or URL: '{url}'")
                        break
                        
                    # Check common success visual texts on page
                    success_elements = ["text=Applied to", "text=applied successfully", "text=Applied", "text=Success", "text=Congratulations"]
                    elem_found = False
                    for sel in success_elements:
                        if await page.locator(sel).count() > 0 and await page.locator(sel).first.is_visible():
                            success_text_found = True
                            elem_found = True
                            logger.info(f"Success confirmed by page text selector: {sel}")
                            break
                    if elem_found:
                        break
                        
                    await page.wait_for_timeout(500)
                    
                if not success_text_found:
                    logger.warning("No success text, title, or redirect URL detected within timeout limit.")
            except Exception as e:
                logger.warning(f"Error waiting for success confirmation: {e}")
                
            # Verify applied success status
            # E.g. Check for text like "applied successfully" or modal dismissing
            success = True # Assume success if no error toast or redirection back to apply
            error_msg = None
            
            error_selectors = [".error-toast", ".error-message", "text=failed", "text=invalid"]
            for sel in error_selectors:
                try:
                    loc = page.locator(sel)
                    if await loc.count() > 0 and await loc.first.is_visible():
                        success = False
                        error_msg = await loc.first.inner_text()
                        break
                except Exception:
                    pass
                
            if success:
                logger.info(f"Successfully applied to {job_title} at {job_company}!")
                JobRepository.update_job_status(job_id, "applied")
                
                JobRepository.save_application(Application(
                    user_id=self.user_id or 1,
                    job_id=job_id,
                    company_name=job_company,
                    status="applied",
                    applied_at=datetime.utcnow(),
                    answers=answers_summary
                ))
                return True
            else:
                logger.error(f"Application error: {error_msg}")
                
                JobRepository.update_job_status(job_id, "failed")
                JobRepository.save_application(Application(
                    user_id=self.user_id or 1,
                    job_id=job_id,
                    company_name=job_company,
                    status="failed",
                    applied_at=datetime.utcnow(),
                    error_message=error_msg
                ))
                return False
                
        except Exception as err:
            logger.error(f"Failed applying to job {job_title}: {err}")
            
            JobRepository.update_job_status(job_id, "failed")
            JobRepository.save_application(Application(
                user_id=self.user_id or 1,
                job_id=job_id,
                company_name=job_company,
                status="failed",
                applied_at=datetime.utcnow(),
                error_message=str(err)
            ))
            return False
