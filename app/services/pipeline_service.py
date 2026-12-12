import os
import re
import time
import uuid
import base64
from typing import Dict, Any, Optional
from app.core.config import settings
from app.agents import (
    voice_agent,
    music_agent,
    video_agent
)
from app.services.video_service import video_service
from app.services.tts_service import tts_service

# In-memory Job registry
JOBS: Dict[str, Dict[str, Any]] = {}

class PipelineService:
    @classmethod
    def get_job(cls, job_id: str) -> Optional[Dict[str, Any]]:
        return JOBS.get(job_id)

    @classmethod
    def create_custom_job(cls, custom_config: Dict[str, Any]) -> str:
        job_id = str(uuid.uuid4())[:8]
        JOBS[job_id] = {
            "job_id": job_id,
            "title": custom_config.get("title", ""),
            "voice": custom_config.get("voice", "Reference Voice Clone (100% Match)"),
            "background_music": custom_config.get("background_music", "inspiring_educational"),
            "design_style": custom_config.get("design_style", "pixar_3d"),
            "custom_config": custom_config,
            "status": "QUEUED",
            "progress_pct": 0,
            "step_message": "Production job queued with multi-agent pipeline...",
            "output_path": None,
            "download_url": None,
            "error": None
        }
        return job_id

    @classmethod
    def run_custom_pipeline(cls, job_id: str):
        job = JOBS.get(job_id)
        if not job:
            return

        try:
            custom_data = job.get("custom_config", {})
            voice = custom_data.get("voice", "Reference Voice Clone (100% Match)")
            music_track = custom_data.get("background_music", "inspiring_educational")
            subtitle_font = custom_data.get("subtitle_font", "Arial")
            subtitle_style = custom_data.get("subtitle_style", "clean_white")
            selected_avatar = custom_data.get("selected_avatar") or {}
            project_lang = custom_data.get("language") or "en"

            # Get user storyboard scenes
            scenes = custom_data.get("scenes") or custom_data.get("demonstration_scenes") or []
            if not scenes:
                raise ValueError("No storyboard scenes found to render. Please generate and approve a storyboard first.")

            job["status"] = "PROCESSING"
            job["progress_pct"] = 10
            job["step_message"] = f"[DirectorAgent] Starting 1080p production for {len(scenes)} scenes..."

            work_dir = os.path.join(settings.TEMP_DIR, f"custom_{job_id}_{int(time.time())}")
            os.makedirs(work_dir, exist_ok=True)

            clips = []
            speaker_voice_map: Dict[str, str] = {}
            total_scenes = len(scenes)

            for idx, scene in enumerate(scenes):
                s_num = idx + 1
                s_title = scene.get("title") or f"Scene {s_num}"
                narration = scene.get("narration") or ""
                subtitle = scene.get("subtitle") or narration
                raw_img = scene.get("image_path") or scene.get("preview_url") or ""
                motion_prompt = scene.get("motion_prompt") or ""
                motion_style = scene.get("motion_style") or "none"
                explicit_scene_voice = (scene.get("voice") or "").strip()
                scene_voice = explicit_scene_voice or voice
                if not explicit_scene_voice and scene.get("is_avatar") and selected_avatar.get("gender"):
                    scene_voice = tts_service.resolve_presenter_voice(
                        selected_avatar.get("gender"),
                        scene_voice,
                        language=project_lang,
                    )

                progress_val = 15 + int((idx / total_scenes) * 70)
                job["progress_pct"] = progress_val
                job["step_message"] = f"[VoiceAgent & VideoAgent] Rendering Scene {s_num}/{total_scenes}: {s_title}..."

                # 1. VoiceAgent: Synthesizes Speech Narration (supports per-scene voice & multi-speaker lines)
                raw_speech_path = os.path.join(work_dir, f"speech_raw_{s_num}.mp3")
                voice_agent.synthesize_speech(
                    narration,
                    raw_speech_path,
                    voice=scene_voice,
                    speaker_voice_map=speaker_voice_map
                )

                # 2. MusicAgent: Mixes Background Music with Audio Ducking
                audio_path = os.path.join(work_dir, f"audio_{s_num}.mp3")
                music_agent.mix_and_duck(
                    voice_audio_path=raw_speech_path,
                    music_track_id=music_track,
                    output_audio_path=audio_path,
                    ducking_volume=0.22
                )

                # Resolve image path (supports local path, /static/uploads URL, or base64 data URI)
                resolved_img = None
                img_candidates = [raw_img, scene.get("preview_url") or ""]
                for cand in img_candidates:
                    if not cand or not isinstance(cand, str):
                        continue
                    if cand.startswith("data:image/") and ";base64," in cand:
                        try:
                            header, b64_data = cand.split(";base64,", 1)
                            ext_match = re.search(r'data:image/([a-zA-Z0-9]+)', header)
                            ext = (ext_match.group(1).lower() if ext_match else "jpg").replace("jpeg", "jpg")
                            save_name = f"custom_upload_{job_id}_{s_num}_{int(time.time() * 1000)}.{ext}"
                            save_path = os.path.join(settings.UPLOADS_DIR, save_name)
                            with open(save_path, "wb") as f:
                                f.write(base64.b64decode(b64_data))
                            resolved_img = save_path
                            break
                        except Exception as dec_err:
                            print(f"[PipelineService] Failed to decode base64 image on scene {s_num}: {dec_err}")
                    else:
                        clean_name = os.path.basename(cand.replace("\\", "/"))
                        candidate = os.path.join(settings.UPLOADS_DIR, clean_name)
                        avatar_candidate = os.path.join(settings.BASE_DIR, "app", "assets", "avatars", clean_name)
                        if os.path.isabs(cand) and os.path.exists(cand):
                            resolved_img = cand
                            break
                        elif os.path.exists(candidate):
                            resolved_img = candidate
                            break
                        elif os.path.exists(avatar_candidate):
                            resolved_img = avatar_candidate
                            break
                        elif os.path.exists(cand):
                            resolved_img = cand
                            break

                if not resolved_img or not os.path.exists(resolved_img):
                    raise ValueError(f"Scene {s_num} ('{s_title}') is missing its image. Please generate keyframes or upload an image for this scene.")

                clip_path = os.path.join(work_dir, f"clip_{s_num}.mp4")
                speaker_name = scene.get("speaker_name") or scene.get("name_card") or ""
                is_avatar_scene = bool(scene.get("is_avatar", False))

                # 3. VideoAgent: Produces Animated Video Clip with Subtitles & Speaker Badge
                clip_info = video_agent.animate_or_motion_clip(
                    image_path=resolved_img or "",
                    audio_path=audio_path,
                    motion_prompt=motion_prompt,
                    motion_style=motion_style,
                    subtitle_text=subtitle,
                    narration=narration,
                    output_clip_path=clip_path,
                    scene_title=s_title,
                    scene_index=idx,
                    speaker_name=speaker_name,
                    subtitle_font=subtitle_font,
                    subtitle_style=subtitle_style,
                    is_avatar=is_avatar_scene
                )

                clips.append(clip_path)

            job["progress_pct"] = 90
            job["step_message"] = f"[VideoAgent] Assembling {total_scenes} scenes into 1080p Full HD MP4..."

            out_filename = f"video_{job_id}.mp4"
            final_out_path = os.path.join(settings.OUTPUTS_DIR, out_filename)
            video_agent.assemble_full_video(clips, final_out_path)

            # Persist title & thumbnail metadata for Created Videos gallery
            try:
                import json
                meta_path = os.path.join(settings.STORAGE_DIR, "created_videos.json")
                meta = {}
                if os.path.exists(meta_path):
                    with open(meta_path, "r", encoding="utf-8") as mf:
                        meta = json.load(mf)
                first_thumb = ""
                if scenes and isinstance(scenes[0], dict):
                    p_url = scenes[0].get("preview_url") or ""
                    i_path = scenes[0].get("image_path") or ""
                    if p_url:
                        first_thumb = p_url
                    elif i_path and os.path.exists(i_path):
                        first_thumb = f"/static/uploads/{os.path.basename(i_path)}"
                meta[out_filename] = {
                    "title": (custom_data.get("title") or "").strip() or f"MIWAY Video ({job_id})",
                    "scene_count": total_scenes,
                    "created_at": time.time(),
                    "thumbnail_url": first_thumb
                }
                with open(meta_path, "w", encoding="utf-8") as mf:
                    json.dump(meta, mf, indent=2)
            except Exception as meta_err:
                print(f"[PipelineService] Metadata save notice: {meta_err}")

            job["status"] = "COMPLETED"
            job["progress_pct"] = 100
            job["step_message"] = f"Video complete! All {total_scenes} scenes produced with multi-agent orchestration, ducked music & synced subtitles."
            job["output_path"] = final_out_path
            job["output_filename"] = out_filename
            job["download_url"] = f"/api/v1/videos/download/{out_filename}"

        except Exception as e:
            job["status"] = "FAILED"
            job["error"] = str(e)
            job["step_message"] = f"Production failed: {str(e)}"

pipeline_service = PipelineService()
