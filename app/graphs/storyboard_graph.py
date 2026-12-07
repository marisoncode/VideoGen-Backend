import os
import time
import sqlite3
from typing import TypedDict, Dict, Any, List, Optional
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite import SqliteSaver

from app.core.config import settings
from app.agents.script_agent import script_agent
from app.agents.design_agent import design_agent
from app.agents.image_agent import image_agent
from app.agents.vision_critic_agent import vision_critic_agent

CHECKPOINT_DB_PATH = os.path.join(settings.STORAGE_DIR, "langgraph_checkpoints.db")


class StoryboardState(TypedDict, total=False):
    # Inputs
    input_mode: str
    topic_prompt: Optional[str]
    script_text: Optional[str]
    file_bytes: Optional[bytes]
    filename: Optional[str]
    live_url: Optional[str]
    chapter_topic: Optional[str]
    target_audience: Optional[str]
    design_style: str
    custom_character: Optional[str]
    custom_environment: Optional[str]
    custom_design_prompt: Optional[str]
    target_duration: int
    generate_images: bool
    language: str
    narration_mode: str
    selected_avatar: Optional[Dict[str, Any]]

    # Intermediate & Output state
    script_output: Dict[str, Any]
    designed_scenes: List[Dict[str, Any]]
    qa_results: Dict[int, Dict[str, Any]]
    retry_counts: Dict[int, int]
    max_retries: int


def _is_presenter_slot(idx: int, total: int, n_mode: str, selected_avatar: Optional[Dict[str, Any]]) -> bool:
    return bool(
        n_mode == "presenter_plus_visuals"
        and selected_avatar
        and total >= 2
        and (idx == 0 or idx == total - 1)
    )


def script_node(state: StoryboardState) -> Dict[str, Any]:
    """Node 1: Generates structured multi-character storyboard scenes via ScriptAgent."""
    if state.get("script_output") and state["script_output"].get("scenes"):
        return {}

    script_output = script_agent.process_input(
        input_mode=state.get("input_mode", "prompt"),
        topic_prompt=state.get("topic_prompt"),
        script_text=state.get("script_text"),
        file_bytes=state.get("file_bytes"),
        filename=state.get("filename"),
        live_url=state.get("live_url"),
        chapter_topic=state.get("chapter_topic"),
        target_audience=state.get("target_audience"),
        target_duration=state.get("target_duration", 120),
        language=state.get("language", "en"),
        narration_mode=state.get("narration_mode", "presenter_plus_visuals"),
        selected_avatar=state.get("selected_avatar"),
    )
    return {
        "script_output": script_output,
        "qa_results": state.get("qa_results") or {},
        "retry_counts": state.get("retry_counts") or {},
    }


def design_node(state: StoryboardState) -> Dict[str, Any]:
    """
    Node 2: Applies visual art direction via DesignAgent.
    On retry loops from VisionCriticAgent, injects the critic's fix_instruction into
    failed scenes and clears their stale image so ImageAgent regenerates only those scenes.
    """
    script_output = state["script_output"]
    raw_scenes = script_output["scenes"]
    n_mode = (state.get("narration_mode") or "presenter_plus_visuals").strip().lower()
    selected_avatar = state.get("selected_avatar")
    qa_results = state.get("qa_results") or {}
    existing_designed = state.get("designed_scenes") or []

    # First pass: run full DesignAgent pass on raw_scenes
    if not existing_designed:
        designed_scenes = design_agent.design_scenes(
            scenes=[dict(s) for s in raw_scenes],
            style_id=state.get("design_style") or "pixar_3d",
            custom_character=state.get("custom_character"),
            custom_environment=state.get("custom_environment"),
            custom_design_prompt=state.get("custom_design_prompt"),
            character_profiles=script_output.get("character_profiles"),
            primary_setting=script_output.get("primary_setting"),
            narration_mode=n_mode,
            selected_avatar=selected_avatar,
        )
        for idx, ds in enumerate(designed_scenes):
            if idx < len(raw_scenes):
                for k in ("estimated_duration", "concept_summary", "source_reference"):
                    if k in raw_scenes[idx]:
                        ds[k] = raw_scenes[idx][k]
            ds.setdefault("preview_url", None)
            ds.setdefault("image_path", "")
            ds.setdefault("image_history", [])
        return {"designed_scenes": designed_scenes}

    # Retry pass: refine prompts ONLY for scenes that failed Vision QA
    updated_scenes = [dict(s) for s in existing_designed]
    for s in updated_scenes:
        s_num = int(s.get("scene_number", 0))
        qa = qa_results.get(s_num)
        if qa and qa.get("passed") is False:
            fix = (qa.get("fix_instruction") or "").strip()
            if fix and fix.lower() not in (s.get("image_prompt") or "").lower():
                s["image_prompt"] = f"{fix}. {s.get('image_prompt', '')}".strip()
                s["visual_action"] = f"{fix}. {s.get('visual_action', '')}".strip()
            # Clear image_path/preview_url so image_node regenerates this scene
            s["image_path"] = ""
            s["preview_url"] = None

    return {"designed_scenes": updated_scenes}


def image_node(state: StoryboardState) -> Dict[str, Any]:
    """Node 3: Renders images for scenes lacking a valid image (when generate_images=True)."""
    scenes = [dict(s) for s in (state.get("designed_scenes") or [])]
    if not state.get("generate_images", False):
        return {"designed_scenes": scenes}

    n_mode = (state.get("narration_mode") or "presenter_plus_visuals").strip().lower()
    selected_avatar = state.get("selected_avatar")
    total = len(scenes)

    for idx, s in enumerate(scenes):
        if _is_presenter_slot(idx, total, n_mode, selected_avatar):
            continue
        existing_path = s.get("image_path") or ""
        if existing_path and os.path.exists(existing_path) and os.path.getsize(existing_path) > 1000:
            continue

        s_num = int(s.get("scene_number", idx + 1))
        prompt = s.get("image_prompt") or f"Visual scene {s_num}"
        try:
            res = image_agent.generate_scene_image(prompt, scene_idx=s_num)
            s["image_path"] = res["local_path"]
            s["preview_url"] = res["preview_url"]
            s["image_provider"] = res["provider"]
            s["image_error"] = None
            hist = list(s.get("image_history") or [])
            hist.append({
                "preview_url": res["preview_url"],
                "image_path": res["local_path"],
                "image_prompt": prompt,
                "label": f"Version {len(hist) + 1}",
                "timestamp": time.time(),
            })
            s["image_history"] = hist
        except Exception as e:
            s["image_error"] = str(e)

    return {"designed_scenes": scenes}


def vision_critic_node(state: StoryboardState) -> Dict[str, Any]:
    """Node 4: Inspects generated scene images via VisionCriticAgent and flags retries."""
    scenes = state.get("designed_scenes") or []
    if not state.get("generate_images", False):
        return {}

    n_mode = (state.get("narration_mode") or "presenter_plus_visuals").strip().lower()
    selected_avatar = state.get("selected_avatar")
    total = len(scenes)
    qa_results = dict(state.get("qa_results") or {})
    retry_counts = dict(state.get("retry_counts") or {})

    for idx, s in enumerate(scenes):
        if _is_presenter_slot(idx, total, n_mode, selected_avatar):
            continue
        s_num = int(s.get("scene_number", idx + 1))
        if qa_results.get(s_num, {}).get("passed") is True:
            continue
        img_path = s.get("image_path") or ""
        if not img_path or not os.path.exists(img_path):
            continue

        qa = vision_critic_agent.inspect_scene(
            image_path=img_path,
            visual_action=s.get("visual_action") or s.get("image_prompt", ""),
            characters_present=s.get("characters_present") or [],
            narration=s.get("narration", ""),
            scene_number=s_num,
        )
        qa_results[s_num] = qa
        s["vision_qa"] = qa
        if not qa.get("passed", True):
            retry_counts[s_num] = retry_counts.get(s_num, 0) + 1
            print(f"[LangGraph VisionCritic] Scene {s_num} flagged for retry #{retry_counts[s_num]}: {qa.get('reason')}")

    return {
        "designed_scenes": scenes,
        "qa_results": qa_results,
        "retry_counts": retry_counts,
    }


def should_retry_images(state: StoryboardState) -> str:
    """Conditional edge: loops back to design_node if any failed scene still has retries left."""
    if not state.get("generate_images", False):
        return "finalize"
    qa_results = state.get("qa_results") or {}
    retry_counts = state.get("retry_counts") or {}
    max_retries = int(state.get("max_retries", 2))

    for s_num, qa in qa_results.items():
        if qa.get("passed") is False and retry_counts.get(s_num, 0) <= max_retries:
            return "retry_design"
    return "finalize"


def _build_storyboard_graph(checkpointer=None):
    builder = StateGraph(StoryboardState)
    builder.add_node("script_node", script_node)
    builder.add_node("design_node", design_node)
    builder.add_node("image_node", image_node)
    builder.add_node("vision_critic_node", vision_critic_node)

    builder.set_entry_point("script_node")
    builder.add_edge("script_node", "design_node")
    builder.add_edge("design_node", "image_node")
    builder.add_edge("image_node", "vision_critic_node")
    builder.add_conditional_edges(
        "vision_critic_node",
        should_retry_images,
        {
            "retry_design": "design_node",
            "finalize": END,
        },
    )
    return builder.compile(checkpointer=checkpointer)


def run_storyboard_graph(initial_state: StoryboardState, thread_id: Optional[str] = None) -> StoryboardState:
    """
    Executes the LangGraph storyboard pipeline with SQLite checkpointing so runs
    are crash-safe and resumable by thread_id.
    """
    os.makedirs(os.path.dirname(CHECKPOINT_DB_PATH), exist_ok=True)
    tid = thread_id or f"sb_{int(time.time() * 1000)}"
    conn = sqlite3.connect(CHECKPOINT_DB_PATH, check_same_thread=False)
    try:
        saver = SqliteSaver(conn)
        graph = _build_storyboard_graph(checkpointer=saver)
        config = {"configurable": {"thread_id": tid}}
        return graph.invoke(initial_state, config=config)
    finally:
        conn.close()
