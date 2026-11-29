"""Central config for the AI trader. Keys come from .env — never hardcode."""
from __future__ import annotations
import os

def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
        # ai_agent/../.env  (repo root of the bot)
        here = os.path.dirname(os.path.abspath(__file__))
        root = os.path.dirname(here)
        load_dotenv(os.path.join(root, ".env"))
    except Exception:
        pass

_load_dotenv()

# One OpenAI-compatible gateway is shared by the dashboard agent and legacy AI
# callers. The key is stored directly in OPENAI_COMPATIBLE_API_KEY; clients do not
# need a second variable-name indirection or provider-selection setting.
OPENAI_COMPATIBLE_BASE_URL = os.getenv("OPENAI_COMPATIBLE_BASE_URL", "")
OPENAI_COMPATIBLE_MODEL_ID = os.getenv("OPENAI_COMPATIBLE_MODEL_ID", "")
OPENAI_COMPATIBLE_API_KEY = os.getenv("OPENAI_COMPATIBLE_API_KEY", "")
LLM_PROVIDER = "openai_compatible"

# Legacy names remain importable for older optional modules, but are not used to
# select or route active requests. Configure the single gateway above instead.
XAI_API_KEY = os.getenv("XAI_API_KEY", "")
XAI_BASE_URL = os.getenv("XAI_BASE_URL", "https://api.x.ai/v1")
GROK_MODEL = os.getenv("GROK_MODEL", "grok-4")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
AI_MODE = os.getenv("AI_MODE", "propose").lower()  # propose only for now
AI_MOCK = os.getenv("AI_MOCK", "false").lower() == "true"
MIN_CONFIDENCE = float(os.getenv("AI_MIN_CONFIDENCE", "55"))
MAX_RISK_PERCENT = float(os.getenv("AI_MAX_RISK_PERCENT", "1.0"))
SYMBOL_DEFAULT = os.getenv("AI_SYMBOL", "XAUUSD")


def resolve_provider() -> tuple[str, str, str, str]:
    """Return ``(provider, base_url, model_id, key_env)`` for the one gateway.

    ``key_env`` is the fixed name ``OPENAI_COMPATIBLE_API_KEY`` when a key is
    configured, or blank for an intentionally keyless endpoint. The credential
    value itself is never returned or logged.
    """
    key_env = "OPENAI_COMPATIBLE_API_KEY" if OPENAI_COMPATIBLE_API_KEY else ""
    return (
        "openai_compatible",
        OPENAI_COMPATIBLE_BASE_URL,
        OPENAI_COMPATIBLE_MODEL_ID,
        key_env,
    )


STATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state")
REGISTRY_PATH = os.path.join(STATE_DIR, "indicator_registry.json")
PROPOSAL_PATH = os.path.join(STATE_DIR, "ai_proposal.json")
JOURNAL_PATH = os.path.join(STATE_DIR, "ai_journal.jsonl")
