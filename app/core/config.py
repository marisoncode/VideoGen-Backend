import os
from dotenv import load_dotenv
from pydantic_settings import BaseSettings

_base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_env_path = os.path.join(_base_dir, ".env")
if os.path.exists(_env_path):
    load_dotenv(_env_path, override=True)

class Settings(BaseSettings):
    PROJECT_NAME: str = "MIWAY Video Application"
    API_V1_STR: str = "/api/v1"
    
    # Paths
    PROJECT_ROOT: str = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    BASE_DIR: str = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    OUTPUTS_DIR: str = os.path.join(PROJECT_ROOT, "outputs")
    TEMP_DIR: str = os.path.join(BASE_DIR, "temp")
    STORAGE_DIR: str = os.path.join(BASE_DIR, "storage")
    UPLOADS_DIR: str = os.path.join(BASE_DIR, "storage", "uploads")
    
    # API Keys
    GROQ_API_KEY: str = ""
    GROQ_API_KEY_2: str = ""
    AZURE_OPENAI_ENDPOINT: str = ""
    AZURE_OPENAI_API_KEY: str = ""
    AZURE_OPENAI_MODEL: str = "gpt-4.1-mini"
    GEMINI_API_KEY: str = ""
    CLOUDFLARE_ACCOUNT_ID: str = ""
    CLOUDFLARE_API_TOKEN: str = ""
    CLOUDFLARE_ACCOUNT_ID_2: str = ""
    CLOUDFLARE_API_TOKEN_2: str = ""
    CLOUDFLARE_ACCOUNT_ID_3: str = ""
    CLOUDFLARE_API_TOKEN_3: str = ""
    CLOUDFLARE_USER_ACCOUNT_ID: str = ""
    CLOUDFLARE_USER_API_TOKEN: str = ""
    REPLICATE_API_TOKEN: str = ""
    DEAPI_API_KEY: str = ""
    LTX_API_KEY: str = ""
    WAVESPEED_API_KEY: str = ""
    SILICONFLOW_API_KEY: str = ""
    AIMLAPI_API_KEY: str = ""
    KIE_API_KEY: str = ""
    MAGIC_HOUR_API_KEY: str = ""
    FAL_API_KEY: str = ""

    # Default Voice
    DEFAULT_VOICE: str = "Reference Voice Clone (100% Match)"
    
    # Video Specifications
    OUTPUT_WIDTH: int = 1920
    OUTPUT_HEIGHT: int = 1080
    OUTPUT_FPS: int = 30

    class Config:
        env_file = ".env"
        extra = "allow"

settings = Settings()

os.makedirs(settings.OUTPUTS_DIR, exist_ok=True)
os.makedirs(settings.TEMP_DIR, exist_ok=True)
os.makedirs(settings.UPLOADS_DIR, exist_ok=True)
