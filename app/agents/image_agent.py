import os
import time
import base64
import requests
from typing import Dict, Any, List, Optional
from app.core.config import settings

class ImageAgent:
    """
    Dedicated AI Image Generation Agent:
    - Uses Cloudflare Workers AI (@cf/black-forest-labs/flux-1-schnell, 10,000 free neurons/day per account).
    - Automatically rotates across Accounts 1, 2, 3 and any User Manual Account.
    - Prevents redundant regeneration if scene image already exists or was uploaded.
    """

    CLOUDFLARE_FLUX_MODEL = "@cf/black-forest-labs/flux-1-schnell"

    def __init__(self):
        self.uploads_dir = settings.UPLOADS_DIR
        os.makedirs(self.uploads_dir, exist_ok=True)

    def _log(self, msg: str):
        log_path = os.path.join(settings.STORAGE_DIR, "image_agent.log")
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = f"[{timestamp}] [ImageAgent] {msg}\n"
        print(f"[ImageAgent] {msg}")
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(entry)
        except Exception:
            pass

    def generate_scene_image(self, prompt: str, scene_idx: int = 1, provider: Optional[str] = None) -> Dict[str, Any]:
        """
        Renders a dedicated 16:9 scene visual using Cloudflare Workers AI FLUX
        (rotating across Accounts 1, 2, 3 + User Manual Account).
        """
        timestamp = int(time.time() * 1000)
        img_bytes = None
        used_provider = None
        errors = []

        # Try Cloudflare Workers AI FLUX (Multi-Account Rotation: Accounts 1, 2, 3 + User Manual Slot)
        try:
            img_bytes = self._try_cloudflare_flux(prompt, scene_idx)
            if img_bytes:
                used_provider = "cloudflare_flux"
        except Exception as e:
            errors.append(f"Cloudflare: {e}")
            self._log(f"Cloudflare notice on scene {scene_idx}: {e}")

        if not img_bytes:
            err_summary = "; ".join(errors) if errors else "Image generation unfulfilled."
            raise ValueError(f"Scene {scene_idx} image generation failed: {err_summary}")

        # Save full uncropped image to uploads directory
        filename = f"ai_scene_{scene_idx}_{timestamp}.jpg"
        save_path = os.path.join(self.uploads_dir, filename)

        with open(save_path, "wb") as f:
            f.write(img_bytes)
        self._log(f"Scene {scene_idx} image saved: {filename} ({used_provider})")

        return {
            "filename": filename,
            "local_path": save_path,
            "preview_url": f"/static/uploads/{filename}",
            "provider": used_provider
        }

    def _ensure_16_9_image(self, img_bytes: bytes) -> bytes:
        """
        Normalizes any non-16:9 image (e.g. 1024x1024 from Cloudflare FLUX fallback)
        to true 16:9 widescreen (1280x720) using an upper-center crop so heads/faces stay framed.
        """
        try:
            from io import BytesIO
            from PIL import Image

            with Image.open(BytesIO(img_bytes)) as im:
                im = im.convert("RGB")
                w, h = im.size
                target_ratio = 16.0 / 9.0
                cur_ratio = w / float(h) if h else target_ratio

                if abs(cur_ratio - target_ratio) <= 0.05 and w >= 1024:
                    return img_bytes

                if cur_ratio < target_ratio:
                    target_h = max(1, int(round(w / target_ratio)))
                    # Bias crop slightly toward upper portion (28% from top) to preserve heads/faces
                    top = max(0, int((h - target_h) * 0.28))
                    if top + target_h > h:
                        top = max(0, h - target_h)
                    cropped = im.crop((0, top, w, top + target_h))
                else:
                    target_w = max(1, int(round(h * target_ratio)))
                    left = max(0, (w - target_w) // 2)
                    cropped = im.crop((left, 0, left + target_w, h))

                resized = cropped.resize((1280, 720), Image.Resampling.LANCZOS)
                out = BytesIO()
                resized.save(out, format="JPEG", quality=92)
                return out.getvalue()
        except Exception as e:
            self._log(f"16:9 normalization skipped: {e}")
            return img_bytes

    def _sanitize_prompt_for_safety(self, prompt: str) -> str:
        """
        Sanitizes prompts that trigger automated cloud NSFW false positives.
        Replaces sensitive physical context with wholesome educational phrasing.
        """
        import re
        s = prompt
        patterns = [
            (r'\b(undress|bare|naked|flesh|sensual|intimate|chest|breast|nipple)\b', 'fully clothed'),
            (r'\b(skin)\b', 'warm animated complexion'),
            (r'\b(kiss|kissing|cuddle|cuddling|hugging|hug)\b', 'smiling warmly beside'),
            (r'\b(infant|newborn)\b', 'fully clothed young child'),
            (r'\b(baby)\b', 'fully clothed cute toddler'),
            (r'\b(subsurface scattering)\b', 'smooth stylized lighting'),
            (r'\b(checking the swing straps|swing straps|straps)\b', 'holding the swing ropes safely'),
            (r'\b(lifting (the )?baby\'s legs|kicking legs|lifting legs)\b', 'gently rocking in rhythm'),
            (r'\b(positioning the baby|positioning)\b', 'supporting the child'),
            (r'\b(lying down on a bed|on the bed|bed|crib)\b', 'sitting comfortably on a playmat'),
        ]
        for pat, rep in patterns:
            s = re.sub(pat, rep, s, flags=re.IGNORECASE)
        s = re.sub(r'\s*,\s*', ', ', s)
        s = re.sub(r',\s*,+', ', ', s)
        return s.strip()

    def get_cloudflare_accounts(self) -> List[Dict[str, str]]:
        """Returns all configured Cloudflare accounts in rotation order (Slots 1, 2, 3 + User Manual Slot)."""
        from dotenv import load_dotenv
        env_file = os.path.join(settings.BASE_DIR, ".env")
        if os.path.exists(env_file):
            load_dotenv(env_file, override=False)

        slots = [
            ("Account 1", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"),
            ("Account 2", "CLOUDFLARE_ACCOUNT_ID_2", "CLOUDFLARE_API_TOKEN_2"),
            ("Account 3", "CLOUDFLARE_ACCOUNT_ID_3", "CLOUDFLARE_API_TOKEN_3"),
            ("User Manual Account", "CLOUDFLARE_USER_ACCOUNT_ID", "CLOUDFLARE_USER_API_TOKEN"),
        ]
        accounts = []
        seen_ids = set()
        for label, id_key, tok_key in slots:
            acc_id = os.getenv(id_key, "").strip() or getattr(settings, id_key, "").strip()
            tok = os.getenv(tok_key, "").strip() or getattr(settings, tok_key, "").strip()
            if acc_id and tok and (acc_id, tok) not in seen_ids:
                seen_ids.add((acc_id, tok))
                accounts.append({"label": label, "account_id": acc_id, "api_token": tok})
        return accounts

    def _try_cloudflare_flux(self, prompt: str, scene_idx: int) -> Optional[bytes]:
        """
        Renders a 16:9 FLUX.1-schnell image via Cloudflare Workers AI.
        Automatically rotates across up to 3 configured accounts + user manual key if any hits quota/auth limits.
        """
        accounts = self.get_cloudflare_accounts()
        if not accounts:
            return None

        # Automatically sanitize prompt upfront to prevent Cloudflare safety false-positives
        clean_prompt = self._sanitize_prompt_for_safety(prompt.strip())
        if "16:9" not in clean_prompt and "widescreen" not in clean_prompt.lower():
            clean_prompt = f"{clean_prompt}, 16:9 widescreen composition, realistic educational photography, clean, sharp focus, no text, no words"

        for acc in accounts:
            label = acc["label"]
            account_id = acc["account_id"]
            api_token = acc["api_token"]
            self._log(f"Generating Scene {scene_idx} via Cloudflare {label} ({self.CLOUDFLARE_FLUX_MODEL})...")

            url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{self.CLOUDFLARE_FLUX_MODEL}"
            headers = {
                "Authorization": f"Bearer {api_token}",
                "Content-Type": "application/json"
            }
            payload = {
                "prompt": clean_prompt,
                "steps": 6,
                "width": 1024,
                "height": 576
            }

            try:
                res = requests.post(url, headers=headers, json=payload, timeout=75)
                if res.status_code == 400 and ("width" in res.text.lower() or "height" in res.text.lower() or "steps" in res.text.lower()):
                    # Fallback if account/model endpoint rejects explicit dimensions
                    res = requests.post(url, headers=headers, json={"prompt": clean_prompt, "steps": 4}, timeout=75)
                if res.status_code == 200:
                    data = res.json()
                    b64_img = data.get("result", {}).get("image")
                    if b64_img:
                        return base64.b64decode(b64_img)
                elif res.status_code == 400 and "NSFW" in res.text:
                    self._log(f"Cloudflare safety false-positive on scene {scene_idx} ({label}). Auto-sanitizing prompt and retrying...")
                    sanitized_prompt = self._sanitize_prompt_for_safety(clean_prompt)
                    retry_res = requests.post(url, headers=headers, json={"prompt": sanitized_prompt, "steps": 4}, timeout=75)
                    if retry_res.status_code == 200:
                        data = retry_res.json()
                        b64_img = data.get("result", {}).get("image")
                        if b64_img:
                            self._log(f"Scene {scene_idx} successfully recovered via sanitized prompt ({label})!")
                            return base64.b64decode(b64_img)
                    self._log(f"Cloudflare {label} retry failed (HTTP {retry_res.status_code}), checking next account...")
                else:
                    self._log(f"Cloudflare {label} HTTP {res.status_code}: {res.text[:120]} -> rotating to next account...")
            except Exception as e:
                self._log(f"Cloudflare {label} notice on scene {scene_idx}: {e} -> rotating...")

        return None

    def _try_deapi_txt2img(self, prompt: str, scene_idx: int) -> Optional[bytes]:
        """Fallback image generation via deAPI when all Cloudflare accounts are exhausted."""
        from app.services.video_providers_service import video_providers_service
        api_key = video_providers_service.get_deapi_key()
        if not api_key:
            return None

        self._log(f"Generating Scene {scene_idx} via deAPI fallback (ZAnimeDistill_8Step_INT8)...")
        headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
        payload = {
            "model": "ZAnimeDistill_8Step_INT8",
            "prompt": self._sanitize_prompt_for_safety(prompt.strip()),
            "width": 1024,
            "height": 576,
            "steps": 8,
            "seed": -1
        }
        try:
            res = requests.post("https://api.deapi.ai/api/v1/client/txt2img", headers=headers, json=payload, timeout=45)
            if res.status_code not in [200, 201, 202]:
                self._log(f"deAPI txt2img HTTP {res.status_code}: {res.text[:140]}")
                return None
            data = res.json()
            req_id = data.get("request_id") or data.get("data", {}).get("request_id") or data.get("id")
            if not req_id:
                return None
            start_t = time.time()
            while time.time() - start_t < 90:
                time.sleep(2.5)
                for status_ep in [
                    f"https://api.deapi.ai/api/v1/client/request-status/{req_id}",
                    f"https://api.deapi.ai/api/v2/jobs/{req_id}"
                ]:
                    p_res = requests.get(status_ep, headers=headers, timeout=15)
                    if p_res.status_code == 200:
                        p_data = p_res.json().get("data", p_res.json())
                        status = str(p_data.get("status", "")).lower()
                        if status in ["done", "completed", "succeeded"]:
                            img_url = p_data.get("result_url") or p_data.get("image_url") or p_data.get("output_url")
                            if img_url:
                                r_img = requests.get(img_url, timeout=30)
                                if r_img.status_code == 200:
                                    return r_img.content
                        elif status in ["failed", "error", "canceled"]:
                            return None
                        break
        except Exception as e:
            self._log(f"deAPI txt2img notice: {e}")
        return None

    def _try_replicate_flux(self, prompt: str, scene_idx: int) -> Optional[bytes]:
        """
        Renders a 16:9 FLUX.1-schnell image via Replicate API.
        """
        token = os.getenv("REPLICATE_API_TOKEN", "").strip() or getattr(settings, "REPLICATE_API_TOKEN", "").strip()
        if not token or not token.startswith("r8_"):
            return None

        self._log(f"Generating Scene {scene_idx} via Replicate FLUX.1-schnell...")

        clean_prompt = prompt.strip()
        if "16:9" not in clean_prompt and "widescreen" not in clean_prompt.lower():
            clean_prompt = f"{clean_prompt}, 16:9 widescreen composition, realistic educational photography, clean, no text, no words"

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Prefer": "wait=60"
        }

        # Try model endpoint first
        url = f"https://api.replicate.com/v1/models/{self.REPLICATE_FLUX_MODEL}/predictions"
        payload = {
            "input": {
                "prompt": clean_prompt,
                "aspect_ratio": "16:9",
                "num_outputs": 1,
                "output_format": "jpg",
                "disable_safety_checker": True
            }
        }

        res = requests.post(url, headers=headers, json=payload, timeout=75)

        # Fallback to version predictions endpoint if model route returns 404
        if res.status_code == 404:
            url = "https://api.replicate.com/v1/predictions"
            payload = {
                "version": self.REPLICATE_FLUX_VERSION,
                "input": {
                    "prompt": clean_prompt,
                    "aspect_ratio": "16:9",
                    "num_outputs": 1,
                    "output_format": "jpg"
                }
            }
            res = requests.post(url, headers=headers, json=payload, timeout=75)

        if res.status_code in [200, 201]:
            data = res.json()
            status = data.get("status")
            output = data.get("output")

            # Poll if not immediately finished
            if status not in ["succeeded", "failed", "canceled"]:
                poll_url = data.get("urls", {}).get("get") or f"https://api.replicate.com/v1/predictions/{data.get('id')}"
                for _ in range(30):
                    time.sleep(2)
                    poll_res = requests.get(poll_url, headers={"Authorization": f"Bearer {token}"}, timeout=20)
                    if poll_res.status_code == 200:
                        p_data = poll_res.json()
                        status = p_data.get("status")
                        output = p_data.get("output")
                        if status in ["succeeded", "failed", "canceled"]:
                            break

            if status == "succeeded" and output:
                img_url = output if isinstance(output, str) else output[0]
                dl_res = requests.get(img_url, timeout=30)
                if dl_res.status_code == 200 and len(dl_res.content) > 1000:
                    return dl_res.content
        elif res.status_code == 402:
            self._log("Replicate notice: Account credit required (HTTP 402).")
        else:
            self._log(f"Replicate HTTP {res.status_code}: {res.text[:120]}")

        return None

    def generate_storyboard_images(self, scenes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Renders scene images sequentially. Reuses existing or user-uploaded images if already present.
        """
        updated = []
        for i, s in enumerate(scenes):
            s_num = s.get("scene_number", i + 1)
            existing_path = s.get("image_path")
            existing_preview = s.get("preview_url")

            # Check if an image is already validly associated
            if existing_path and os.path.exists(existing_path) and os.path.getsize(existing_path) > 1000:
                print(f"[ImageAgent] Scene {s_num} already has valid image: {os.path.basename(existing_path)}")
                updated.append(s)
                continue

            if existing_preview and existing_preview.startswith("/static/uploads/"):
                clean_fn = os.path.basename(existing_preview)
                check_path = os.path.join(self.uploads_dir, clean_fn)
                if os.path.exists(check_path) and os.path.getsize(check_path) > 1000:
                    s["image_path"] = check_path
                    updated.append(s)
                    continue

            prompt = s.get("image_prompt") or f"Visual scene {s_num}"
            try:
                res = self.generate_scene_image(prompt, scene_idx=s_num)
                s["image_path"] = res["local_path"]
                s["preview_url"] = res["preview_url"]
                s["image_provider"] = res["provider"]
                s["image_error"] = None
            except Exception as e:
                self._log(f"Scene {s_num} image generation notice: {e}")
                s["image_path"] = None
                s["preview_url"] = None
                s["image_provider"] = "replicate_flux"
                s["image_error"] = str(e)
            updated.append(s)
        return updated

    def regenerate_scene_image(self, scene_index: int, custom_prompt: str) -> Dict[str, Any]:
        return self.generate_scene_image(custom_prompt, scene_idx=scene_index)

image_agent = ImageAgent()
