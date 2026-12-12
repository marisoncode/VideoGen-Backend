import os
from typing import List, Dict, Any, Optional
from app.services.video_service import video_service
from app.services.replicate_service import replicate_service
from app.services.video_providers_service import video_providers_service

class VideoAgent:
    """
    Dedicated Video Animation & Assembly Agent with Interconnected Multi-Provider Failover:
    1. WaveSpeed AI (Wan 2.1 / LTX-Video)
    2. Kie.ai (Kling 2.6 / Wan 2.2)
    3. SiliconFlow (Wan 2.2 / Wan 2.1 I2V)
    4. deAPI (LTX-2.5 22B / MiniMax H3)
    5. LTX API (api.ltx.video)
    6. Magic Hour (ltx-2.5)
    7. Replicate (LTX-Video)
    8. FFmpeg 1080p Camera Motion (0-credit local failsafe)
    """

    def animate_or_motion_clip(
        self,
        image_path: str,
        audio_path: str,
        motion_prompt: str,
        motion_style: str,
        subtitle_text: str,
        narration: str,
        output_clip_path: str,
        scene_title: str,
        scene_index: int = 0,
        speaker_name: Optional[str] = None,
        subtitle_font: str = "Arial",
        subtitle_style: str = "clean_white",
        is_avatar: bool = False
    ) -> Dict[str, Any]:
        """
        Produces an individual animated 1080p video clip synchronized with audio narration and subtitles.
        """
        dur = video_service.get_audio_duration(audio_path)
        animation_clip = None
        method_used = "camera_motion"

        # 0. If this is an Avatar / Presenter scene, prioritize audio-synced Talking Avatar lip-sync
        if is_avatar and image_path and audio_path and video_providers_service.is_magic_hour_configured():
            try:
                avatar_clip = video_providers_service.try_magic_hour_talking_avatar(
                    image_path=image_path,
                    audio_path=audio_path,
                    duration_sec=dur
                )
                if avatar_clip and os.path.exists(avatar_clip):
                    animation_clip = avatar_clip
                    method_used = "magic_hour_talking_avatar"
            except Exception as e:
                print(f"[VideoAgent] Talking Avatar notice on scene {scene_index + 1}: {e}")

        # 1. Try WaveSpeed AI if configured
        if not animation_clip and image_path and motion_prompt and video_providers_service.is_wavespeed_configured():
            try:
                ws_clip = video_providers_service.try_wavespeed_img2video(
                    image_path=image_path,
                    motion_prompt=motion_prompt,
                    duration_sec=int(dur)
                )
                if ws_clip and os.path.exists(ws_clip):
                    animation_clip = ws_clip
                    method_used = "wavespeed_video_animation"
            except Exception as e:
                print(f"[VideoAgent] WaveSpeed animation notice on scene {scene_index + 1}: {e}")

        # 2. Try Kie.ai (Kling 2.6 / Wan 2.2) if configured
        if not animation_clip and image_path and motion_prompt and video_providers_service.is_kie_configured():
            try:
                kie_clip = video_providers_service.try_kie_img2video(
                    image_path=image_path,
                    motion_prompt=motion_prompt,
                    duration_sec=int(dur)
                )
                if kie_clip and os.path.exists(kie_clip):
                    animation_clip = kie_clip
                    method_used = "kie_video_animation"
            except Exception as e:
                print(f"[VideoAgent] Kie.ai animation notice on scene {scene_index + 1}: {e}")

        # 3. Try SiliconFlow (Wan 2.2 / Wan 2.1) if configured
        if not animation_clip and image_path and motion_prompt and video_providers_service.is_siliconflow_configured():
            try:
                sf_clip = video_providers_service.try_siliconflow_img2video(
                    image_path=image_path,
                    motion_prompt=motion_prompt
                )
                if sf_clip and os.path.exists(sf_clip):
                    animation_clip = sf_clip
                    method_used = "siliconflow_video_animation"
            except Exception as e:
                print(f"[VideoAgent] SiliconFlow animation notice on scene {scene_index + 1}: {e}")

        # 3. Try deAPI (LTX-2.5 22B / MiniMax H3) if configured
        if not animation_clip and image_path and motion_prompt and video_providers_service.is_deapi_configured():
            try:
                deapi_clip = video_providers_service.try_deapi_img2video(
                    image_path=image_path,
                    motion_prompt=motion_prompt,
                    duration_sec=int(dur)
                )
                if deapi_clip and os.path.exists(deapi_clip):
                    animation_clip = deapi_clip
                    method_used = "deapi_video_animation"
            except Exception as e:
                print(f"[VideoAgent] deAPI animation notice on scene {scene_index + 1}: {e}")

        # 2. Try LTX API (api.ltx.video) if configured
        if not animation_clip and image_path and motion_prompt and video_providers_service.is_ltx_configured():
            try:
                ltx_clip = video_providers_service.try_ltx_img2video(
                    image_path=image_path,
                    motion_prompt=motion_prompt,
                    duration_sec=int(dur)
                )
                if ltx_clip and os.path.exists(ltx_clip):
                    animation_clip = ltx_clip
                    method_used = "ltx_video_animation"
            except Exception as e:
                print(f"[VideoAgent] LTX API notice on scene {scene_index + 1}: {e}")

        # 6. Try Magic Hour (ltx-2.5) if configured
        if not animation_clip and image_path and motion_prompt and video_providers_service.is_magic_hour_configured():
            try:
                mh_clip = video_providers_service.try_magic_hour_img2video(
                    image_path=image_path,
                    motion_prompt=motion_prompt,
                    duration_sec=int(dur)
                )
                if mh_clip and os.path.exists(mh_clip):
                    animation_clip = mh_clip
                    method_used = "magic_hour_video_animation"
            except Exception as e:
                print(f"[VideoAgent] Magic Hour animation notice on scene {scene_index + 1}: {e}")

        # Fal AI (MiniMax Image-to-Video)
        if not animation_clip and image_path and motion_prompt and video_providers_service.is_fal_configured():
            try:
                fal_clip = video_providers_service.try_fal_img2video(
                    image_path=image_path,
                    motion_prompt=motion_prompt,
                    duration_sec=int(dur)
                )
                if fal_clip and os.path.exists(fal_clip):
                    animation_clip = fal_clip
                    method_used = "fal_minimax_video_animation"
            except Exception as e:
                print(f"[VideoAgent] Fal AI animation notice on scene {scene_index + 1}: {e}")

        # 7. Try Replicate LTX-Video if configured
        if not animation_clip and image_path and motion_prompt and replicate_service.is_configured():
            try:
                replicate_clip = replicate_service.animate_character(
                    image_path=image_path,
                    motion_prompt=motion_prompt,
                    audio_path=audio_path,
                    duration_sec=int(dur)
                )
                if replicate_clip and os.path.exists(replicate_clip):
                    animation_clip = replicate_clip
                    method_used = "replicate_facial_animation"
            except Exception as e:
                print(f"[VideoAgent] Replicate animation notice on scene {scene_index + 1}: {e}")
                animation_clip = None

        # 3. Render final clip
        if animation_clip and os.path.exists(animation_clip):
            video_service.render_motion_clip(
                video_source_path=animation_clip,
                audio_path=audio_path,
                subtitle_text=subtitle_text,
                output_clip_path=output_clip_path,
                header_title=scene_title,
                narration=narration,
                speaker_name=speaker_name,
                subtitle_font=subtitle_font,
                subtitle_style=subtitle_style
            )
        elif image_path and os.path.exists(image_path):
            video_service.render_image_audio_clip(
                image_path=image_path,
                audio_path=audio_path,
                subtitle_text=subtitle_text,
                output_clip_path=output_clip_path,
                narration=narration,
                speaker_name=speaker_name,
                motion_style=motion_style or "none",
                scene_index=scene_index,
                subtitle_font=subtitle_font,
                subtitle_style=subtitle_style
            )
        else:
            raise ValueError(f"Scene {scene_index + 1} image is missing or invalid ({image_path}). A dedicated image is required to render the video.")

        return {
            "clip_path": output_clip_path,
            "method": method_used,
            "duration": dur
        }

    def assemble_full_video(self, clip_paths: List[str], output_path: str) -> str:
        """Assembles all scene clips into a single 1080p MP4."""
        return video_service.assemble_full_video(clip_paths, output_path)

video_agent = VideoAgent()
