"""Runtime LLM cache for model selection inside LangGraph nodes."""

from collections import OrderedDict
from threading import RLock
from typing import Any, Optional
import time

from agent.providers import create_llm

_LLM_CACHE: OrderedDict[tuple[Optional[str], Optional[str]], tuple[Any, float]] = OrderedDict()
_CACHE_LOCK = RLock()
_MAX_CACHE_SIZE = 100  # Maximum number of cached LLM instances
_CACHE_TTL = 3600  # 1 hour TTL for cached instances


def get_llm(provider: Optional[str] = None, model: Optional[str] = None):
    """Return a cached LLM instance for the provider/model pair."""
    cache_key = (provider, model)
    current_time = time.time()
    
    with _CACHE_LOCK:
        # Clean expired entries
        keys_to_remove = []
        for key, (_, timestamp) in _LLM_CACHE.items():
            if current_time - timestamp > _CACHE_TTL:
                keys_to_remove.append(key)
        for key in keys_to_remove:
            del _LLM_CACHE[key]
        
        if cache_key in _LLM_CACHE:
            # Move to end (most recently used)
            llm_instance, _ = _LLM_CACHE.pop(cache_key)
            _LLM_CACHE[cache_key] = (llm_instance, current_time)
            return llm_instance
        
        # Remove oldest entries if cache is too large
        while len(_LLM_CACHE) >= _MAX_CACHE_SIZE:
            _LLM_CACHE.popitem(last=False)
            
        llm_instance = create_llm(provider=provider, model=model)
        _LLM_CACHE[cache_key] = (llm_instance, current_time)
        return llm_instance


def clear_llm_cache() -> None:
    """Clear in-process LLM cache. Primarily useful for tests."""
    with _CACHE_LOCK:
        _LLM_CACHE.clear()
