import os
import json
import time
import requests
import hashlib
from typing import Dict, Any, List, Optional
from loguru import logger
from openai import AsyncOpenAI
from sqlmodel import Session, select
from datetime import datetime, timezone, timedelta
from utils.database import engine, AIUsageLog, PlatformSettings, AICache, AICACHE_TTL_HOURS
from utils.security import SessionEncryptor

class AIService:
    # In-memory settings cache: avoid a DB roundtrip on every LLM call.
    # Refreshed after _SETTINGS_TTL_SECONDS seconds.
    _settings_cache: Dict[str, str] = {}
    _settings_cache_ts: float = 0.0
    _SETTINGS_TTL_SECONDS: float = 60.0

    @classmethod
    def get_admin_settings(cls) -> dict:
        """Fetch global AI configurations set by Super Admin from PlatformSettings.
        Results are cached in-memory for 60 seconds to avoid per-call DB queries."""
        now = time.monotonic()
        if cls._settings_cache and (now - cls._settings_cache_ts) < cls._SETTINGS_TTL_SECONDS:
            return cls._settings_cache

        settings: Dict[str, str] = {}
        try:
            with Session(engine) as session:
                db_settings = session.exec(select(PlatformSettings)).all()
                for s in db_settings:
                    val = s.value
                    if s.is_encrypted:
                        try:
                            val = SessionEncryptor.decrypt_string(s.value)
                        except Exception:
                            pass
                    settings[s.key] = val
        except Exception as e:
            logger.error(f"Error fetching platform settings from DB: {e}")

        cls._settings_cache = settings
        cls._settings_cache_ts = now
        return settings

    @classmethod
    async def call_llm(cls, user_id: int, prompt: str, feature_name: str = "general") -> str:
        """
        Executes LLM call based on global admin settings.
        Handles caching, provider selection, token estimation, cost, logging, and automatic fallback.
        """
        admin_config = cls.get_admin_settings()
        
        # Check if AI is disabled by admin
        ai_enabled = admin_config.get("ai_enabled", "true").lower() == "true"
        if not ai_enabled:
            logger.warning("AI features are disabled by Admin settings. Skipping LLM call.")
            return ""

        # Context Caching: check MD5 hash of feature_name + prompt
        cache_key = hashlib.md5(f"{feature_name}:{prompt}".encode("utf-8")).hexdigest()
        try:
            now = datetime.utcnow()
            with Session(engine) as session:
                cached = session.exec(select(AICache).where(AICache.cache_key == cache_key)).first()
                if cached:
                    # Respect TTL — treat None expires_at as non-expiring (legacy entries)
                    if cached.expires_at is None or cached.expires_at > now:
                        logger.info(f"AI Cache Hit for feature: {feature_name}! Reusing cached response.")
                        return cached.response_text
                    else:
                        # Expired entry — delete and fall through to a fresh LLM call
                        session.delete(cached)
                        session.commit()
                        logger.debug(f"Expired AICache entry evicted for key: {cache_key}")
        except Exception as cache_err:
            logger.error(f"Error checking AI Cache: {cache_err}")

        # Fetch keys and configuration
        gemini_key = admin_config.get("gemini_api_key") or os.getenv("GEMINI_API_KEY", "")
        openai_key = admin_config.get("openai_api_key") or os.getenv("OPENAI_API_KEY", "")
        claude_key = admin_config.get("claude_api_key") or os.getenv("CLAUDE_API_KEY", "")
        deepseek_key = admin_config.get("deepseek_api_key") or os.getenv("DEEPSEEK_API_KEY", "")
        
        priority_str = admin_config.get("ai_provider_priority") or '["gemini", "openai"]'
        try:
            priority = json.loads(priority_str)
        except Exception:
            priority = ["gemini", "openai", "claude", "deepseek"]
            
        primary_model = admin_config.get("ai_primary_model") or admin_config.get("ai_model") or "gemini-3.5-flash"
        fallback_model = admin_config.get("ai_fallback_model") or "gpt-4o-mini"
        temperature = float(admin_config.get("ai_temperature") or admin_config.get("temperature") or 0.3)
        max_tokens = int(admin_config.get("ai_max_tokens") or admin_config.get("max_tokens") or 2048)

        # Cost-optimized Model Routing Override for high-frequency tasks
        if feature_name in ["job_match", "answer_generator", "cover_letter"]:
            high_cost_models = {
                "gpt-4", "gpt-4-turbo", "gpt-4o", "claude-3-5-sonnet",
                "claude-3-5-sonnet-20241022", "claude-3-opus"
            }
            if primary_model.lower() in high_cost_models:
                primary_model = "gemini-3.5-flash"  # Route to cheap model
            if fallback_model.lower() in high_cost_models:
                fallback_model = "gpt-4o-mini"

        
        # Determine order of providers to try
        providers_to_try = []
        for p in priority:
            p_clean = p.strip().lower()
            if p_clean == "gemini" and gemini_key:
                providers_to_try.append(("gemini", gemini_key, primary_model))
            elif p_clean == "openai" and openai_key:
                providers_to_try.append(("openai", openai_key, fallback_model))
            elif p_clean == "claude" and claude_key:
                providers_to_try.append(("claude", claude_key, "claude-3-5-sonnet-20241022"))
            elif p_clean == "deepseek" and deepseek_key:
                providers_to_try.append(("deepseek", deepseek_key, "deepseek-chat"))
                
        # If no admin keys configured, try environment variables
        if not providers_to_try:
            gemini_env = os.getenv("GEMINI_API_KEY", "")
            openai_env = os.getenv("OPENAI_API_KEY", "")
            if gemini_env:
                providers_to_try.append(("gemini", gemini_env, "gemini-3.5-flash"))
            elif openai_env:
                providers_to_try.append(("openai", openai_env, "gpt-4o-mini"))
                
        if not providers_to_try:
            logger.error("No configured AI providers available. Prompt cannot be analyzed.")
            cls.log_usage(
                user_id=user_id,
                provider="none",
                model="none",
                feature_name=feature_name,
                prompt_tokens=0,
                completion_tokens=0,
                latency_ms=0,
                status="failed"
            )
            return ""

        # Try providers in order
        last_error = ""
        for provider, api_key, model in providers_to_try:
            start_time = time.time()
            prompt_tokens = len(prompt.split()) + 50
            completion_tokens = 0
            latency_ms = 0
            
            try:
                response_text = ""
                if provider == "gemini":
                    import asyncio
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                    headers = {"Content-Type": "application/json"}
                    payload = {
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": temperature,
                            "maxOutputTokens": max_tokens
                        }
                    }
                    loop = asyncio.get_event_loop()
                    res = await loop.run_in_executor(
                        None,
                        lambda: requests.post(url, json=payload, headers=headers, timeout=20)
                    )
                    latency_ms = int((time.time() - start_time) * 1000)
                    if res.status_code == 200:
                        res_json = res.json()
                        response_text = res_json["candidates"][0]["content"]["parts"][0]["text"].strip()
                        completion_tokens = len(response_text.split()) + 50
                        cls.log_usage(
                            user_id=user_id,
                            provider="gemini",
                            model=model,
                            feature_name=feature_name,
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                            latency_ms=latency_ms,
                            status="success"
                        )
                        # Save to cache
                        cls.save_to_cache(cache_key, response_text, feature_name)
                        return response_text
                    else:
                        raise Exception(f"Gemini API returned status {res.status_code}: {res.text}")
                        
                elif provider == "openai":
                    client = AsyncOpenAI(api_key=api_key)
                    res = await client.chat.completions.create(
                        model=model,
                        messages=[{"role": "user", "content": prompt}],
                        temperature=temperature,
                        max_tokens=max_tokens,
                        timeout=20
                    )
                    latency_ms = int((time.time() - start_time) * 1000)
                    response_text = res.choices[0].message.content.strip()
                    if hasattr(res, 'usage') and res.usage:
                        prompt_tokens = res.usage.prompt_tokens
                        completion_tokens = res.usage.completion_tokens
                    else:
                        completion_tokens = len(response_text.split()) + 50
                    cls.log_usage(
                        user_id=user_id,
                        provider="openai",
                        model=model,
                        feature_name=feature_name,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        latency_ms=latency_ms,
                        status="success"
                    )
                    # Save to cache
                    cls.save_to_cache(cache_key, response_text, feature_name)
                    return response_text
                    
                elif provider == "claude":
                    import asyncio
                    url = "https://api.anthropic.com/v1/messages"
                    headers = {
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json"
                    }
                    payload = {
                        "model": model or "claude-3-5-sonnet-20241022",
                        "max_tokens": max_tokens,
                        "temperature": temperature,
                        "messages": [{"role": "user", "content": prompt}]
                    }
                    loop = asyncio.get_event_loop()
                    res = await loop.run_in_executor(
                        None,
                        lambda: requests.post(url, json=payload, headers=headers, timeout=20)
                    )
                    latency_ms = int((time.time() - start_time) * 1000)
                    if res.status_code == 200:
                        res_json = res.json()
                        response_text = res_json["content"][0]["text"].strip()
                        if "usage" in res_json:
                            prompt_tokens = res_json["usage"]["input_tokens"]
                            completion_tokens = res_json["usage"]["output_tokens"]
                        else:
                            completion_tokens = len(response_text.split()) + 50
                        cls.log_usage(
                            user_id=user_id,
                            provider="claude",
                            model=model,
                            feature_name=feature_name,
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                            latency_ms=latency_ms,
                            status="success"
                        )
                        # Save to cache
                        cls.save_to_cache(cache_key, response_text, feature_name)
                        return response_text
                    else:
                        raise Exception(f"Claude API returned status {res.status_code}: {res.text}")
                        
                elif provider == "deepseek":
                    client = AsyncOpenAI(api_key=api_key, base_url="https://api.deepseek.com")
                    res = await client.chat.completions.create(
                        model=model or "deepseek-chat",
                        messages=[{"role": "user", "content": prompt}],
                        temperature=temperature,
                        max_tokens=max_tokens,
                        timeout=20
                    )
                    latency_ms = int((time.time() - start_time) * 1000)
                    response_text = res.choices[0].message.content.strip()
                    if hasattr(res, 'usage') and res.usage:
                        prompt_tokens = res.usage.prompt_tokens
                        completion_tokens = res.usage.completion_tokens
                    else:
                        completion_tokens = len(response_text.split()) + 50
                    cls.log_usage(
                        user_id=user_id,
                        provider="deepseek",
                        model=model,
                        feature_name=feature_name,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        latency_ms=latency_ms,
                        status="success"
                    )
                    # Save to cache
                    cls.save_to_cache(cache_key, response_text, feature_name)
                    return response_text
                    
            except Exception as e:
                latency_ms = int((time.time() - start_time) * 1000)
                logger.error(f"AI Service call to {provider} failed: {e}")
                last_error = str(e)
                cls.log_usage(
                    user_id=user_id,
                    provider=provider,
                    model=model,
                    feature_name=feature_name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=0,
                    latency_ms=latency_ms,
                    status="failed"
                )
                continue
                
        logger.error(f"All configured AI providers failed. Last error: {last_error}")
        return ""

    @staticmethod
    def log_usage(user_id: int, provider: str, model: str, feature_name: str, prompt_tokens: int, completion_tokens: int, latency_ms: int, status: str):
        """Log token usage, cost estimation, and status into DB."""
        try:
            total_tokens = prompt_tokens + completion_tokens
            cost_rates = {
                "gemini": 0.0000005,
                "openai": 0.000002,
                "claude": 0.000008,
                "deepseek": 0.0000002,
            }
            rate = cost_rates.get(provider.lower(), 0.000002)
            cost_usd = total_tokens * rate
            
            with Session(engine) as session:
                log = AIUsageLog(
                    user_id=user_id,
                    provider=provider,
                    model=model,
                    feature_name=feature_name,
                    tokens_used=total_tokens,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    cost_usd=cost_usd,
                    latency_ms=latency_ms,
                    status=status,
                    timestamp=datetime.utcnow()
                )
                session.add(log)
                session.commit()
        except Exception as e:
            logger.error(f"Failed to write AI usage log to database: {e}")

    @staticmethod
    def save_to_cache(cache_key: str, response_text: str, feature_name: str = "general"):
        """Saves a successful response to the AICache database with a TTL expiry."""
        try:
            ttl_hours = 168 if feature_name == "job_match" else AICACHE_TTL_HOURS
            expires_at = datetime.utcnow() + timedelta(hours=ttl_hours)
            with Session(engine) as session:
                existing = session.exec(select(AICache).where(AICache.cache_key == cache_key)).first()
                if not existing:
                    cache_entry = AICache(
                        cache_key=cache_key,
                        response_text=response_text,
                        expires_at=expires_at
                    )
                    session.add(cache_entry)
                    session.commit()
                else:
                    # Refresh TTL on repeated hit
                    existing.expires_at = expires_at
                    session.add(existing)
                    session.commit()
        except Exception as e:
            logger.error(f"Failed saving to AICache: {e}")
