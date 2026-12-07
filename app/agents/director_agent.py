import os
import time
import json
from typing import Dict, Any, List, Optional
from app.core.config import settings
from app.agents.script_agent import script_agent
from app.agents.design_agent import design_agent
from app.agents.image_agent import image_agent
from app.agents.voice_agent import voice_agent
from app.agents.music_agent import music_agent
from app.agents.video_agent import video_agent

PROJECT_INPUT_JSON = os.path.join(settings.STORAGE_DIR, "project_input.json")

class DirectorAgent:
    """
    Master Production Director Agent:
    Orchestrates the entire AI video generation pipeline by delegating tasks to:
      1. ScriptAgent   -> Ingests PDF/Script/Prompt, segments scenes & narration
      2. DesignAgent   -> Applies visual art styles, character design, environment
      3. ImageAgent    -> Renders 16:9 images using FLUX cloud/fallback
      4. VoiceAgent    -> Manages reference audio uploads, cloning, and Edge-TTS synthesis
      5. MusicAgent    -> Curates ambient music and applies audio ducking
      6. VideoAgent    -> Handles character facial animation, camera motion, and 1080p assembly
    """

    def create_autonomous_storyboard(
        self,
        input_mode: str,
        topic_prompt: Optional[str] = None,
        script_text: Optional[str] = None,
        file_bytes: Optional[bytes] = None,
        filename: Optional[str] = None,
        live_url: Optional[str] = None,
        chapter_topic: Optional[str] = None,
        target_audience: Optional[str] = None,
        design_style: str = "pixar_3d",
        custom_character: Optional[str] = None,
        custom_environment: Optional[str] = None,
        custom_design_prompt: Optional[str] = None,
        voice: str = "Reference Voice Clone (100% Match)",
        background_music: str = "inspiring_educational",
        target_duration: int = 120,
        generate_images: bool = False,
        language: str = "en",
        narration_mode: str = "presenter_plus_visuals",
        selected_avatar: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Stage 1: Autonomous creation flow via LangGraph (Script -> Design -> Image -> VisionCritic loop)
        with SQLite checkpointing up to the interactive approval board.
        """
        from app.graphs.storyboard_graph import run_storyboard_graph

        n_mode_norm = (narration_mode or "presenter_plus_visuals").strip().lower()
        thread_id = f"sb_{int(time.time() * 1000)}"
        print(f"[DirectorAgent] Starting LangGraph creation (thread={thread_id}, style='{design_style}', duration={target_duration}s)...")

        graph_state = run_storyboard_graph(
            initial_state={
                "input_mode": input_mode,
                "topic_prompt": topic_prompt,
                "script_text": script_text,
                "file_bytes": file_bytes,
                "filename": filename,
                "live_url": live_url,
                "chapter_topic": chapter_topic,
                "target_audience": target_audience,
                "design_style": design_style or "pixar_3d",
                "custom_character": custom_character,
                "custom_environment": custom_environment,
                "custom_design_prompt": custom_design_prompt,
                "target_duration": target_duration,
                "generate_images": generate_images,
                "language": language,
                "narration_mode": n_mode_norm,
                "selected_avatar": selected_avatar,
                "max_retries": 2,
            },
            thread_id=thread_id,
        )

        script_output = graph_state["script_output"]
        scenes_with_images = graph_state["designed_scenes"]
        project_title = script_output["title"]
        introduction = script_output.get("introduction", "")
        est_total = script_output.get("estimated_total_duration", target_duration)

        lang_norm = (language or "en").strip().lower()
        default_sub_font = "Nirmala UI" if lang_norm in ("ta", "tamil", "bilingual", "ta-en", "tanglish") else "Arial"

        # Apply selected presenter avatar ONLY to Intro (first) and Outro (last) scenes in presenter_plus_visuals mode;
        # in pure voiceover mode, ensure no scenes have is_avatar enabled.
        if n_mode_norm == "presenter_plus_visuals" and selected_avatar and scenes_with_images:
            last_idx = len(scenes_with_images) - 1
            for idx, s in enumerate(scenes_with_images):
                if idx == 0 or (last_idx > 0 and idx == last_idx):
                    s["is_avatar"] = True
                    s["image_path"] = selected_avatar.get("local_path", "")
                    s["preview_url"] = selected_avatar.get("preview_url", "")
                    s["speaker_name"] = selected_avatar.get("name", s.get("speaker_name", ""))
                    s["image_history"] = [{
                        "preview_url": selected_avatar.get("preview_url", ""),
                        "image_path": selected_avatar.get("local_path", ""),
                        "image_prompt": s.get("image_prompt", ""),
                        "label": f"Presenter: {selected_avatar.get('name', 'Avatar')}",
                        "timestamp": time.time()
                    }]
                else:
                    s["is_avatar"] = False
        else:
            for s in scenes_with_images:
                s["is_avatar"] = False

        # 4. Save to project_input.json for persistent state
        project_config = {
            "title": project_title,
            "introduction": introduction,
            "language": lang_norm,
            "narration_mode": n_mode_norm,
            "selected_avatar": selected_avatar if n_mode_norm == "presenter_plus_visuals" else None,
            "target_duration": target_duration,
            "target_audience": target_audience or "Middle School (Grade 6-8)",
            "estimated_total_duration": est_total,
            "voice": voice,
            "background_music": background_music,
            "design_style": design_style,
            "subtitle_font": default_sub_font,
            "subtitle_style": "clean_white",
            "custom_character": custom_character or "",
            "custom_environment": custom_environment or "",
            "scenes": scenes_with_images
        }
        try:
            with open(PROJECT_INPUT_JSON, "w", encoding="utf-8") as f:
                json.dump(project_config, f, indent=2)
        except Exception as e:
            print(f"[DirectorAgent] Error persisting project_input.json: {e}")

        return project_config

    def regenerate_scene_visual(self, scene_index: int, custom_prompt: str) -> Dict[str, Any]:
        """Delegates image regeneration to ImageAgent with prompt clarification + VisionCritic self-correction."""
        from app.agents.vision_critic_agent import vision_critic_agent

        clarified_prompt = design_agent._disambiguate_and_clarify_visual(custom_prompt)
        img_res = image_agent.regenerate_scene_image(scene_index, clarified_prompt)

        # Look up expected characters/narration for Vision QA
        expected_chars = []
        scene_narration = ""
        if os.path.exists(PROJECT_INPUT_JSON):
            try:
                with open(PROJECT_INPUT_JSON, "r", encoding="utf-8") as f:
                    pdata = json.load(f)
                for s in pdata.get("scenes", []):
                    if s.get("scene_number") == scene_index:
                        expected_chars = s.get("characters_present") or []
                        scene_narration = s.get("narration") or ""
                        break
            except Exception:
                pass

        # Run Vision Critic QA and auto-retry once if a character/fault is flagged (non-fatal if retry fails)
        if img_res.get("local_path") and os.path.exists(img_res["local_path"]):
            try:
                qa = vision_critic_agent.inspect_scene(
                    image_path=img_res["local_path"],
                    visual_action=clarified_prompt,
                    characters_present=expected_chars,
                    narration=scene_narration,
                    scene_number=scene_index,
                )
                if not qa.get("passed", True) and qa.get("fix_instruction"):
                    print(f"[VisionCritic] Auto-correcting Scene {scene_index}: {qa['reason']}")
                    retry_prompt = f"{qa['fix_instruction']}. {clarified_prompt}"
                    try:
                        retry_res = image_agent.regenerate_scene_image(scene_index, retry_prompt)
                        if retry_res and retry_res.get("local_path") and os.path.exists(retry_res["local_path"]):
                            clarified_prompt = retry_prompt
                            img_res = retry_res
                            qa = vision_critic_agent.inspect_scene(
                                image_path=img_res["local_path"],
                                visual_action=clarified_prompt,
                                characters_present=expected_chars,
                                narration=scene_narration,
                                scene_number=scene_index,
                            )
                    except Exception as retry_err:
                        print(f"[VisionCritic] Auto-retry skipped on Scene {scene_index} (keeping first valid image): {retry_err}")
                img_res["vision_qa"] = qa
            except Exception as qa_err:
                print(f"[VisionCritic] QA skipped on Scene {scene_index}: {qa_err}")

        # Update in project_input.json
        image_history = []
        if os.path.exists(PROJECT_INPUT_JSON):
            try:
                with open(PROJECT_INPUT_JSON, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for s in data.get("scenes", []):
                    if s.get("scene_number") == scene_index:
                        # Initialize or read history
                        if "image_history" not in s or not isinstance(s["image_history"], list):
                            s["image_history"] = []
                        # Ensure current image is in history before changing
                        if s.get("preview_url") and not any(h.get("preview_url") == s.get("preview_url") for h in s["image_history"]):
                            s["image_history"].append({
                                "preview_url": s["preview_url"],
                                "image_path": s.get("image_path", ""),
                                "image_prompt": s.get("image_prompt", ""),
                                "label": f"Version {len(s['image_history']) + 1}",
                                "timestamp": time.time()
                            })
                        # Add newly regenerated version
                        new_item = {
                            "preview_url": img_res["preview_url"],
                            "image_path": img_res["local_path"],
                            "image_prompt": clarified_prompt,
                            "label": f"Version {len(s['image_history']) + 1}",
                            "timestamp": time.time()
                        }
                        s["image_history"].append(new_item)
                        image_history = s["image_history"]
                        s["image_path"] = img_res["local_path"]
                        s["preview_url"] = img_res["preview_url"]
                        s["image_prompt"] = clarified_prompt
                        s["image_provider"] = img_res["provider"]
                        s["image_error"] = None
                with open(PROJECT_INPUT_JSON, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
            except Exception as e:
                print(f"[DirectorAgent] Error updating project_input.json: {e}")

        img_res["image_history"] = image_history
        return img_res

director_agent = DirectorAgent()
