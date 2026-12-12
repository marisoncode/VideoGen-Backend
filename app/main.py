import os
import json
import re
import time
import subprocess
from fastapi import FastAPI, BackgroundTasks, HTTPException, UploadFile, File, Form, Depends # type: ignore
from fastapi.middleware.cors import CORSMiddleware # type: ignore
from fastapi.staticfiles import StaticFiles # type: ignore
from fastapi.responses import FileResponse # type: ignore
from pydantic import BaseModel # type: ignore
from typing import Optional, Dict, Any, List

from app.core.config import settings
from app.services.pipeline_service import pipeline_service
from app.services.replicate_service import replicate_service
from app.services.auth_db_service import auth_db_service, get_current_user, require_admin
from app.agents import (
    script_agent,
    design_agent,
    image_agent,
    voice_agent,
    music_agent,
    video_agent,
    director_agent
)

app = FastAPI(
    title="MIWAY Video Application",
    description="Multi-Agent AI Studio for 1080p Explainer Video Production",
    version="2.1.0"
)

_cors_raw = os.getenv("CORS_ALLOWED_ORIGINS", "*").strip()
_cors_origins = ["*"] if _cors_raw == "*" else [o.strip() for o in _cors_raw.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PROJECT_INPUT_JSON = os.path.join(settings.STORAGE_DIR, "project_input.json")
MUSIC_DIR = os.path.join(settings.STORAGE_DIR, "music")
AVATARS_DIR = os.path.join(settings.BASE_DIR, "app", "assets", "avatars")
os.makedirs(MUSIC_DIR, exist_ok=True)
os.makedirs(AVATARS_DIR, exist_ok=True)

# Static mounts
app.mount("/static/outputs", StaticFiles(directory=settings.OUTPUTS_DIR), name="outputs")
app.mount("/static/uploads", StaticFiles(directory=settings.UPLOADS_DIR), name="uploads")
app.mount("/static/music", StaticFiles(directory=MUSIC_DIR), name="music")
app.mount("/static/avatars", StaticFiles(directory=AVATARS_DIR), name="avatars")

@app.on_event("startup")
def cleanup_obsolete_files():
    """Removes deprecated files from disk on startup."""
    obsolete = [
        os.path.join(settings.BASE_DIR, "app", "services", "kling_service.py"),
        os.path.join(settings.BASE_DIR, "app", "services", "free_motion_service.py"),
        os.path.join(settings.BASE_DIR, "app", "services", "did_service.py"),
        os.path.join(settings.BASE_DIR, "app", "services", "image_gen_service.py"),
        os.path.join(settings.BASE_DIR, "app", "services", "storyboard_agent.py"),
        os.path.join(settings.PROJECT_ROOT, "frontend", "src", "components", "KlingApiKeyModal.jsx"),
        os.path.join(settings.PROJECT_ROOT, "frontend", "src", "components", "DidApiKeyModal.jsx"),
    ]
    for p in obsolete:
        try:
            if os.path.exists(p):
                os.remove(p)
                print(f"[Cleanup] Removed obsolete file: {os.path.basename(p)}")
        except Exception:
            pass

# Schemas
class ReplicateConfigPayload(BaseModel):
    api_token: str

class GroqConfigPayload(BaseModel):
    api_key: str

class CloudflareConfigPayload(BaseModel):
    account_id: str
    api_token: str
    slot: Optional[str] = "user"

class VideoProviderConfigPayload(BaseModel):
    provider: str  # "wavespeed", "kie", "siliconflow", "deapi", "ltx", "magichour", "fal", or "replicate"
    api_key: str

class RegenerateImagePayload(BaseModel):
    scene_index: int
    image_prompt: str

class CustomVideoPayload(BaseModel):
    project_id: Optional[str] = None
    title: Optional[str] = ""
    introduction: Optional[str] = ""
    language: Optional[str] = "en"
    narration_mode: Optional[str] = "presenter_plus_visuals"
    selected_avatar: Optional[Dict[str, Any]] = None
    target_audience: Optional[str] = "Middle School (Grade 6-8)"
    voice: Optional[str] = "Reference Voice Clone (100% Match)"
    background_music: Optional[str] = "inspiring_educational"
    design_style: Optional[str] = "pixar_3d"
    target_duration: Optional[int] = 120
    scenes: Optional[List[Dict[str, Any]]] = []
    demonstration_scenes: Optional[List[Dict[str, Any]]] = None
    subtitle_font: Optional[str] = "Arial"
    subtitle_style: Optional[str] = "clean_white"

class TranslateStoryboardPayload(BaseModel):
    title: Optional[str] = ""
    scenes: List[Dict[str, Any]]
    target_language: str = "ta"

class SplitScenePayload(BaseModel):
    story_title: Optional[str] = ""
    scene_title: Optional[str] = ""
    narration: str
    next_scene_narration: Optional[str] = ""
    language: Optional[str] = "en"

# Root
@app.get("/")
def read_root():
    return {
        "status": "online",
        "service": "MIWAY Video Application",
        "agents": [
            "ScriptAgent",
            "DesignAgent",
            "ImageAgent",
            "VoiceAgent",
            "MusicAgent",
            "VideoAgent",
            "DirectorAgent"
        ],
        "version": "2.1.0"
    }

# Voices
@app.get("/api/v1/voices")
def get_voices():
    """Returns catalog of educator voices from VoiceAgent."""
    return voice_agent.get_available_voices()

PRESET_AVATARS_CATALOG = [
    {"id": "maya", "name": "Maya", "role": "Warm Studio Educator", "gender": "female", "filename": "avatar_maya.jpg"},
    {"id": "arjun", "name": "Prof. Arjun", "role": "Library Professor", "gender": "male", "filename": "avatar_arjun.jpg"},
    {"id": "priya", "name": "Priya", "role": "Animated Storyteller", "gender": "female", "filename": "avatar_priya.jpg"},
    {"id": "vikram", "name": "Vikram", "role": "Animated Studio Host", "gender": "male", "filename": "avatar_vikram.jpg"},
    {"id": "kabir", "name": "Kabir", "role": "Creative Studio Mentor", "gender": "male", "filename": "avatar_kabir.jpg"},
    {"id": "ananya", "name": "Ananya", "role": "Interactive Story Host", "gender": "female", "filename": "avatar_ananya.jpg"},
]

def _resolve_preset_avatars():
    items = []
    for c in PRESET_AVATARS_CATALOG:
        fpath = os.path.join(AVATARS_DIR, c["filename"])
        if os.path.exists(fpath):
            items.append({
                "id": c["id"],
                "name": c["name"],
                "role": c["role"],
                "gender": c["gender"],
                "preview_url": f"/static/avatars/{c['filename']}",
                "local_path": fpath,
            })
    return items

# Pre-installed Presenter Avatars
@app.get("/api/v1/studio/avatars")
def get_preset_avatars():
    """Returns bundled presenter avatars ready for 1-click selection."""
    return _resolve_preset_avatars()

# Reference Audio File Upload & In-Browser Audio Retrieval
@app.post("/api/v1/studio/upload-reference-audio")
async def upload_reference_audio(file: UploadFile = File(...)):
    """
    Uploads user reference voice audio (.wav, .mp3, .m4a), normalizes it to 24kHz WAV,
    and returns public audio preview URL for in-browser playback and cloning.
    """
    file_bytes = await file.read()
    filename = file.filename or "reference_voice.wav"
    result = voice_agent.save_and_normalize_reference_audio(file_bytes, filename)
    return result

# Speech-to-Text via Groq Whisper (Free Tier: whisper-large-v3-turbo)
@app.post("/api/v1/studio/speech-to-text")
async def speech_to_text(file: UploadFile = File(...), language: Optional[str] = Form(None)):
    """Transcribes spoken audio (.webm, .wav, .mp3, .m4a) using Groq Whisper."""
    import requests as http_requests

    audio_bytes = await file.read()
    if not audio_bytes or len(audio_bytes) < 100:
        raise HTTPException(status_code=400, detail="Audio file is empty or too short.")

    raw_keys = [
        os.getenv("GROQ_API_KEY", "").strip() or getattr(settings, "GROQ_API_KEY", "").strip(),
        os.getenv("GROQ_API_KEY_2", "").strip() or getattr(settings, "GROQ_API_KEY_2", "").strip(),
    ]
    api_keys = []
    for k in raw_keys:
        if k and k.startswith("gsk_") and k not in api_keys:
            api_keys.append(k)
    if not api_keys:
        raise HTTPException(status_code=400, detail="GROQ_API_KEY is not configured. Please add your Groq API key first.")

    filename = file.filename or "recording.webm"
    raw_ct = (file.content_type or "audio/webm").split(";")[0].strip()
    content_type = raw_ct if raw_ct else "audio/webm"
    last_err = ""

    for api_key in api_keys:
        for model in ["whisper-large-v3", "whisper-large-v3-turbo"]:
            try:
                data_fields = {"model": model, "response_format": "json", "temperature": "0"}
                if language and language.strip():
                    data_fields["language"] = language.strip()
                res = http_requests.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "User-Agent": "VideoGen-Backend/2.1",
                    },
                    files={"file": (filename, audio_bytes, content_type)},
                    data=data_fields,
                    timeout=60,
                )
                if res.status_code == 200:
                    text = (res.json().get("text") or "").strip()
                    return {"status": "ok", "text": text, "model": model}
                last_err = f"HTTP {res.status_code}: {res.text[:180]}"
            except Exception as e:
                last_err = str(e)

    raise HTTPException(status_code=502, detail=f"Groq Speech-to-Text failed: {last_err}")

# Visual Design Styles
@app.get("/api/v1/studio/design-styles")
def get_design_styles():
    """Returns available visual design styles from DesignAgent."""
    return design_agent.get_available_styles()

# Background Music
@app.get("/api/v1/studio/music-tracks")
def get_music_tracks():
    """Returns available royalty-free background music tracks from MusicAgent."""
    return music_agent.get_tracks()

class EmailCodePayload(BaseModel):
    email: str

class RegisterPayload(BaseModel):
    email: str
    name: str
    password: str
    code: str

class LoginPayload(BaseModel):
    email: str
    password: str

class ResetPasswordPayload(BaseModel):
    email: str
    code: str
    new_password: str

@app.post("/api/v1/auth/send-register-code")
def send_register_code(payload: EmailCodePayload):
    """Sends a 6-digit email verification code before creating a new account."""
    from app.services.email_service import send_otp_email
    if auth_db_service.get_user_by_email(payload.email):
        raise HTTPException(status_code=400, detail="An account with this email already exists.")
    try:
        code = auth_db_service.create_verification_code(payload.email, "register")
        send_otp_email(payload.email.strip().lower(), code, purpose="register")
        return {"status": "sent", "message": "Verification code sent to your email."}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not send verification email: {e}")

@app.post("/api/v1/auth/register")
def register_user(payload: RegisterPayload):
    """Verifies the 6-digit email OTP code, creates the account (first user becomes admin), and returns JWT."""
    if not auth_db_service.verify_code(payload.email, "register", payload.code):
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")
    try:
        user = auth_db_service.register_user(payload.email, payload.name, payload.password)
        token = auth_db_service.create_access_token(user)
        return {"access_token": token, "token_type": "bearer", "user": user}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/v1/auth/forgot-password")
def forgot_password(payload: EmailCodePayload):
    """Sends a 6-digit password reset verification code to the user's email."""
    from app.services.email_service import send_otp_email
    user = auth_db_service.get_user_by_email(payload.email)
    if not user:
        raise HTTPException(status_code=404, detail="No account found with that email address.")
    try:
        code = auth_db_service.create_verification_code(payload.email, "reset_password")
        send_otp_email(payload.email.strip().lower(), code, purpose="reset_password")
        return {"status": "sent", "message": "Password reset code sent to your email."}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not send reset email: {e}")

@app.post("/api/v1/auth/reset-password")
def reset_password(payload: ResetPasswordPayload):
    """Verifies the 6-digit reset OTP code and updates the user's password."""
    if not auth_db_service.verify_code(payload.email, "reset_password", payload.code):
        raise HTTPException(status_code=400, detail="Invalid or expired reset code.")
    try:
        if not auth_db_service.reset_password(payload.email, payload.new_password):
            raise HTTPException(status_code=404, detail="Account not found.")
        return {"status": "reset", "message": "Password updated successfully. You can now sign in."}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/v1/auth/login")
def login_user(payload: LoginPayload):
    """Authenticates a user and returns a JWT access token."""
    user = auth_db_service.authenticate_user(payload.email, payload.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = auth_db_service.create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "user": user}

@app.get("/api/v1/auth/me")
def get_me(user: Dict[str, Any] = Depends(get_current_user)):
    """Returns the currently authenticated user profile."""
    return {"user": user}

@app.get("/api/v1/projects")
def list_user_projects(user: Dict[str, Any] = Depends(get_current_user)):
    """Lists all storyboard projects belonging to the signed-in user."""
    return {"projects": auth_db_service.list_projects(user["id"])}

@app.get("/api/v1/projects/{project_id}")
def get_user_project(project_id: str, user: Dict[str, Any] = Depends(get_current_user)):
    """Loads a specific storyboard project owned by the signed-in user."""
    proj = auth_db_service.get_project(user["id"], project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    return proj

@app.delete("/api/v1/projects/{project_id}")
def delete_user_project(project_id: str, user: Dict[str, Any] = Depends(get_current_user)):
    """Deletes a storyboard project owned by the signed-in user."""
    if not auth_db_service.delete_project(user["id"], project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return {"status": "deleted", "project_id": project_id}

# Groq AI Status (High-Speed LLM Storyboard Screenwriter)
@app.get("/api/v1/groq/status")
def get_groq_status(user: Dict[str, Any] = Depends(get_current_user)):
    """Returns Groq LLM status for scriptwriting."""
    token = os.getenv("GROQ_API_KEY", "").strip() or getattr(settings, "GROQ_API_KEY", "").strip()
    is_conf = bool(token and token.startswith("gsk_"))
    masked = ((token[:6] + "..." + token[-4:]) if len(token) > 10 else "Configured") if (is_conf and user.get("role") == "admin") else ("Configured" if is_conf else "")
    return {
        "configured": is_conf,
        "token_preview": masked,
        "model": "openai/gpt-oss-120b"
    }

@app.post("/api/v1/groq/config")
def update_groq_config(payload: GroqConfigPayload, admin: Dict[str, Any] = Depends(require_admin)):
    """Saves Groq API key into environment and .env file."""
    env_file = os.path.join(settings.BASE_DIR, ".env")
    env_content = ""
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                env_content = f.read()
        except Exception:
            pass

    k = payload.api_key.strip()
    if "..." not in k and "***" not in k and k.startswith("gsk_"):
        os.environ["GROQ_API_KEY"] = k
        settings.GROQ_API_KEY = k
        if "GROQ_API_KEY=" in env_content:
            env_content = re.sub(r'GROQ_API_KEY=.*', f'GROQ_API_KEY={k}', env_content)
        else:
            env_content += f"\nGROQ_API_KEY={k}\n"

        if env_content and os.path.exists(env_file):
            try:
                with open(env_file, "w", encoding="utf-8") as f:
                    f.write(env_content)
            except Exception as e:
                print(f"Error persisting .env: {e}")

    token = os.getenv("GROQ_API_KEY", "").strip() or getattr(settings, "GROQ_API_KEY", "").strip()
    return {
        "status": "ok",
        "configured": bool(token and token.startswith("gsk_"))
    }

# Cloudflare Workers AI Status & Configuration (Multi-Account Rotation + Manual User Slot)
@app.get("/api/v1/cloudflare/status")
def get_cloudflare_status():
    """Returns configured Cloudflare Workers AI accounts and failover status."""
    accounts = image_agent.get_cloudflare_accounts()
    is_conf = len(accounts) > 0
    primary = accounts[0] if is_conf else {}
    acc_id = primary.get("account_id", "")
    tok = primary.get("api_token", "")
    masked_token = (tok[:6] + "..." + tok[-4:]) if len(tok) > 10 else ("Configured" if is_conf else "")

    account_previews = [
        {
            "label": a["label"],
            "account_id_preview": (a["account_id"][:8] + "...") if len(a["account_id"]) > 10 else a["account_id"],
            "token_preview": (a["api_token"][:6] + "..." + a["api_token"][-4:]) if len(a["api_token"]) > 10 else "Configured"
        }
        for a in accounts
    ]
    total_neurons = len(accounts) * 10000

    return {
        "configured": is_conf,
        "accounts_configured": len(accounts),
        "accounts": account_previews,
        "account_id_preview": (acc_id[:8] + "...") if len(acc_id) > 10 else acc_id,
        "token_preview": masked_token,
        "model": "@cf/black-forest-labs/flux-1-schnell",
        "free_allowance": f"{total_neurons:,} Neurons/day across {len(accounts)} account(s)" if is_conf else "10,000 Neurons/day per account"
    }

@app.post("/api/v1/cloudflare/config")
def update_cloudflare_config(payload: CloudflareConfigPayload, admin: Dict[str, Any] = Depends(require_admin)):
    """Saves Cloudflare Workers AI credentials (supports slots 1, 2, 3, or manual user key)."""
    account_id = payload.account_id.strip()
    api_token = payload.api_token.strip()
    slot = (payload.slot or "user").strip().lower()

    slot_map = {
        "1": ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"),
        "2": ("CLOUDFLARE_ACCOUNT_ID_2", "CLOUDFLARE_API_TOKEN_2"),
        "3": ("CLOUDFLARE_ACCOUNT_ID_3", "CLOUDFLARE_API_TOKEN_3"),
        "user": ("CLOUDFLARE_USER_ACCOUNT_ID", "CLOUDFLARE_USER_API_TOKEN"),
    }
    id_var, tok_var = slot_map.get(slot, ("CLOUDFLARE_USER_ACCOUNT_ID", "CLOUDFLARE_USER_API_TOKEN"))

    os.environ[id_var] = account_id
    os.environ[tok_var] = api_token
    setattr(settings, id_var, account_id)
    setattr(settings, tok_var, api_token)

    env_file = os.path.join(settings.BASE_DIR, ".env")
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                content = f.read()
            if f"{id_var}=" in content:
                content = re.sub(rf'^#?\s*{id_var}=.*', f'{id_var}={account_id}', content, flags=re.MULTILINE)
            else:
                content += f"\n{id_var}={account_id}\n"
            if f"{tok_var}=" in content:
                content = re.sub(rf'^#?\s*{tok_var}=.*', f'{tok_var}={api_token}', content, flags=re.MULTILINE)
            else:
                content += f"{tok_var}={api_token}\n"
            with open(env_file, "w", encoding="utf-8") as f:
                f.write(content)
        except Exception:
            pass

    accounts = image_agent.get_cloudflare_accounts()
    return {
        "status": "success",
        "configured": len(accounts) > 0,
        "accounts_configured": len(accounts),
        "message": f"Cloudflare {slot.upper()} credentials saved! ({len(accounts)} active failover account(s))"
    }

# Video Providers Status & Configuration (WaveSpeed, Kie.ai, SiliconFlow, deAPI, LTX API, Replicate)
@app.get("/api/v1/video-providers/status")
def get_video_providers_status():
    """Returns connected status for all interconnected Video Agent providers."""
    from app.services.video_providers_service import video_providers_service
    ws_key = video_providers_service.get_wavespeed_key()
    kie_key = video_providers_service.get_kie_key()
    sf_key = video_providers_service.get_siliconflow_key()
    deapi_key = video_providers_service.get_deapi_key()
    ltx_key = video_providers_service.get_ltx_key()
    mh_key = video_providers_service.get_magic_hour_key()
    fal_key = video_providers_service.get_fal_key()
    rep_key = os.getenv("REPLICATE_API_TOKEN", "").strip()

    def mask(k):
        return (k[:6] + "..." + k[-4:]) if len(k) > 10 else ("Configured" if k else "")

    providers = {
        "wavespeed": {"configured": video_providers_service.is_wavespeed_configured(), "preview": mask(ws_key), "model": "wan-2.1 / ltx-video"},
        "kie": {"configured": video_providers_service.is_kie_configured(), "preview": mask(kie_key), "model": "kling-2.6 / wan-2.2"},
        "siliconflow": {"configured": video_providers_service.is_siliconflow_configured(), "preview": mask(sf_key), "model": "Wan2.2 / Wan2.1 I2V"},
        "deapi": {"configured": video_providers_service.is_deapi_configured(), "preview": mask(deapi_key), "model": "Ltx2_5_22B_Dist_INT8"},
        "ltx": {"configured": video_providers_service.is_ltx_configured(), "preview": mask(ltx_key), "model": "ltx-2-fast"},
        "magichour": {"configured": video_providers_service.is_magic_hour_configured(), "preview": mask(mh_key), "model": "ltx-2.5"},
        "fal": {"configured": video_providers_service.is_fal_configured(), "preview": mask(fal_key), "model": "MiniMax Image-to-Video"},
        "replicate": {"configured": replicate_service.is_configured(), "preview": mask(rep_key), "model": "LTX-Video"},
    }
    any_conf = any(p["configured"] for p in providers.values())
    return {"configured": any_conf, "providers": providers}

@app.post("/api/v1/video-providers/config")
def update_video_provider_config(payload: VideoProviderConfigPayload, admin: Dict[str, Any] = Depends(require_admin)):
    """Saves an API key for WaveSpeed, Kie.ai, SiliconFlow, deAPI, LTX API, or Replicate."""
    from app.services.video_providers_service import video_providers_service
    prov = payload.provider.strip().lower()
    key = payload.api_key.strip()
    if not key or "..." in key or "***" in key:
        raise HTTPException(status_code=400, detail="Please enter a valid API key.")

    var_map = {
        "wavespeed": "WAVESPEED_API_KEY",
        "kie": "KIE_API_KEY",
        "siliconflow": "SILICONFLOW_API_KEY",
        "deapi": "DEAPI_API_KEY",
        "ltx": "LTX_API_KEY",
        "magichour": "MAGIC_HOUR_API_KEY",
        "fal": "FAL_API_KEY",
        "replicate": "REPLICATE_API_TOKEN"
    }
    if prov not in var_map:
        raise HTTPException(status_code=400, detail="Unknown provider")

    env_var = var_map[prov]
    os.environ[env_var] = key
    setattr(settings, env_var, key)
    if prov == "replicate":
        replicate_service.api_token = key

    env_file = os.path.join(settings.BASE_DIR, ".env")
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                content = f.read()
            if f"{env_var}=" in content:
                content = re.sub(rf'^{env_var}=.*', f'{env_var}={key}', content, flags=re.MULTILINE)
            else:
                content += f"\n{env_var}={key}\n"
            with open(env_file, "w", encoding="utf-8") as f:
                f.write(content)
        except Exception:
            pass

    return get_video_providers_status()

# Replicate Status & Configuration (kept for compatibility)
@app.get("/api/v1/replicate/status")
def get_replicate_status():
    """Returns whether any Video Agent AI provider (deAPI, LTX, or Replicate) is configured."""
    from app.services.video_providers_service import video_providers_service
    is_conf = (
        video_providers_service.is_wavespeed_configured()
        or video_providers_service.is_kie_configured()
        or video_providers_service.is_siliconflow_configured()
        or video_providers_service.is_deapi_configured()
        or video_providers_service.is_ltx_configured()
        or video_providers_service.is_magic_hour_configured()
        or replicate_service.is_configured()
    )
    token = os.getenv("REPLICATE_API_TOKEN", "").strip()
    masked = (token[:6] + "..." + token[-4:]) if len(token) > 10 else ("Configured" if is_conf else "")
    return {
        "configured": is_conf,
        "token_preview": masked
    }

@app.post("/api/v1/replicate/config")
def update_replicate_config(payload: ReplicateConfigPayload, admin: Dict[str, Any] = Depends(require_admin)):
    """Saves Replicate API token into environment and .env file."""
    env_file = os.path.join(settings.BASE_DIR, ".env")
    env_content = ""
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                env_content = f.read()
        except Exception:
            pass

    t = payload.api_token.strip()
    if "..." not in t and "***" not in t and t.startswith("r8_"):
        os.environ["REPLICATE_API_TOKEN"] = t
        replicate_service.api_token = t
        if "REPLICATE_API_TOKEN=" in env_content:
            env_content = re.sub(r'REPLICATE_API_TOKEN=.*', f'REPLICATE_API_TOKEN={t}', env_content)
        else:
            env_content += f"\nREPLICATE_API_TOKEN={t}\n"

        if env_content and os.path.exists(env_file):
            try:
                with open(env_file, "w", encoding="utf-8") as f:
                    f.write(env_content)
            except Exception as e:
                print(f"Error persisting .env: {e}")

    return {"status": "ok", "configured": replicate_service.is_configured()}

# Studio Endpoints: Autonomous Creation via DirectorAgent
@app.post("/api/v1/studio/create-storyboard")
async def create_storyboard(
    input_mode: str = Form("prompt"),
    topic_prompt: Optional[str] = Form(None),
    script_text: Optional[str] = Form(None),
    live_url: Optional[str] = Form(None),
    chapter_topic: Optional[str] = Form(None),
    target_audience: Optional[str] = Form("Middle School (Grade 6-8)"),
    design_style: Optional[str] = Form("pixar_3d"),
    custom_character: Optional[str] = Form(None),
    custom_environment: Optional[str] = Form(None),
    custom_design_prompt: Optional[str] = Form(None),
    voice: Optional[str] = Form("Reference Voice Clone (100% Match)"),
    background_music: Optional[str] = Form("inspiring_educational"),
    target_duration: int = Form(120),
    generate_images: bool = Form(False),
    language: Optional[str] = Form("en"),
    narration_mode: Optional[str] = Form("presenter_plus_visuals"),
    avatar_id: Optional[str] = Form(None),
    custom_avatar_preview_url: Optional[str] = Form(None),
    custom_avatar_local_path: Optional[str] = Form(None),
    custom_avatar_name: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    user: Dict[str, Any] = Depends(get_current_user)
):
    """
    Autonomous Multi-Agent Creation:
    Orchestrated by DirectorAgent delegating to ScriptAgent, DesignAgent, and ImageAgent.
    Calibrates scene segmentation, narration pacing, and visual prompts to target_duration (2-5 mins).
    Supports PDF, DOCX, XLSX, CSV, live Google Docs, and live Google Sheets.
    """
    file_bytes = None
    filename = None
    if input_mode == "document" and file:
        file_bytes = await file.read()
        filename = file.filename

    n_mode_clean = (narration_mode or "presenter_plus_visuals").strip().lower()
    selected_avatar = None
    if n_mode_clean == "presenter_plus_visuals":
        aid = (avatar_id or "").strip().lower()
        if aid == "custom" and custom_avatar_preview_url and custom_avatar_local_path:
            selected_avatar = {
                "id": "custom",
                "name": (custom_avatar_name or "Custom Presenter").strip() or "Custom Presenter",
                "role": "Custom Uploaded Presenter",
                "gender": "presenter",
                "preview_url": custom_avatar_preview_url.strip(),
                "local_path": custom_avatar_local_path.strip(),
            }
        else:
            available_avatars = _resolve_preset_avatars()
            if available_avatars:
                selected_avatar = next((a for a in available_avatars if a["id"] == aid), available_avatars[0])

    try:
        project_config = director_agent.create_autonomous_storyboard(
            input_mode=input_mode,
            topic_prompt=topic_prompt,
            script_text=script_text,
            file_bytes=file_bytes,
            filename=filename,
            live_url=live_url,
            chapter_topic=chapter_topic,
            target_audience=target_audience,
            design_style=design_style or "pixar_3d",
            custom_character=custom_character,
            custom_environment=custom_environment,
            custom_design_prompt=custom_design_prompt,
            voice=voice or "Reference Voice Clone (100% Match)",
            background_music=background_music or "inspiring_educational",
            target_duration=target_duration,
            generate_images=generate_images,
            language=(language or "en").strip().lower(),
            narration_mode=n_mode_clean,
            selected_avatar=selected_avatar
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Storyboard generation failed: {e}")

    saved_project = auth_db_service.save_project(user["id"], project_config)
    return {
        "status": "success",
        **saved_project
    }

@app.post("/api/v1/studio/translate-storyboard")
def translate_storyboard_endpoint(payload: TranslateStoryboardPayload, user: Dict[str, Any] = Depends(get_current_user)):
    """Translates an existing storyboard's narration/subtitles/titles while keeping all images untouched."""
    try:
        res = script_agent.translate_storyboard(
            title=payload.title or "",
            scenes=payload.scenes or [],
            target_language=payload.target_language
        )
        lang_norm = res["language"]
        is_tamil = lang_norm in ("ta", "tamil", "bilingual", "ta-en", "tanglish")
        return {
            "status": "ok",
            "title": res["title"],
            "scenes": res["scenes"],
            "language": lang_norm,
            "subtitle_font": "Nirmala UI" if is_tamil else "Arial",
            "suggested_voice": "ta-IN-PallaviNeural" if is_tamil else "en-IN-NeerjaNeural"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/v1/studio/split-scene")
def split_scene_endpoint(payload: SplitScenePayload, user: Dict[str, Any] = Depends(get_current_user)):
    """Splits/expands a single scene's narration into two continuous spoken beats for scene insertion."""
    try:
        res = script_agent.split_scene_narration(
            scene_title=payload.scene_title or "Scene",
            narration=payload.narration or "",
            story_title=payload.story_title or "",
            language=payload.language or "en",
            next_scene_narration=payload.next_scene_narration or ""
        )
        return {"status": "ok", **res}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/v1/studio/regenerate-image")
def regenerate_scene_image_endpoint(payload: RegenerateImagePayload, user: Dict[str, Any] = Depends(get_current_user)):
    """Regenerates AI visual for a single scene via ImageAgent."""
    try:
        img_res = director_agent.regenerate_scene_visual(
            scene_index=payload.scene_index,
            custom_prompt=payload.image_prompt
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Image regeneration failed: {e}")

    return {
        "status": "regenerated",
        "scene_index": payload.scene_index,
        "image_path": img_res["local_path"],
        "preview_url": img_res["preview_url"],
        "provider": img_res["provider"],
        "image_history": img_res.get("image_history", [])
    }

def _ensure_scene_history(scene_dict: Dict[str, Any]) -> List[Dict[str, Any]]:
    history = scene_dict.get("image_history")
    if history and isinstance(history, list) and len(history) > 0:
        return history
    cur_url = scene_dict.get("preview_url")
    if cur_url:
        return [{
            "preview_url": cur_url,
            "image_path": scene_dict.get("image_path") or "",
            "image_prompt": scene_dict.get("image_prompt") or "",
            "label": "Version 1",
            "timestamp": time.time()
        }]
    return []

# Storyboard Config Persistence (Scoped Per Authenticated User)
@app.get("/api/v1/custom/config")
def get_custom_config(user: Dict[str, Any] = Depends(get_current_user)):
    """Loads current user's latest storyboard project."""
    data = auth_db_service.get_latest_project(user["id"])
    if data:
        if "scenes" not in data and "demonstration_scenes" in data:
            data["scenes"] = data["demonstration_scenes"]
        if "background_music" not in data:
            data["background_music"] = "inspiring_educational"
        if "design_style" not in data:
            data["design_style"] = "pixar_3d"
        if "subtitle_font" not in data:
            data["subtitle_font"] = "Arial"
        if "subtitle_style" not in data:
            data["subtitle_style"] = "clean_white"

        for idx, s in enumerate(data.get("scenes", [])):
            if not s.get("preview_url") and s.get("image_path") and os.path.exists(s.get("image_path")):
                bname = os.path.basename(s.get("image_path"))
                s["preview_url"] = f"/static/uploads/{bname}"
            s["image_history"] = _ensure_scene_history(s)

        return data

    return {
        "title": "New Video Project",
        "voice": "Reference Voice Clone (100% Match)",
        "background_music": "inspiring_educational",
        "design_style": "pixar_3d",
        "subtitle_font": "Arial",
        "subtitle_style": "clean_white",
        "scenes": []
    }

@app.post("/api/v1/custom/config")
def save_custom_config(payload: CustomVideoPayload, user: Dict[str, Any] = Depends(get_current_user)):
    """Saves updated project input scoped to the signed-in user."""
    data = payload.model_dump()
    saved = auth_db_service.save_project(user["id"], data, project_id=data.get("project_id"))
    os.makedirs(os.path.dirname(PROJECT_INPUT_JSON), exist_ok=True)
    with open(PROJECT_INPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(saved, f, indent=2)
    return {"status": "saved", "config": saved}

@app.post("/api/v1/custom/upload-image")
async def upload_custom_image(file: UploadFile = File(...), user: Dict[str, Any] = Depends(get_current_user)):
    """Uploads an image directly from browser into backend/storage/uploads/ (max 25 MB)."""
    content = await file.read()
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Image file too large (max 25 MB).")
    filename = file.filename or "image.jpg"
    safe_base = "".join(c for c in filename if c.isalnum() or c in "._- ").strip() or "image.jpg"
    safe_name = f"upload_{int(time.time() * 1000)}_{safe_base}"
    save_path = os.path.join(settings.UPLOADS_DIR, safe_name)
    with open(save_path, "wb") as f:
        f.write(content)

    return {
        "status": "uploaded",
        "filename": safe_name,
        "local_path": save_path,
        "preview_url": f"/static/uploads/{safe_name}"
    }

@app.post("/api/v1/custom/generate")
@app.post("/api/v1/custom/render")
def start_custom_video_generation(payload: CustomVideoPayload, background_tasks: BackgroundTasks, user: Dict[str, Any] = Depends(get_current_user)):
    """Triggers custom storyboard video generation (supports both /generate and /render)."""
    config_dict = payload.model_dump()
    job_id = pipeline_service.create_custom_job(config_dict)
    scene_cnt = len(payload.scenes or payload.demonstration_scenes or [])
    auth_db_service.record_video(
        user_id=user["id"],
        filename=f"video_{job_id}.mp4",
        title=config_dict.get("title") or "Rendered Video",
        scene_count=scene_cnt,
        project_id=config_dict.get("project_id"),
    )
    background_tasks.add_task(pipeline_service.run_custom_pipeline, job_id)
    return {
        "job_id": job_id,
        "status": "QUEUED",
        "message": f"Custom video job with {scene_cnt} scenes queued successfully.",
        "check_status_url": f"/api/v1/videos/status/{job_id}"
    }

@app.get("/api/v1/videos/status/{job_id}")
def check_job_status(job_id: str, user: Dict[str, Any] = Depends(get_current_user)):
    """Polls live progress of generation job."""
    job = pipeline_service.get_job(job_id)
    if not job:
        out_filename = f"video_{job_id}.mp4"
        final_out_path = os.path.join(settings.OUTPUTS_DIR, out_filename)
        if os.path.exists(final_out_path):
            return {
                "job_id": job_id,
                "status": "COMPLETED",
                "progress_pct": 100,
                "step_message": "Video complete! Produced with multi-agent orchestration, ducked music & synced subtitles.",
                "output_path": final_out_path,
                "output_filename": out_filename,
                "download_url": f"/api/v1/videos/download/{out_filename}",
                "error": None
            }
        raise HTTPException(status_code=404, detail="Job not found")
    return job

@app.get("/api/v1/videos/list")
def list_created_videos(user: Dict[str, Any] = Depends(get_current_user)):
    """Lists completed MP4 videos scoped to the signed-in user (admins see all)."""
    user_video_rows = {v["filename"]: v for v in auth_db_service.list_user_videos(user["id"])}
    is_admin = user.get("role") == "admin"
    meta_path = os.path.join(settings.STORAGE_DIR, "created_videos.json")
    meta = {}
    if os.path.exists(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            meta = {}

    videos = []
    total_bytes = 0
    if os.path.exists(settings.OUTPUTS_DIR):
        for fname in os.listdir(settings.OUTPUTS_DIR):
            if not fname.lower().endswith(".mp4"):
                continue
            if not is_admin and fname not in user_video_rows:
                continue
            fpath = os.path.join(settings.OUTPUTS_DIR, fname)
            if not os.path.isfile(fpath):
                continue
            size_bytes = os.path.getsize(fpath)
            if size_bytes < 1024:
                continue
            total_bytes += size_bytes
            mtime = os.path.getmtime(fpath)
            entry_meta = meta.get(fname, {})
            short_id = fname.replace("video_", "").replace(".mp4", "")
            title = entry_meta.get("title") or f"Rendered Video ({short_id})"

            # Resolve or generate a lightweight JPEG thumbnail for the video card
            thumb_url = entry_meta.get("thumbnail_url") or ""
            thumb_name = f"thumb_{short_id}.jpg"
            thumb_path = os.path.join(settings.OUTPUTS_DIR, thumb_name)
            if not thumb_url:
                if not os.path.exists(thumb_path):
                    try:
                        import imageio_ffmpeg
                        ffmpeg_bin = imageio_ffmpeg.get_ffmpeg_exe()
                        subprocess.run(
                            [ffmpeg_bin, "-y", "-ss", "1.0", "-i", fpath, "-vframes", "1", "-q:v", "4", thumb_path],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10
                        )
                    except Exception:
                        pass
                if os.path.exists(thumb_path) and os.path.getsize(thumb_path) > 500:
                    thumb_url = f"/static/outputs/{thumb_name}"

            videos.append({
                "filename": fname,
                "title": title,
                "size_bytes": size_bytes,
                "size_mb": round(size_bytes / (1024 * 1024), 2),
                "created_at": entry_meta.get("created_at") or mtime,
                "scene_count": entry_meta.get("scene_count"),
                "thumbnail_url": thumb_url,
                "stream_url": f"/static/outputs/{fname}",
                "download_url": f"/api/v1/videos/download/{fname}"
            })

    videos.sort(key=lambda v: v["created_at"], reverse=True)
    return {
        "videos": videos,
        "count": len(videos),
        "total_size_mb": round(total_bytes / (1024 * 1024), 2)
    }

@app.delete("/api/v1/videos/{filename}")
def delete_created_video(filename: str, user: Dict[str, Any] = Depends(get_current_user)):
    """Permanently deletes a finished MP4 video from outputs/ and its metadata (owner or admin only)."""
    safe_name = os.path.basename(filename)
    if not safe_name.lower().endswith(".mp4"):
        raise HTTPException(status_code=400, detail="Invalid video filename")
    if not auth_db_service.user_owns_video(user["id"], safe_name, user.get("role", "user")):
        raise HTTPException(status_code=403, detail="You do not have permission to delete this video.")

    file_path = os.path.join(settings.OUTPUTS_DIR, safe_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Video file not found")

    try:
        os.remove(file_path)
        auth_db_service.delete_user_video(user["id"], safe_name, user.get("role", "user"))
        short_id = safe_name.replace("video_", "").replace(".mp4", "")
        thumb_path = os.path.join(settings.OUTPUTS_DIR, f"thumb_{short_id}.jpg")
        if os.path.exists(thumb_path):
            os.remove(thumb_path)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not delete video: {e}")

    meta_path = os.path.join(settings.STORAGE_DIR, "created_videos.json")
    if os.path.exists(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            if safe_name in meta:
                del meta[safe_name]
                with open(meta_path, "w", encoding="utf-8") as f:
                    json.dump(meta, f, indent=2)
        except Exception:
            pass

    return {"status": "deleted", "filename": safe_name}

@app.get("/api/v1/videos/download/{filename}")
def download_video(filename: str):
    """Streams or downloads rendered MP4 file."""
    file_path = os.path.join(settings.OUTPUTS_DIR, os.path.basename(filename))
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Video file not found")
    return FileResponse(file_path, media_type="video/mp4", filename=os.path.basename(filename))
