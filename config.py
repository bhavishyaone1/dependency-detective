import os
from dotenv import load_dotenv

# Load environment variables from .env if it exists
load_dotenv()
# Fallback/support for _env files
if os.path.exists("_env"):
    load_dotenv(dotenv_path="_env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")

def get_available_providers():
    providers = []
    if GEMINI_API_KEY:
        providers.append("gemini")
    if ANTHROPIC_API_KEY:
        providers.append("anthropic")
    if OPENAI_API_KEY:
        providers.append("openai")
    return providers

def get_default_provider():
    providers = get_available_providers()
    if not providers:
        # Check system environments just in case load_dotenv missed it
        if os.environ.get("GEMINI_API_KEY"):
            return "gemini"
        if os.environ.get("ANTHROPIC_API_KEY"):
            return "anthropic"
        if os.environ.get("OPENAI_API_KEY"):
            return "openai"
        return None
    return providers[0]
