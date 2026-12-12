import os
import time
import base64
import requests  # pyright: ignore[reportMissingModuleSource]
from typing import Optional
from app.core.config import settings


class VideoProvidersService:
    """
    Interconnected Multi-Provider AI Video Animation Service:
    1. deAPI (LTX-2.5 22B / MiniMax H3)
    2. LTX API (api.ltx.video)
    """

    def _log(self, provider: str, msg: str):
        log_path = os.path.join(settings.STORAGE_DIR, "video_providers.log")
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = f"[{timestamp}] [{provider}] {msg}\n"
        print(f"[{provider}] {msg}")
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(entry)
        except Exception:
            pass

    @staticmethod
    def get_deapi_key() -> str:
        return (
            os.getenv("DEAPI_API_KEY", "").strip()
            or os.getenv("deAPI_Key", "").strip()
            or getattr(settings, "DEAPI_API_KEY", "").strip()
        )

    @staticmethod
    def get_ltx_key() -> str:
        return (
            os.getenv("LTX_API_KEY", "").strip()
            or getattr(settings, "LTX_API_KEY", "").strip()
        )

    @staticmethod
    def get_wavespeed_key() -> str:
        return (
            os.getenv("WAVESPEED_API_KEY", "").strip()
            or getattr(settings, "WAVESPEED_API_KEY", "").strip()
        )

    @staticmethod
    def get_siliconflow_key() -> str:
        return (
            os.getenv("SILICONFLOW_API_KEY", "").strip()
            or getattr(settings, "SILICONFLOW_API_KEY", "").strip()
        )

    @staticmethod
    def get_kie_key() -> str:
        return (
            os.getenv("KIE_API_KEY", "").strip()
            or getattr(settings, "KIE_API_KEY", "").strip()
        )

    @staticmethod
    def get_magic_hour_key() -> str:
        return (
            os.getenv("MAGIC_HOUR_API_KEY", "").strip()
            or getattr(settings, "MAGIC_HOUR_API_KEY", "").strip()
        )

    @staticmethod
    def get_fal_key() -> str:
        return (
            os.getenv("FAL_API_KEY", "").strip()
            or getattr(settings, "FAL_API_KEY", "").strip()
        )

    def is_deapi_configured(self) -> bool:
        k = self.get_deapi_key()
        return bool(k and len(k) > 10)

    def is_ltx_configured(self) -> bool:
        k = self.get_ltx_key()
        return bool(k and len(k) > 10)

    def is_wavespeed_configured(self) -> bool:
        k = self.get_wavespeed_key()
        return bool(k and len(k) > 10)

    def is_siliconflow_configured(self) -> bool:
        k = self.get_siliconflow_key()
        return bool(k and len(k) > 10)

    def is_kie_configured(self) -> bool:
        k = self.get_kie_key()
        return bool(k and len(k) > 10)

    def is_magic_hour_configured(self) -> bool:
        k = self.get_magic_hour_key()
        return bool(k and len(k) > 10)

    def is_fal_configured(self) -> bool:
        k = self.get_fal_key()
        return bool(k and len(k) > 10)

    def try_deapi_img2video(
        self,
        image_path: str,
        motion_prompt: str,
        duration_sec: int = 3,
        output_dir: Optional[str] = None
    ) -> Optional[str]:
        """Animates a keyframe using deAPI LTX-2.5 22B (or MiniMax H3 fallback)."""
        api_key = self.get_deapi_key()
        if not api_key or not os.path.exists(image_path):
            return None

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json"
        }

        enhanced_prompt = motion_prompt.strip() or "gentle natural character movement, soft blinking, warm smile, smooth cinematic motion"
        out_folder = output_dir or os.path.join(settings.BASE_DIR, "storage", "visual_cache", "deapi_clips")
        os.makedirs(out_folder, exist_ok=True)

        frames = min(145, max(49, int(duration_sec) * 24))
        for model_slug in ["Ltx2_5_22B_Dist_INT8", "MiniMaxH3_33B_Turbo_INT8"]:
            try:
                self._log("deAPI", f"Submitting img2video with model={model_slug}...")
                with open(image_path, "rb") as img_f:
                    files = {
                        "first_frame_image": (os.path.basename(image_path), img_f, "image/jpeg"),
                        "model": (None, model_slug),
                        "prompt": (None, enhanced_prompt),
                        "width": (None, "1024"),
                        "height": (None, "576"),
                        "frames": (None, str(frames)),
                        "fps": (None, "24"),
                        "seed": (None, "-1"),
                    }
                    res = requests.post(
                        "https://api.deapi.ai/api/v1/client/img2video",
                        headers=headers,
                        files=files,
                        timeout=60
                    )

                if res.status_code not in [200, 201, 202]:
                    self._log("deAPI", f"{model_slug} HTTP {res.status_code}: {res.text[:180]}")
                    continue

                data = res.json()
                req_id = data.get("request_id") or data.get("data", {}).get("request_id") or data.get("id")
                if not req_id:
                    self._log("deAPI", f"No request_id returned: {data}")
                    continue

                self._log("deAPI", f"Job queued ({req_id}). Polling for completion...")
                start_t = time.time()
                while time.time() - start_t < 240:
                    time.sleep(4)
                    for status_ep in [
                        f"https://api.deapi.ai/api/v1/client/request-status/{req_id}",
                        f"https://api.deapi.ai/api/v2/jobs/{req_id}"
                    ]:
                        p_res = requests.get(status_ep, headers=headers, timeout=20)
                        if p_res.status_code == 200:
                            p_json = p_res.json()
                            p_data = p_json.get("data", p_json)
                            status = str(p_data.get("status", "")).lower()
                            if status in ["done", "completed", "succeeded"]:
                                vid_url = p_data.get("result_url") or p_data.get("video_url") or p_data.get("output_url")
                                if vid_url:
                                    local_mp4 = os.path.join(out_folder, f"deapi_{req_id}.mp4")
                                    v_res = requests.get(vid_url, stream=True, timeout=120)
                                    with open(local_mp4, "wb") as out_f:
                                        for chunk in v_res.iter_content(chunk_size=8192):
                                            if chunk:
                                                out_f.write(chunk)
                                    self._log("deAPI", f"Saved animated clip: {local_mp4}")
                                    return local_mp4
                            elif status in ["failed", "error", "canceled"]:
                                self._log("deAPI", f"Job {req_id} failed: {p_data}")
                                break
                            break
            except Exception as e:
                self._log("deAPI", f"{model_slug} notice: {e}")

        return None

    def try_ltx_img2video(
        self,
        image_path: str,
        motion_prompt: str,
        duration_sec: int = 5,
        output_dir: Optional[str] = None
    ) -> Optional[str]:
        """Animates a keyframe using Lightricks LTX API (api.ltx.video)."""
        api_key = self.get_ltx_key()
        if not api_key or not os.path.exists(image_path):
            return None

        out_folder = output_dir or os.path.join(settings.BASE_DIR, "storage", "visual_cache", "ltx_clips")
        os.makedirs(out_folder, exist_ok=True)

        ext = os.path.splitext(image_path)[1].lower()
        mime = "image/png" if ext == ".png" else "image/jpeg"
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        data_uri = f"data:{mime};base64,{b64}"

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        payload = {
            "image_uri": data_uri,
            "prompt": motion_prompt.strip() or "gentle natural character animation, soft eye blinking, warm smile",
            "model": "ltx-2-fast",
            "duration": min(10, max(6, int(duration_sec))),
            "resolution": "1920x1080",
            "fps": 25
        }

        try:
            self._log("LTX-API", "Submitting image-to-video request to api.ltx.video...")
            res = requests.post(
                "https://api.ltx.video/v1/image-to-video",
                headers=headers,
                json=payload,
                timeout=120
            )
            if res.status_code == 200 and res.headers.get("content-type", "").startswith("video/"):
                local_mp4 = os.path.join(out_folder, f"ltx_{int(time.time()*1000)}.mp4")
                with open(local_mp4, "wb") as f:
                    f.write(res.content)
                self._log("LTX-API", f"Saved animated clip: {local_mp4}")
                return local_mp4

            self._log("LTX-API", f"HTTP {res.status_code}: {res.text[:180]}")
        except Exception as e:
            self._log("LTX-API", f"Notice: {e}")

        return None

    def try_wavespeed_img2video(
        self,
        image_path: str,
        motion_prompt: str,
        duration_sec: int = 5,
        output_dir: Optional[str] = None
    ) -> Optional[str]:
        """Animates a keyframe using WaveSpeed AI REST API v3."""
        api_key = self.get_wavespeed_key()
        if not api_key or not os.path.exists(image_path):
            return None

        out_folder = output_dir or os.path.join(settings.BASE_DIR, "storage", "visual_cache", "wavespeed_clips")
        os.makedirs(out_folder, exist_ok=True)

        ext = os.path.splitext(image_path)[1].lower()
        mime = "image/png" if ext == ".png" else "image/jpeg"
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        data_uri = f"data:{mime};base64,{b64}"

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        enhanced_prompt = motion_prompt.strip() or "gentle natural character movement, soft blinking, warm smile, smooth cinematic motion"
        dur_val = 5 if duration_sec <= 6 else 10

        for model_id in ["wavespeed-ai/wan-2.1/i2v-480p", "wavespeed-ai/ltx-video/i2v"]:
            try:
                self._log("WaveSpeed", f"Submitting task to {model_id}...")
                res = requests.post(
                    f"https://api.wavespeed.ai/api/v3/{model_id}",
                    headers=headers,
                    json={
                        "image": data_uri,
                        "prompt": enhanced_prompt,
                        "duration": dur_val
                    },
                    timeout=45
                )
                if res.status_code not in [200, 201, 202]:
                    self._log("WaveSpeed", f"{model_id} HTTP {res.status_code}: {res.text[:160]}")
                    continue

                res_json = res.json()
                task_id = res_json.get("data", {}).get("id") or res_json.get("id")
                if not task_id:
                    continue

                self._log("WaveSpeed", f"Task {task_id} queued. Polling for completion...")
                poll_url = f"https://api.wavespeed.ai/api/v3/predictions/{task_id}/result"
                start_t = time.time()
                while time.time() - start_t < 240:
                    time.sleep(5)
                    p_res = requests.get(poll_url, headers=headers, timeout=20)
                    if p_res.status_code == 200:
                        p_data = p_res.json().get("data", {})
                        status = str(p_data.get("status", "")).lower()
                        if status == "completed":
                            outputs = p_data.get("outputs") or []
                            if outputs:
                                vid_url = outputs[0]
                                local_mp4 = os.path.join(out_folder, f"ws_{task_id}.mp4")
                                v_res = requests.get(vid_url, stream=True, timeout=120)
                                with open(local_mp4, "wb") as out_f:
                                    for chunk in v_res.iter_content(chunk_size=8192):
                                        if chunk:
                                            out_f.write(chunk)
                                self._log("WaveSpeed", f"Saved animated clip: {local_mp4}")
                                return local_mp4
                        elif status in ["failed", "cancelled", "canceled", "timeout", "deleted"]:
                            self._log("WaveSpeed", f"Task {task_id} failed: {p_data.get('error')}")
                            break
            except Exception as e:
                self._log("WaveSpeed", f"{model_id} notice: {e}")

        return None

    def try_siliconflow_img2video(
        self,
        image_path: str,
        motion_prompt: str,
        output_dir: Optional[str] = None
    ) -> Optional[str]:
        """Animates a keyframe using SiliconFlow Video API (Wan2.2 / Wan2.1 I2V)."""
        api_key = self.get_siliconflow_key()
        if not api_key or not os.path.exists(image_path):
            return None

        out_folder = output_dir or os.path.join(settings.BASE_DIR, "storage", "visual_cache", "siliconflow_clips")
        os.makedirs(out_folder, exist_ok=True)

        ext = os.path.splitext(image_path)[1].lower()
        mime = "image/png" if ext == ".png" else "image/jpeg"
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        data_uri = f"data:{mime};base64,{b64}"

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        enhanced_prompt = motion_prompt.strip() or "gentle natural character movement, soft blinking, warm smile, smooth cinematic motion"

        for model_name in ["Wan-AI/Wan2.2-I2V-A14B", "Wan-AI/Wan2.1-I2V-14B-720P-Turbo", "Wan-AI/Wan2.1-I2V-14B-720P"]:
            try:
                self._log("SiliconFlow", f"Submitting I2V request with {model_name}...")
                res = requests.post(
                    "https://api.siliconflow.com/v1/video/submit",
                    headers=headers,
                    json={
                        "model": model_name,
                        "prompt": enhanced_prompt,
                        "image": data_uri
                    },
                    timeout=45
                )
                if res.status_code not in [200, 201, 202]:
                    self._log("SiliconFlow", f"{model_name} HTTP {res.status_code}: {res.text[:160]}")
                    continue

                req_id = res.json().get("requestId")
                if not req_id:
                    continue

                self._log("SiliconFlow", f"Job queued ({req_id}). Polling for completion...")
                start_t = time.time()
                while time.time() - start_t < 240:
                    time.sleep(6)
                    p_res = requests.post(
                        "https://api.siliconflow.com/v1/video/status",
                        headers=headers,
                        json={"requestId": req_id},
                        timeout=20
                    )
                    if p_res.status_code == 200:
                        p_json = p_res.json()
                        status = str(p_json.get("status", "")).lower()
                        if status == "succeeded":
                            results = p_json.get("results") or {}
                            videos = results.get("videos") or []
                            vid_url = videos[0].get("url") if videos else results.get("url")
                            if vid_url:
                                local_mp4 = os.path.join(out_folder, f"sf_{req_id}.mp4")
                                v_res = requests.get(vid_url, stream=True, timeout=120)
                                with open(local_mp4, "wb") as out_f:
                                    for chunk in v_res.iter_content(chunk_size=8192):
                                        if chunk:
                                            out_f.write(chunk)
                                self._log("SiliconFlow", f"Saved animated clip: {local_mp4}")
                                return local_mp4
                        elif status in ["failed", "error", "canceled"]:
                            self._log("SiliconFlow", f"Job {req_id} failed: {p_json.get('reason') or p_json.get('message')}")
                            break
            except Exception as e:
                self._log("SiliconFlow", f"{model_name} notice: {e}")

        return None

    def try_kie_img2video(
        self,
        image_path: str,
        motion_prompt: str,
        duration_sec: int = 5,
        output_dir: Optional[str] = None
    ) -> Optional[str]:
        """Animates a keyframe using Kie.ai API (Kling / Wan)."""
        api_key = self.get_kie_key()
        if not api_key or not os.path.exists(image_path):
            return None

        out_folder = output_dir or os.path.join(settings.BASE_DIR, "storage", "visual_cache", "kie_clips")
        os.makedirs(out_folder, exist_ok=True)

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }

        # Upload local image to Kie temporary file storage to get a reachable image_url
        ext = os.path.splitext(image_path)[1].lower()
        mime = "image/png" if ext == ".png" else "image/jpeg"
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        data_uri = f"data:{mime};base64,{b64}"

        image_url = None
        try:
            up_res = requests.post(
                "https://kieai.redpandaai.co/api/file-base64-upload",
                headers=headers,
                json={
                    "base64Data": data_uri,
                    "uploadPath": "miway-frames",
                    "fileName": os.path.basename(image_path)
                },
                timeout=30
            )
            if up_res.status_code == 200:
                up_json = up_res.json()
                image_url = up_json.get("data", {}).get("downloadUrl") or up_json.get("data", {}).get("fileUrl")
        except Exception as e:
            self._log("Kie.ai", f"File upload notice: {e}")

        if not image_url:
            image_url = data_uri

        enhanced_prompt = motion_prompt.strip() or "gentle natural character movement, soft blinking, warm smile, smooth cinematic motion"
        dur_str = "5" if duration_sec <= 6 else "10"

        for model_slug in ["kling-2.6/image-to-video", "wan/2-2-a14b-image-to-video-turbo"]:
            try:
                self._log("Kie.ai", f"Creating task with {model_slug}...")
                res = requests.post(
                    "https://api.kie.ai/api/v1/jobs/createTask",
                    headers=headers,
                    json={
                        "model": model_slug,
                        "input": {
                            "prompt": enhanced_prompt,
                            "image_url": image_url,
                            "duration": dur_str,
                            "aspect_ratio": "16:9"
                        }
                    },
                    timeout=45
                )
                res_json = res.json() if res.status_code == 200 else {}
                if res.status_code != 200 or res_json.get("code") != 200:
                    self._log("Kie.ai", f"{model_slug} HTTP {res.status_code}: {res.text[:160]}")
                    continue

                task_id = res_json.get("data", {}).get("taskId") or res_json.get("data", {}).get("id")
                if not task_id:
                    continue

                self._log("Kie.ai", f"Task {task_id} queued. Polling for completion...")
                start_t = time.time()
                while time.time() - start_t < 240:
                    time.sleep(5)
                    p_res = requests.get(
                        f"https://api.kie.ai/api/v1/jobs/recordInfo?taskId={task_id}",
                        headers=headers,
                        timeout=20
                    )
                    if p_res.status_code == 200:
                        p_data = p_res.json().get("data", {})
                        state = str(p_data.get("state", "")).lower()
                        if state == "success":
                            import json
                            r_json_raw = p_data.get("resultJson") or "{}"
                            r_obj = json.loads(r_json_raw) if isinstance(r_json_raw, str) else r_json_raw
                            urls = r_obj.get("resultUrls") or []
                            if urls:
                                local_mp4 = os.path.join(out_folder, f"kie_{task_id}.mp4")
                                v_res = requests.get(urls[0], stream=True, timeout=120)
                                with open(local_mp4, "wb") as out_f:
                                    for chunk in v_res.iter_content(chunk_size=8192):
                                        if chunk:
                                            out_f.write(chunk)
                                self._log("Kie.ai", f"Saved animated clip: {local_mp4}")
                                return local_mp4
                        elif state in ["fail", "failed", "error"]:
                            self._log("Kie.ai", f"Task {task_id} failed: {p_data.get('failMsg')}")
                            break
            except Exception as e:
                self._log("Kie.ai", f"{model_slug} notice: {e}")

        return None

    def try_magic_hour_img2video(
        self,
        image_path: str,
        motion_prompt: str,
        duration_sec: int = 5,
        output_dir: Optional[str] = None
    ) -> Optional[str]:
        """Animates a keyframe using Magic Hour SDK (ltx-2.5)."""
        api_key = self.get_magic_hour_key()
        if not api_key or not os.path.exists(image_path):
            return None

        out_folder = output_dir or os.path.join(settings.BASE_DIR, "storage", "visual_cache", "magic_hour_clips")
        os.makedirs(out_folder, exist_ok=True)
        enhanced_prompt = motion_prompt.strip() or "gentle natural character movement, soft blinking, warm smile, smooth cinematic motion"
        end_sec = float(min(10, max(3, int(duration_sec or 5))))

        try:
            from magic_hour import Client
            client = Client(token=api_key)
            self._log("MagicHour", "Uploading keyframe to Magic Hour...")
            uploaded_path = client.v1.files.upload_file(image_path)
            self._log("MagicHour", f"Generating I2V with model=ltx-2.5 (duration={end_sec}s)...")
            res = client.v1.image_to_video.generate(
                style={"prompt": enhanced_prompt},
                assets={"image_file_path": uploaded_path},
                end_seconds=end_sec,
                audio=False,
                model="ltx-2.5",
                resolution="480p",
                wait_for_completion=True,
                download_outputs=True,
                download_directory=out_folder,
            )
            downloaded = getattr(res, "downloaded_paths", None) or []
            for p in downloaded:
                if p and os.path.exists(p):
                    self._log("MagicHour", f"Saved animated clip: {p}")
                    return p
            # Fallback: check newest mp4 in out_folder
            mp4s = [os.path.join(out_folder, f) for f in os.listdir(out_folder) if f.lower().endswith(".mp4")]
            if mp4s:
                newest = sorted(mp4s, key=os.path.getmtime, reverse=True)[0]
                self._log("MagicHour", f"Saved animated clip: {newest}")
                return newest
        except Exception as e:
            self._log("MagicHour", f"Notice: {e}")

        return None

    def try_fal_img2video(
        self,
        image_path: str,
        motion_prompt: str,
        duration_sec: int = 5,
        output_dir: Optional[str] = None
    ) -> Optional[str]:
        """Animates a keyframe using Fal AI's MiniMax image-to-video model."""
        api_key = self.get_fal_key()
        if not api_key or not os.path.exists(image_path):
            return None

        out_folder = output_dir or os.path.join(settings.BASE_DIR, "storage", "visual_cache", "fal_clips")
        os.makedirs(out_folder, exist_ok=True)

        ext = os.path.splitext(image_path)[1].lower()
        mime = "image/png" if ext == ".png" else "image/jpeg"
        with open(image_path, "rb") as image_file:
            image_b64 = base64.b64encode(image_file.read()).decode("utf-8")

        headers = {
            "Authorization": f"Key {api_key}",
            "Content-Type": "application/json",
        }
        enhanced_prompt = motion_prompt.strip() or "gentle natural character movement, soft blinking, warm smile, smooth cinematic motion"
        payload = {
            "prompt": enhanced_prompt,
            "image_url": f"data:{mime};base64,{image_b64}",
        }

        try:
            self._log("Fal AI", "Submitting MiniMax image-to-video request...")
            submit_res = requests.post(
                "https://queue.fal.run/fal-ai/minimax-video/image-to-video",
                headers=headers,
                json=payload,
                timeout=60,
            )
            if submit_res.status_code not in [200, 201, 202]:
                self._log("Fal AI", f"Submit HTTP {submit_res.status_code}: {submit_res.text[:180]}")
                return None

            submit_data = submit_res.json()
            request_id = submit_data.get("request_id")
            status_url = submit_data.get("status_url")
            result_url = submit_data.get("response_url")
            if not status_url:
                self._log("Fal AI", f"No status URL returned: {submit_data}")
                return None

            start_time = time.time()
            while time.time() - start_time < 600:
                time.sleep(5)
                status_res = requests.get(
                    status_url,
                    headers={"Authorization": f"Key {api_key}"},
                    timeout=30,
                )
                if status_res.status_code != 200:
                    self._log("Fal AI", f"Status HTTP {status_res.status_code}: {status_res.text[:120]}")
                    continue

                status_data = status_res.json()
                status = str(status_data.get("status", "")).upper()
                if status == "COMPLETED":
                    break
                if status in ["FAILED", "ERROR", "CANCELED", "CANCELLED"]:
                    self._log("Fal AI", f"Request {request_id or 'unknown'} failed: {status_data}")
                    return None
            else:
                self._log("Fal AI", f"Request {request_id or 'unknown'} timed out.")
                return None

            if not result_url:
                result_url = status_url.replace("/status", "")
            result_res = requests.get(
                result_url,
                headers={"Authorization": f"Key {api_key}"},
                timeout=60,
            )
            if result_res.status_code != 200:
                self._log("Fal AI", f"Result HTTP {result_res.status_code}: {result_res.text[:180]}")
                return None

            result_data = result_res.json()
            video = result_data.get("video") or {}
            video_url = video.get("url") if isinstance(video, dict) else None
            if not video_url:
                video_url = result_data.get("video_url")
            if not video_url:
                videos = result_data.get("videos") or []
                if videos and isinstance(videos[0], dict):
                    video_url = videos[0].get("url")
            if not video_url:
                self._log("Fal AI", f"No video URL in result: {result_data}")
                return None

            local_mp4 = os.path.join(out_folder, f"fal_{request_id or int(time.time() * 1000)}.mp4")
            video_res = requests.get(video_url, stream=True, timeout=180)
            if video_res.status_code != 200:
                self._log("Fal AI", f"Download HTTP {video_res.status_code}")
                return None
            with open(local_mp4, "wb") as output_file:
                for chunk in video_res.iter_content(chunk_size=8192):
                    if chunk:
                        output_file.write(chunk)

            self._log("Fal AI", f"Saved animated clip: {local_mp4}")
            return local_mp4
        except Exception as e:
            self._log("Fal AI", f"Notice: {e}")
            return None

    def try_magic_hour_talking_avatar(
        self,
        image_path: str,
        audio_path: str,
        duration_sec: float = 5.0,
        output_dir: Optional[str] = None
    ) -> Optional[str]:
        """Animates a presenter/avatar image with audio-synced lip movement via Magic Hour ai_talking_photo."""
        api_key = self.get_magic_hour_key()
        if not api_key or not os.path.exists(image_path) or not os.path.exists(audio_path):
            return None

        out_folder = output_dir or os.path.join(settings.BASE_DIR, "storage", "visual_cache", "magic_hour_avatar_clips")
        os.makedirs(out_folder, exist_ok=True)
        end_sec = float(max(1.0, min(60.0, float(duration_sec or 5.0))))

        try:
            from magic_hour import Client
            client = Client(token=api_key)
            self._log("MagicHour-Avatar", f"Generating lip-synced talking avatar (duration={end_sec:.1f}s)...")
            res = client.v1.ai_talking_photo.generate(
                assets={
                    "image_file_path": image_path,
                    "audio_file_path": audio_path,
                },
                start_seconds=0.0,
                end_seconds=end_sec,
                resolution="720p",
                wait_for_completion=True,
                download_outputs=True,
                download_directory=out_folder,
            )
            downloaded = getattr(res, "downloaded_paths", None) or []
            for p in downloaded:
                if p and os.path.exists(p):
                    self._log("MagicHour-Avatar", f"Saved lip-synced avatar clip: {p}")
                    return p
            mp4s = [os.path.join(out_folder, f) for f in os.listdir(out_folder) if f.lower().endswith(".mp4")]
            if mp4s:
                newest = sorted(mp4s, key=os.path.getmtime, reverse=True)[0]
                self._log("MagicHour-Avatar", f"Saved lip-synced avatar clip: {newest}")
                return newest
        except Exception as e:
            self._log("MagicHour-Avatar", f"Notice: {e}")

        return None


video_providers_service = VideoProvidersService()
