import os
import re
import json
import urllib.error
import urllib.request
from typing import List, Dict, Any, Optional
from app.services.document_service import document_service
from app.core.config import settings


class _HttpResponse:
    def __init__(self, status_code: int, body: bytes):
        self.status_code = status_code
        self.text = body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


def _http_request(url: str, method: str, headers: Optional[Dict[str, str]] = None,
                  payload: Optional[Dict[str, Any]] = None, timeout: int = 15) -> _HttpResponse:
    req_headers = {"User-Agent": "VideoGen-Backend/2.1"}
    if headers:
        req_headers.update(headers)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return _HttpResponse(response.status, response.read())
    except urllib.error.HTTPError as error:
        return _HttpResponse(error.code, error.read())


def _http_get(url: str, timeout: int = 15) -> _HttpResponse:
    return _http_request(url, "GET", timeout=timeout)


def _http_post(url: str, headers: Dict[str, str], json: Dict[str, Any],
               timeout: int = 60) -> _HttpResponse:
    return _http_request(url, "POST", headers=headers, payload=json, timeout=timeout)


class ScriptAgent:
    """
    Dedicated Script & Storyboard Agent:
    Transforms any raw input (PDF syllabus, Word docs, Excel/CSV sheets,
    live Google Docs & Sheets links, lecture notes, pre-written script, or idea prompt)
    into structured, engaging video scenes.
    Powered by Groq's high-speed LLM (openai/gpt-oss-120b) with automatic fallback
    to deterministic NLP text chunking.
    """

    GROQ_PRIMARY_MODEL = "openai/gpt-oss-120b"
    GROQ_FALLBACK_MODEL = "qwen/qwen3.8-27b"

    def process_input(
        self,
        input_mode: str,
        topic_prompt: Optional[str] = None,
        script_text: Optional[str] = None,
        file_bytes: Optional[bytes] = None,
        filename: Optional[str] = None,
        live_url: Optional[str] = None,
        chapter_topic: Optional[str] = None,
        target_audience: Optional[str] = None,
        target_duration: int = 120,
        language: str = "en",
        narration_mode: str = "presenter_plus_visuals",
        selected_avatar: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Processes any raw input source into a list of structured scenes with titles, narrations,
        and educational concepts.
        Calibrates pacing for 2 to 5 minute videos (120s - 300s) and filters multi-page textbook content.
        """
        target_duration = max(15, min(600, int(target_duration or 120)))
        title = "Educational Explainer"
        raw_text = ""
        audience_label = (target_audience or "Middle School (Grade 6-8)").strip()

        # 1. Live Google Docs & Sheets URL
        if (input_mode == "google_url" or (live_url and live_url.strip())) and live_url:
            clean_url = live_url.strip()
            if "spreadsheets/d" in clean_url:
                title = "Live Google Sheet Presentation"
                raw_text = document_service.fetch_live_google_sheet(clean_url)
            elif "document/d" in clean_url:
                title = "Live Google Doc Explainer"
                raw_text = document_service.fetch_live_google_doc(clean_url)
            else:
                try:
                    r = _http_get(clean_url, timeout=15)
                    raw_text = re.sub(r'<[^>]+>', ' ', r.text)
                    title = "Web Document Presentation"
                except Exception as e:
                    raise ValueError(f"Could not fetch document from URL: {e}")

            raw_text = document_service.clean_text(raw_text)

        # 2. Uploaded Document / Spreadsheet File (Textbook PDF)
        elif input_mode == "document" and file_bytes:
            safe_fn = filename or "textbook.pdf"
            base_name = safe_fn.rsplit(".", 1)[0].replace("_", " ").title()
            title = f"{chapter_topic.title()} - {base_name}" if chapter_topic else base_name
            full_extracted = document_service.parse_uploaded_file(file_bytes, safe_fn)
            # Filter to relevant chapter/topic without discarding important content
            raw_text = document_service.extract_topic_section(
                full_text=full_extracted,
                chapter_topic=chapter_topic or topic_prompt,
                max_chars=12000
            )

        # 3. Pasted Script
        elif input_mode == "script" and script_text and script_text.strip():
            title = "Textbook Lesson Explainer"
            raw_text = document_service.clean_text(script_text)

        # 4. Prompt / Topic mode
        else:
            topic = (topic_prompt or "Photosynthesis and Plant Biology").strip()
            title = f"{topic.title()} Explainer"
            raw_text = topic

        # Call Groq High-Speed LLM Screenwriter
        content_for_llm = raw_text if len(raw_text) > 15 else (topic_prompt or title)
        groq_result = self._call_groq_storyboard(
            text=content_for_llm,
            default_topic=title,
            target_duration=target_duration,
            target_audience=audience_label,
            chapter_topic=chapter_topic,
            language=language,
            narration_mode=narration_mode,
            selected_avatar=selected_avatar
        )

        if groq_result and groq_result.get("scenes"):
            min_scenes, _ = self._calculate_scene_bounds(target_duration)
            scenes = self._enforce_scene_pacing(
                scenes=groq_result["scenes"],
                min_scenes=min_scenes,
                target_duration=target_duration,
                narration_mode=narration_mode
            )
            total_est = 0
            for s in scenes:
                narration_text = s.get("narration", "")
                if s.get("subtitle"):
                    s["subtitle"] = re.sub(r'^\s*[A-Za-z][A-Za-z0-9 _\.-]{0,30}:\s*', '', s["subtitle"]).strip()
                wc = len(narration_text.split())
                calc_dur = max(8, round(wc / 2.3))
                s["estimated_duration"] = s.get("estimated_duration") or calc_dur
                total_est += s["estimated_duration"]

            return {
                "title": groq_result.get("title", title),
                "introduction": groq_result.get("introduction", ""),
                "character_profiles": groq_result.get("character_profiles", {}),
                "primary_setting": groq_result.get("primary_setting", ""),
                "target_duration": target_duration,
                "target_audience": audience_label,
                "estimated_total_duration": total_est,
                "scenes": scenes,
                "raw_text_length": len(raw_text),
                "engine": "groq_llm"
            }

        # If user explicitly provided a pre-written multi-scene script with scene markers, allow parsing their actual words
        if input_mode == "script" and raw_text.strip() and len(raw_text.strip()) > 30:
            print(f"[ScriptAgent] Parsing user-provided script content into timed scenes (target: {target_duration}s)...")
            scenes = self._segment_text_into_scenes(raw_text, default_topic=title, target_duration=target_duration)
            total_est = sum(s.get("estimated_duration", max(5, round(len(s.get("narration", "").split()) / 2.3))) for s in scenes)
            return {
                "title": title,
                "introduction": "",
                "target_duration": target_duration,
                "target_audience": audience_label,
                "estimated_total_duration": total_est,
                "scenes": scenes,
                "raw_text_length": len(raw_text),
                "engine": "user_script_parser"
            }

        # No dummy fallback allowed - raise error
        raise ValueError("Script generation failed: Groq LLM did not return a valid storyboard. Please check your prompt and GROQ_API_KEY.")

    def _calculate_scene_bounds(self, target_duration: int) -> tuple[int, int]:
        """
        Calculates optimal minimum and maximum scene counts for story/educational video pacing.
        Every distinct story beat, micro-event, or emotional reaction gets its own scene.
        Each visual keyframe lasts approx 8-12 seconds to give rich scene coverage.
        For a 120s (2m) video, yields 10 to 15 scenes (~8-12s per scene).
        """
        if target_duration <= 35:
            return 3, 5
        elif target_duration <= 75:   # ~1 minute -> 6 to 9 scenes
            return 6, 9
        elif target_duration <= 135:  # ~2 minutes (120s) -> 10 to 15 scenes (~8-12s per scene)
            return 10, 15
        elif target_duration <= 195:  # ~3 minutes (180s) -> 15 to 20 scenes
            return 15, 20
        elif target_duration <= 255:  # ~4 minutes (240s) -> 20 to 26 scenes
            return 20, 26
        else:                         # 5 minutes (300s) -> 26 to 32 scenes
            return 26, 32

    def _enforce_scene_pacing(
        self,
        scenes: List[Dict[str, Any]],
        min_scenes: int,
        target_duration: int,
        narration_mode: str = "presenter_plus_visuals"
    ) -> List[Dict[str, Any]]:
        """
        Guarantees that a video has at least min_scenes so visuals transition every 13-17 seconds.
        If an LLM returned fewer scenes than required, splits multi-sentence scenes with diverse visual angles
        while preserving concrete story subject matter and eliminating non-story hallucinations.
        """
        if not scenes:
            return scenes

        if len(scenes) >= min_scenes:
            for idx, s in enumerate(scenes):
                s["scene_number"] = idx + 1
            return scenes

        camera_angles = [
            "wide establishing shot showing complete fully clothed characters in the environment",
            "medium-wide eye-level shot showing fully clothed characters from head to knees with faces clearly visible",
            "warm cinematic full-scene framing with soft natural depth of field",
            "gentle three-quarter medium shot showing complete intact figures, outfits, and props",
            "balanced eye-level widescreen shot capturing all characters naturally",
            "crisp medium-wide framing with complete connected human anatomy and full attire"
        ]

        print(f"[ScriptAgent] Pacing check: LLM returned {len(scenes)} scenes for {target_duration}s. Expanding to {min_scenes} visual beats...")
        expanded = list(scenes)

        n_mode = (narration_mode or "presenter_plus_visuals").strip().lower()
        iterations = 0
        while len(expanded) < min_scenes and iterations < 15:
            iterations += 1
            # In presenter_plus_visuals mode, keep Scene 0 (Intro) and Scene -1 (Outro) intact and expand middle scenes
            if n_mode == "presenter_plus_visuals" and len(expanded) >= 3:
                candidate_indices = list(range(1, len(expanded) - 1))
            else:
                candidate_indices = list(range(len(expanded)))

            # Only consider scenes that have >= 2 sentences so we can cleanly split beats
            splittable = [
                i for i in candidate_indices
                if len([sent for sent in re.split(r'(?<=[.!?])\s+', expanded[i].get("narration", "").strip()) if sent.strip()]) >= 2
            ]
            if not splittable:
                break

            longest_idx = max(splittable, key=lambda i: len(expanded[i].get("narration", "").split()))
            target_scene = expanded[longest_idx]
            narration = target_scene.get("narration", "").strip()
            sentences = [sent.strip() for sent in re.split(r'(?<=[.!?])\s+', narration) if sent.strip()]

            if len(sentences) >= 2:
                mid = len(sentences) // 2
                part1_text = " ".join(sentences[:mid])
                part2_text = " ".join(sentences[mid:])

                base_title = re.sub(r'(\s*\((Overview|Demonstration|In Detail|Close-up|Part \d+)\))+', '', target_scene.get('title', 'Concept'), flags=re.IGNORECASE).strip()
                raw_vis = target_scene.get('visual_action', '').strip()
                clean_vis = re.sub(r',?\s*(wide establishing|medium close-up|medium-wide|engaging overhead|side profile|dynamic perspective|crisp focused|warm cinematic|gentle three-quarter|balanced eye-level).*$', '', raw_vis, flags=re.IGNORECASE).strip().lstrip(',').strip()

                angle_idx_1 = (len(expanded) * 2) % len(camera_angles)
                angle_idx_2 = (len(expanded) * 2 + 1) % len(camera_angles)

                # Never duplicate clean_vis across s1 and s2: s1 depicts the first beat, s2 depicts part2_text's distinct beat
                action1 = part1_text.strip().rstrip('.') if (len(clean_vis) < 15 or "core visual concept" in clean_vis.lower()) else clean_vis
                p2_beat = part2_text.strip().rstrip('.')
                present_list = [str(c).strip() for c in (target_scene.get("characters_present") or []) if str(c).strip()]
                missing_chars = [c for c in present_list if c.lower() not in p2_beat.lower()]
                if missing_chars and p2_beat:
                    action2 = f"{' and '.join(missing_chars)} together in scene: {p2_beat}"
                else:
                    action2 = f"{p2_beat}" if p2_beat else f"next story beat following {clean_vis}"

                s1 = dict(target_scene)
                s1["title"] = f"{base_title} (Part 1)"
                s1["narration"] = part1_text
                s1["subtitle"] = sentences[0][:130]
                s1["visual_action"] = f"{action1}, {camera_angles[angle_idx_1]}"

                s2 = dict(target_scene)
                s2["title"] = f"{base_title} (Part 2)"
                s2["narration"] = part2_text
                s2["subtitle"] = sentences[mid][:130] if mid < len(sentences) else part2_text[:130]
                s2["visual_action"] = f"{action2}, {camera_angles[angle_idx_2]}"
                s2["concept_summary"] = p2_beat[:120]

                expanded = expanded[:longest_idx] + [s1, s2] + expanded[longest_idx + 1:]
            else:
                break

        for idx, s in enumerate(expanded):
            s["scene_number"] = idx + 1
            wc = len(s.get("narration", "").split())
            s["estimated_duration"] = max(8, round(wc / 2.3))

        return expanded

    def _call_groq_storyboard(
        self,
        text: str,
        default_topic: str,
        target_duration: int = 120,
        target_audience: str = "Middle School (Grade 6-8)",
        chapter_topic: Optional[str] = None,
        language: str = "en",
        narration_mode: str = "presenter_plus_visuals",
        selected_avatar: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Calls Groq API to screenwrite an educational video storyboard specifically calibrated
        to the user's requested target_duration (e.g. 2, 3, 4, 5 mins) and school grade.
        Enforces strict JSON schema, educational fidelity, and robust scene pacing.
        """
        azure_endpoint = (os.getenv("AZURE_OPENAI_ENDPOINT", "").strip() or getattr(settings, "AZURE_OPENAI_ENDPOINT", "").strip()).rstrip("/")
        azure_key = os.getenv("AZURE_OPENAI_API_KEY", "").strip() or getattr(settings, "AZURE_OPENAI_API_KEY", "").strip()
        azure_model = (os.getenv("AZURE_OPENAI_MODEL", "").strip() or getattr(settings, "AZURE_OPENAI_MODEL", "").strip() or "gpt-4.1-mini")

        raw_keys = [
            os.getenv("GROQ_API_KEY", "").strip() or getattr(settings, "GROQ_API_KEY", "").strip(),
            os.getenv("GROQ_API_KEY_2", "").strip() or getattr(settings, "GROQ_API_KEY_2", "").strip(),
        ]
        api_keys = []
        for k in raw_keys:
            if k and k.startswith("gsk_") and k not in api_keys:
                api_keys.append(k)
        if not (azure_endpoint and azure_key) and not api_keys:
            raise ValueError("No LLM API key configured. Please configure AZURE_OPENAI_API_KEY or GROQ_API_KEY in backend/.env.")

        total_target_words = int(target_duration * 2.3)
        min_scenes, max_scenes = self._calculate_scene_bounds(target_duration)
        avg_scenes = (min_scenes + max_scenes) / 2
        avg_scene_dur = max(10, round(target_duration / avg_scenes))
        words_per_scene = max(25, round(total_target_words / avg_scenes))

        topic_instruction = f"Focus strictly on explaining: '{chapter_topic}'." if chapter_topic else "Explain the core educational concepts thoroughly."
        lang_code = (language or "en").strip().lower()
        if lang_code in ("ta", "tamil"):
            language_rule = (
                "\nLANGUAGE RULE — TAMIL NARRATION + ENGLISH VISUALS (CRITICAL):\n"
                "- Write `title`, `introduction`, `narration`, and `subtitle` in natural, clear spoken TAMIL (தமிழ் Unicode script) suitable for voiceover.\n"
                "- Write `character_profiles`, `primary_setting`, `setting_location`, `visual_action`, and `facial_motion` strictly in ENGLISH so the AI image/video models render accurately!\n"
            )
        elif lang_code in ("bilingual", "ta-en", "tanglish"):
            language_rule = (
                "\nLANGUAGE RULE — TAMIL + ENGLISH BILINGUAL NARRATION + ENGLISH VISUALS:\n"
                "- Write `title`, `introduction`, `narration`, and `subtitle` in natural spoken Tamil (தமிழ்) using simple everyday English terms where natural.\n"
                "- Write `character_profiles`, `primary_setting`, `setting_location`, `visual_action`, and `facial_motion` strictly in ENGLISH!\n"
            )
        else:
            language_rule = ""
        n_mode = (narration_mode or "presenter_plus_visuals").strip().lower()
        presenter_name = (selected_avatar or {}).get("name") or "Maya"
        presenter_gender = (selected_avatar or {}).get("gender") or "female"
        presenter_role = (selected_avatar or {}).get("role") or "Studio Educator"

        if n_mode == "presenter_plus_visuals":
            presenter_voice_rule = (
                f'- ON-SCREEN PRESENTER / NARRATOR MODE ({presenter_name}, {presenter_gender}, {presenter_role}):\n'
                f'  * Scene 1 (Intro) MUST feature {presenter_name} ({presenter_gender} presenter) speaking warmly directly to the viewer ("Hello friends, I am {presenter_name}, and today...") to introduce the topic/story.\n'
                f'  * The Final Scene (Outro) MUST bring {presenter_name} back on screen to wrap up the moral/lesson.\n'
                '  * All middle scenes MUST use "Narrator: ..." voiceover and "[CharacterName]: ..." dialogue over the story visuals.\n'
            )
            presenter_visual_rule = (
                f"  * STRICT SCENE SEPARATION — ON-SCREEN PRESENTER ({presenter_name}) vs. STORY VISUALS (MANDATORY):\n"
                f"    - Scene 1 (Intro) and the Final Scene (Outro) MUST show ONLY {presenter_name} ({presenter_gender} {presenter_role}) alone in a warm 3D Pixar RBIQ studio setting — NEVER put story characters/animals in Scene 1 or Outro!\n"
                "    - ALL middle scenes MUST show ONLY the story/concept characters and setting in action — NEVER put the presenter/host on screen in any middle scene!\n"
                f"    - Define {presenter_name} in `character_profiles` matching a {presenter_gender} 3D Pixar presenter with a fixed outfit and appearance so Scene 1 and Outro look like the exact same person."
            )
        else:
            presenter_voice_rule = (
                '- PURE STORY VOICEOVER MODE:\n'
                '  * All scenes MUST use off-screen voiceover ("Narrator: ..." and "[CharacterName]: ..." dialogue) over the visual scenes. NEVER write an on-screen studio host/presenter intro or outro.\n'
            )
            presenter_visual_rule = (
                "  * STRICT CAST RULE (PURE VOICEOVER): Portray ONLY the actual characters/animals/subjects requested in the user's story or topic. "
                "NEVER invent or show any studio host, presenter, or narrator person on screen in ANY scene."
            )

        prompt = f"""You are a master story director, curriculum screenwriter, and emotional cinematographer creating a richly detailed scene-by-scene storyboard for an AI video.

MANDATORY SPECIFICATIONS:
- TARGET TOTAL VIDEO DURATION: {target_duration} seconds ({target_duration // 60}m {target_duration % 60}s).
- MANDATORY SCENE COUNT: The 'scenes' array MUST contain between {min_scenes} and {max_scenes} distinct scenes!
  * For a {target_duration}s video, writing fewer than {min_scenes} scenes is strictly forbidden.
  * Every 13-16 seconds MUST transition to a new visual scene with a distinct camera angle.
- SCRIPT LENGTH & WORD COUNT: Speech rate is 2.3 words/second.
  * TOTAL narration across all scenes combined must equal approximately {total_target_words} words.
  * Each scene's narration must have approximately {words_per_scene} words (3-5 comprehensive sentences). Do NOT write brief 1-sentence summaries!

CORE CONTENT COVERAGE — ZERO TOLERANCE FOR SKIPPED SCENES:
- SCENE BUDGET: For this {target_duration}s video, the minimum is {min_scenes} scenes and maximum is {max_scenes} scenes (each ~{avg_scene_dur}s). You MUST use the FULL scene budget. It is FORBIDDEN to stop at fewer than {min_scenes} scenes.
- ONE EVENT = ONE SCENE, NO EXCEPTIONS: Each individual action, moment, or beat must be its own dedicated scene. NEVER merge two things into one. Examples of what must NEVER be merged:
  * "monkey steals hats" and "hat seller wakes up" → these are TWO separate scenes, never one.
  * "hat seller sits down" and "hat seller sleeps" → TWO separate scenes.
  * "hat seller sees empty basket" (confusion) and "hat seller spots monkeys" (shock/anger) → TWO separate scenes.
- SPLIT DUAL EMOTIONS — MANDATORY: If a character shifts from one emotion to another, those are TWO separate scenes. Each scene = one emotion = one distinct expression/pose. Examples:
  * First scene: Hat seller stares at empty basket — CONFUSED (head tilted, one eyebrow raised, finger scratching temple)
  * Next scene: Hat seller looks up and sees monkeys wearing his caps — SHOCKED then FURIOUS (jaw dropped wide, then fists clenched, brows V-furrowed, shouting)
- MICRO-BEAT SEQUENCE (MANDATORY): Break every major story event into its constituent micro-beats, each as a separate scene:
  * "Hat seller rests" → Scene: sitting down with tired expression → Scene: closing eyes → Scene: sleeping deeply
  * "Monkeys steal hats" → Scene: monkeys silently descending while seller sleeps → Scene: monkeys curiously examining the basket → Scene: each monkey grabbing a cap and placing it on their head with gleeful mischief
  * "Hat seller wakes up" → Scene: stirring, eyes half-open confused → Scene: seeing empty basket with panic → Scene: looking up at tree and seeing monkeys wearing caps — jaw dropped
- CAUSE → EFFECT: Every cause must be its own scene BEFORE showing its effect. Never let a consequence appear without its cause depicted first.
- CHARACTER REACTIONS HAVE THEIR OWN SCENES: Every reaction (surprise, joy, fear, frustration, wit, relief) is its own dedicated scene. Never skip a reaction.
- STORY COMPLETENESS CHECK: Before finalizing, verify every story beat is covered: introduction → setup → inciting incident (each sub-beat) → rising action → climax → resolution → ending. Zero beats may be skipped.

EMOTION DIRECTION — MANDATORY FOR EVERY SCENE:
- In visual_action and facial_motion, name the EXACT emotion AND its EXACT physical expression. NEVER use vague words:
  * "happy" → "beaming with open-mouthed joy, eyes crinkled at corners, hands clapping together"
  * "sad" → "shoulders drooping, head bowed low, eyes downcast with a quivering lower lip"
  * "surprised" → "jaw dropped wide open, eyes bulging wide, both hands flying up to cheeks"
  * "angry" → "brows furrowed into a sharp V shape, lips pressed tight, fists clenched at sides, leaning forward aggressively"
  * "confused" → "head tilted to one side, one eyebrow raised higher than the other, mouth slightly open, one finger scratching temple"
  * "clever/cunning" → "one eye narrowed, slow knowing smile spreading across face, one finger raised upward in a eureka gesture"
  * "tired/sleepy" → "eyelids drooping heavily, head nodding forward, shoulders sagging, mouth slightly open in a yawn"
  * "frightened" → "eyes darting side to side, body frozen mid-step, hands pressed flat to chest, jaw tense"
- Describe the EXACT physical expression: eyebrow position, mouth shape, eye direction, body posture, and gesture/movement in every single scene.

SPOKEN NARRATION VOICE & STORYTELLING PERSPECTIVE:
- The 'narration' field is the EXACT spoken voiceover delivered by voice actor(s).
{presenter_voice_rule}- STORYTELLER OPENING & NARRATOR VOICE (FOR STORIES / FABLES):
  * ALWAYS open Scene 1 with a warm, engaging storyteller starting point that sets the stage (e.g. "Once upon a time, in a quiet sunlit forest..." in English, or "முன்னொரு காலத்தில், ஒரு பசுமையான காட்டில்..." in Tamil) before introducing the main action.
  * Tell the story in third-person ("Narrator: ...") — NEVER have the narrator speak as "I" pretending to be the animal/character unless the user explicitly asked for first-person.
  * Format narrator lines and character dialogue cleanly on separate lines:
    "Narrator: [Storyteller narration describing what happens]\n[CharacterName]: [Character's spoken dialogue]"
  * In scenes with no character dialogue, write "Narrator: [Storyteller narration]" — and ALWAYS keep `visual_action` focused 100% on the story world, setting, and characters in action (never put a narrator or host on screen!).
- STRICTLY FORBIDDEN: Third-person stage directions in narration (e.g. "Camera pans", "The scene cuts"). The narration is ONLY what is spoken aloud.

TARGET AUDIENCE: {target_audience}
{topic_instruction}{language_rule}
STRICT FACTUAL INTEGRITY: Preserve textbook facts and definitions accurately. Never fabricate unsupported claims.

VISUAL RULES — CRITICAL FOR AI IMAGE QUALITY:
{presenter_visual_rule}
  * COMPLETE INTACT HUMAN & ANIMAL ANATOMY & NATURAL APPEARANCE:
    - ALWAYS use "medium-wide shot", "wide establishing shot", or "three-quarter length shot" showing FULLY CLOTHED humans from head to knees, and FULL-BODY animals from head to tail/feet (with limbs, wings, and tails clearly visible — NEVER just an animal's head or face).
    - STRICTLY FORBIDDEN in visual_action: "upper body", "upper-body", "torso".
    - HUMANS vs. ANIMALS: For HUMAN characters, always state their exact full outfit in every scene. For WILD/FABLE ANIMALS (crocodiles, monkeys, foxes, birds, lions, etc.), ALWAYS depict them as NATURAL WILD ANIMALS with natural fur, feathers, or scales and NO human clothing (unless the user explicitly asks for clothed animals).
    - NEVER use extreme close-ups of isolated body parts.
  * MANDATORY CHARACTER, APPEARANCE & SETTING CONSISTENCY BIBLE:
    - Define `character_profiles` with FIXED NEUTRAL physical traits per character (for humans: age, gender, skin, hair, exact clothing colors/fabrics, props; for animals: species, natural fur/scale colors, size, NO human clothes).
    - NEVER put facial expressions or emotions (like "warm smile", "happy", "playful") inside `character_profiles` — emotions change per scene and belong ONLY in `visual_action` and `facial_motion`!
    - Define `primary_setting` with the fixed main location that NEVER changes arbitrarily between scenes.
    - In EVERY `visual_action`, write a vivid, cinematic, story-driven description starting with the dramatic ACTION and EMOTION first: (1) camera framing + dramatic action & pose, (2) clear facial emotion, (3) character's exact appearance/outfit from `character_profiles`, (4) exact setting/lighting. Make sure a viewer can tell the exact story beat just by looking at the image!
  * DUAL-EMOTION SPLIT SCENE RULE: One emotion = one scene. NEVER show character transitioning emotions within a single scene's visual_action.
  * NO DUPLICATE SCENES OR PROMPTS: Every single scene MUST have a unique title, unique visual_action depicting a distinct story beat/action, and specific facial_motion emotion. NEVER copy or repeat visual_action across multiple scenes.
  * CHARACTER CAST INTEGRITY & COLLABORATIVE HUMAN SCENES (MANDATORY FOR ALL STORIES & LESSONS):
    - Every key character must be defined in `character_profiles` and kept visible on screen whenever they participate in or react to a beat.
    - MULTI-CHARACTER HUMAN INTERACTION & DUAL REACTIONS: Whenever a story or lesson involves two or more human characters interacting (e.g., Mother & Baby, Parent & Child, Teacher & Student, Friends, Shopkeeper & Customer), BOTH/ALL active human characters MUST appear together in the same frame!
    - NEVER isolate only one character (such as showing only the baby alone) when another character is guiding, holding a prop, speaking, or reacting. List ALL active human characters in `characters_present` (e.g. `["Mother", "Baby"]`) and describe EACH character's pose, action, prop, and facial reaction in `visual_action` (e.g., "loving mother smiling warmly while holding a round baby mirror, AND her baby gazing excitedly at the reflection with wide bright eyes and a joyful open-mouthed grin").
    - Write detailed, vivid `narration` (3-5 full sentences, ~{words_per_scene} words per scene) that explicitly brings out what each main character is doing, feeling, and saying.
  * NO ANIMAL CHIMERAS — STRICT ONE-SPECIES-PER-SCENE RULE (MANDATORY):
    - AI image models (FLUX) ALWAYS merge two different animal species into mutant hybrids (like a monkey-headed crocodile or 2-headed animal) if both animals appear in the same `visual_action`!
    - Therefore, you MUST use strict SHOT-REVERSE-SHOT cinematography:
      * Each scene's `characters_present` and `visual_action` MUST feature ONLY ONE animal species!
      * Example: Scene A shows ONLY the monkey high on the berry tree branch (do NOT mention the crocodile in Scene A's `visual_action` or `characters_present`). Scene B shows ONLY the crocodile in the river below looking up (do NOT mention the monkey in Scene B's `visual_action` or `characters_present`).
      * NEVER put two different animal species (e.g. crocodile AND monkey, fox AND crow, lion AND mouse) in the same `visual_action` or `characters_present` list!
    - Also, NEVER put capes, shirts, hats, or any clothing on wild animals unless the user explicitly asked for it.
  * NO text, lettering, or watermarks inside visual_action.
  * SAFETY: Family-friendly, wholesome descriptions only. Avoid physical contact words or resting on beds/mats.

Output JSON strictly adhering to this schema (You MUST generate at least {min_scenes} sequential scenes in the 'scenes' list):
{{{{
  "title": "Engaging Story or Lesson Title",
  "introduction": "1-2 sentence hook introducing the topic",
  "character_profiles": {{{{
    "Main Character Name": "Fixed visual description — for humans: age, gender, skin, hair, exact head-to-toe clothing; for animals: species, natural fur/scale colors, build, NO human clothing"
  }}}},
  "primary_setting": "Fixed detailed main environment/location description consistent across the story",
  "target_duration": {target_duration},
  "estimated_total_duration": {target_duration},
  "target_audience": "{target_audience}",
  "scenes": [
    {{{{
      "scene_number": 1,
      "title": "Scene 1: [Specific Beat Name]",
      "narration": "Exact spoken voiceover for this scene (~{words_per_scene} words, 3-5 sentences).",
      "subtitle": "On-screen subtitle caption under 130 characters",
      "concept_summary": "The specific story beat or concept covered in this scene",
      "source_reference": "Page/chapter reference if available",
      "estimated_duration": {avg_scene_dur},
      "characters_present": ["Character Name"],
      "setting_location": "Exact consistent location for this scene matching primary_setting",
      "visual_action": "Detailed self-contained 16:9 visual: (1) camera framing e.g. 'Medium-wide shot', (2) character's exact full outfit from character_profiles, (3) character's exact physical pose, gesture, and SPECIFIC NAMED EMOTION with physical description e.g. 'jaw dropped wide, eyes bulging, hands flying to cheeks in shock', (4) exact environment/setting/lighting. Clean without any text.",
      "facial_motion": "Exact named emotion + specific physical animation: e.g. 'wide-eyed panic — eyes darting side to side, mouth hanging open, body frozen with both hands pressed to chest'"
    }}}},
    {{{{
      "scene_number": 2,
      "title": "Scene 2: [Next Specific Beat]",
      "narration": "Exact spoken voiceover for scene 2 (~{words_per_scene} words).",
      "subtitle": "On-screen subtitle under 130 characters",
      "concept_summary": "The specific story beat covered",
      "source_reference": "",
      "estimated_duration": {avg_scene_dur},
      "characters_present": ["Character Name"],
      "setting_location": "Exact location",
      "visual_action": "Detailed 16:9 visual: camera framing, character exact outfit, specific pose and emotion physically described, exact setting",
      "facial_motion": "Specific named emotion + exact physical expression"
    }}}}
  ]
}}}}

Textbook Source Content:
{text[:10000]}"""

        attempts = []
        if azure_endpoint and azure_key:
            attempts.append((
                "Azure OpenAI",
                f"{azure_endpoint}/chat/completions",
                {"api-key": azure_key, "Content-Type": "application/json"},
                azure_model,
            ))
        for key_idx, api_key in enumerate(api_keys, start=1):
            key_label = "primary" if key_idx == 1 else f"fallback #{key_idx}"
            for model in [self.GROQ_PRIMARY_MODEL, self.GROQ_FALLBACK_MODEL]:
                attempts.append((
                    f"Groq {key_label} key",
                    "https://api.groq.com/openai/v1/chat/completions",
                    {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    model,
                ))

        last_error = ""
        best_parsed = None
        for provider_label, endpoint_url, headers, model in attempts:
            try:
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "You are a professional educational video screenwriter. Respond ONLY in valid JSON matching the schema."},
                        {"role": "user", "content": prompt}
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.25,
                    "max_tokens": 8192
                }
                if "gpt-oss" in model:
                    payload["reasoning_effort"] = "low"

                res = _http_post(
                    endpoint_url,
                    headers=headers,
                    json=payload,
                    timeout=60
                )
                if res.status_code == 200:
                    data = res.json()
                    content = data["choices"][0]["message"]["content"]
                    parsed = self._safe_parse_json(content)
                    if parsed and parsed.get("scenes") and len(parsed["scenes"]) > 0:
                        if len(parsed["scenes"]) < min_scenes:
                            print(f"[ScriptAgent] {provider_label} ({model}) returned {len(parsed['scenes'])} scenes. Requesting full {min_scenes}-scene expansion...")
                            followup_msgs = [
                                {"role": "system", "content": "You are a professional educational video screenwriter. Respond ONLY in valid JSON matching the schema."},
                                {"role": "user", "content": prompt},
                                {"role": "assistant", "content": content},
                                {"role": "user", "content": f"You generated {len(parsed['scenes'])} scenes. A full {target_duration}s ({target_duration//60}m) video requires AT LEAST {min_scenes} distinct scenes (one every 13-16 seconds) with approx {total_target_words} total words. Rewrite and return JSON with {min_scenes} to {max_scenes} comprehensive scenes."}
                            ]
                            try:
                                followup_payload = {
                                    "model": model,
                                    "messages": followup_msgs,
                                    "response_format": {"type": "json_object"},
                                    "temperature": 0.3,
                                    "max_tokens": 8192
                                }
                                if "gpt-oss" in model:
                                    followup_payload["reasoning_effort"] = "low"
                                res2 = _http_post(
                                    endpoint_url,
                                    headers=headers,
                                    json=followup_payload,
                                    timeout=60
                                )
                                if res2.status_code == 200:
                                    parsed2 = self._safe_parse_json(res2.json()["choices"][0]["message"]["content"])
                                    if parsed2 and parsed2.get("scenes") and len(parsed2["scenes"]) > len(parsed["scenes"]):
                                        parsed = parsed2
                            except Exception as e:
                                print(f"[ScriptAgent] Expansion follow-up notice: {e}")

                        if best_parsed is None or len(parsed["scenes"]) > len(best_parsed.get("scenes", [])):
                            best_parsed = parsed

                        if len(parsed["scenes"]) >= min_scenes:
                            print(f"[ScriptAgent] Successfully generated educational storyboard with {provider_label} ({model}) for {target_duration}s ({len(parsed['scenes'])} scenes)!")
                            return parsed
                        else:
                            print(f"[ScriptAgent] {provider_label} ({model}) returned only {len(parsed['scenes'])} scenes (< {min_scenes}); trying fallback...")
                elif res.status_code == 401:
                    last_error = f"{provider_label} authorization failed (HTTP 401: Invalid API Key)"
                    print(f"[ScriptAgent] {last_error} -> trying next provider...")
                elif res.status_code == 429:
                    last_error = f"{provider_label} rate limit or quota exceeded (HTTP 429)"
                    print(f"[ScriptAgent] {last_error} -> trying next provider...")
                else:
                    last_error = f"HTTP {res.status_code}: {res.text[:180]}"
                    print(f"[ScriptAgent] {provider_label} notice ({model}): {last_error}")
            except Exception as e:
                last_error = str(e)
                print(f"[ScriptAgent] {provider_label} connection notice ({model}): {e}")

        if best_parsed and best_parsed.get("scenes"):
            return best_parsed

        raise ValueError(f"Groq AI script generation failed: {last_error or 'No response from Groq'}. Please check your GROQ_API_KEY.")

    def _safe_parse_json(self, raw_str: str) -> Optional[Dict[str, Any]]:
        """Robust JSON parser that handles codeblocks and removes markdown formatting."""
        if not raw_str:
            return None
        cleaned = raw_str.strip()
        # Strip markdown fences if present
        if cleaned.startswith("```"):
            cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned)
            cleaned = re.sub(r'\s*```$', '', cleaned)
            cleaned = cleaned.strip()

        try:
            return json.loads(cleaned)
        except Exception:
            # Fallback regex search for outer JSON object
            m = re.search(r'(\{[\s\S]*\})', cleaned)
            if m:
                try:
                    return json.loads(m.group(1))
                except Exception:
                    pass
        return None

    def _segment_text_into_scenes(self, text: str, default_topic: str, target_duration: int = 60) -> List[Dict[str, Any]]:
        """Parses written scripts into structured scenes calibrated to target duration."""
        if not text or not text.strip():
            raise ValueError("No text or script content provided to segment.")

        target_duration = max(15, min(600, target_duration))
        if target_duration <= 35:
            target_scene_count = 2
        elif target_duration <= 75:
            target_scene_count = 3
        elif target_duration <= 110:
            target_scene_count = 4
        elif target_duration <= 160:
            target_scene_count = 6
        else:
            target_scene_count = max(5, min(12, round(target_duration / 20)))

        pattern = r'(?:^|\n)(?:Scene\s*\d+|Act\s*\d+|Part\s*\d+|Chapter\s*\d+)[:\-\s]*'
        markers = list(re.finditer(pattern, text, re.IGNORECASE))

        raw_blocks = []
        if len(markers) >= 2:
            for i in range(len(markers)):
                start = markers[i].end()
                end = markers[i+1].start() if i + 1 < len(markers) else len(text)
                header = markers[i].group(0).strip()
                block_content = text[start:end].strip()
                if block_content:
                    raw_blocks.append((header, block_content))
        else:
            paragraphs = [p.strip() for p in text.split("\n\n") if len(p.strip()) > 30]
            if not paragraphs:
                sentences = re.split(r'(?<=[.!?])\s+', text)
                chunk = []
                cur_len = 0
                for s in sentences:
                    chunk.append(s)
                    cur_len += len(s)
                    if cur_len > 180:
                        paragraphs.append(" ".join(chunk))
                        chunk = []
                        cur_len = 0
                if chunk:
                    paragraphs.append(" ".join(chunk))

            # Distribute paragraphs into target_scene_count buckets
            if paragraphs:
                bucket_size = max(1, len(paragraphs) // target_scene_count)
                for i in range(target_scene_count):
                    start_p = i * bucket_size
                    if i == target_scene_count - 1:
                        end_p = len(paragraphs)
                    else:
                        end_p = min(len(paragraphs), (i + 1) * bucket_size)
                    subset = paragraphs[start_p:end_p]
                    if subset:
                        raw_blocks.append((f"Scene {i+1}", "\n".join(subset)))

        if not raw_blocks:
            raw_blocks = [("Scene 1", text)]

        scenes = []
        avg_sec = round(target_duration / max(1, len(raw_blocks)))

        for idx, (header, content) in enumerate(raw_blocks):
            s_num = idx + 1
            lines = [l.strip() for l in content.split("\n") if l.strip()]
            title = header

            if len(lines) >= 2 and len(lines[0]) < 60 and not lines[0].endswith("."):
                title = f"{header}: {lines[0]}"
                narration = " ".join(lines[1:])
            else:
                title = f"{header}: Concept {s_num}"
                narration = " ".join(lines)

            clean_narration = re.sub(r'\[.*?\]|\(.*?\)', '', narration).strip()
            if not clean_narration:
                clean_narration = narration

            first_sentence = re.split(r'(?<=[.!?])\s+', clean_narration)[0]
            subtitle = first_sentence if len(first_sentence) < 140 else first_sentence[:137] + "..."
            est_dur = max(5, round(len(clean_narration.split()) / 2.3))

            scenes.append({
                "scene_number": s_num,
                "title": title,
                "narration": clean_narration,
                "subtitle": subtitle,
                "concept_summary": clean_narration[:100],
                "estimated_duration": est_dur
            })

        return scenes

    def translate_storyboard(
        self,
        title: str,
        scenes: List[Dict[str, Any]],
        target_language: str = "ta"
    ) -> Dict[str, Any]:
        """
        Translates an existing storyboard's title, scene titles, narrations, and subtitles
        into the target language ('en', 'ta', 'bilingual') WITHOUT altering images or visual prompts.
        """
        lang_norm = (target_language or "ta").strip().lower()
        if lang_norm in ("ta", "tamil"):
            lang_desc = "natural, expressive spoken Tamil (தமிழ் Unicode script)"
        elif lang_norm in ("bilingual", "ta-en", "tanglish"):
            lang_desc = "natural spoken Tamil (தமிழ் Unicode script) with simple everyday English terms where helpful"
        else:
            lang_desc = "natural, clear English"

        azure_endpoint = (os.getenv("AZURE_OPENAI_ENDPOINT", "").strip() or getattr(settings, "AZURE_OPENAI_ENDPOINT", "").strip()).rstrip("/")
        azure_key = os.getenv("AZURE_OPENAI_API_KEY", "").strip() or getattr(settings, "AZURE_OPENAI_API_KEY", "").strip()
        azure_model = (os.getenv("AZURE_OPENAI_MODEL", "").strip() or getattr(settings, "AZURE_OPENAI_MODEL", "").strip() or "gpt-4.1-mini")

        raw_keys = [
            os.getenv("GROQ_API_KEY", "").strip() or getattr(settings, "GROQ_API_KEY", "").strip(),
            os.getenv("GROQ_API_KEY_2", "").strip() or getattr(settings, "GROQ_API_KEY_2", "").strip(),
        ]
        api_keys = [k for k in raw_keys if k and k.startswith("gsk_")]
        attempts = []
        if azure_endpoint and azure_key:
            attempts.append((f"{azure_endpoint}/chat/completions", {"api-key": azure_key, "Content-Type": "application/json"}, azure_model))
        for k in api_keys:
            for m in [self.GROQ_PRIMARY_MODEL, self.GROQ_FALLBACK_MODEL]:
                attempts.append(("https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {k}", "Content-Type": "application/json"}, m))

        if not attempts:
            raise ValueError("No LLM API key configured for translation.")

        compact_scenes = [
            {
                "scene_number": s.get("scene_number", i + 1),
                "title": s.get("title", f"Scene {i + 1}"),
                "narration": s.get("narration", ""),
                "subtitle": s.get("subtitle", "")
            }
            for i, s in enumerate(scenes)
        ]

        prompt = (
            f"Translate the following video storyboard text into {lang_desc}.\n"
            "RULES:\n"
            "- Keep the exact same number of scenes and scene_number order.\n"
            "- If a narration line starts with a speaker prefix like 'Narrator:' or 'Monkey:', keep the speaker prefix in English before the colon, and translate only the spoken words after the colon.\n"
            "- Return ONLY valid JSON matching: {\"title\": \"...\", \"scenes\": [{\"scene_number\": 1, \"title\": \"...\", \"narration\": \"...\", \"subtitle\": \"...\"}]}\n\n"
            f"Input JSON:\n{json.dumps({'title': title, 'scenes': compact_scenes}, ensure_ascii=False)}"
        )

        last_err = ""
        for endpoint_url, headers, model in attempts:
            try:
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "You are a professional story translator. Respond ONLY in valid JSON."},
                        {"role": "user", "content": prompt}
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.2,
                    "max_tokens": 8192
                }
                if "gpt-oss" in model:
                    payload["reasoning_effort"] = "low"
                res = _http_post(endpoint_url, headers=headers, json=payload, timeout=60)
                if res.status_code == 200:
                    parsed = self._safe_parse_json(res.json()["choices"][0]["message"]["content"])
                    if parsed and parsed.get("scenes"):
                        t_map = {int(ts.get("scene_number", idx + 1)): ts for idx, ts in enumerate(parsed["scenes"])}
                        updated_scenes = []
                        for idx, orig in enumerate(scenes):
                            s_copy = dict(orig)
                            s_num = int(orig.get("scene_number", idx + 1))
                            ts = t_map.get(s_num) or (parsed["scenes"][idx] if idx < len(parsed["scenes"]) else None)
                            if ts:
                                if ts.get("title"):
                                    s_copy["title"] = ts["title"]
                                if ts.get("narration"):
                                    s_copy["narration"] = ts["narration"]
                                if ts.get("subtitle"):
                                    s_copy["subtitle"] = re.sub(r'^\s*[A-Za-z][A-Za-z0-9 _\.-]{0,30}:\s*', '', ts["subtitle"]).strip()
                            updated_scenes.append(s_copy)
                        return {
                            "title": parsed.get("title") or title,
                            "scenes": updated_scenes,
                            "language": lang_norm
                        }
                last_err = f"HTTP {res.status_code}: {res.text[:160]}"
            except Exception as e:
                last_err = str(e)

        raise ValueError(f"Storyboard translation failed: {last_err}")

    def split_scene_narration(
        self,
        scene_title: str,
        narration: str,
        story_title: str = "",
        language: str = "en",
        next_scene_narration: str = ""
    ) -> Dict[str, str]:
        """
        Uses LLM to cleanly split or expand one scene's narration into two consecutive,
        continuous spoken beats so an inserted scene always narrates smoothly with zero silence.
        """
        raw_keys = [
            os.getenv("GROQ_API_KEY", "").strip() or getattr(settings, "GROQ_API_KEY", "").strip(),
            os.getenv("GROQ_API_KEY_2", "").strip() or getattr(settings, "GROQ_API_KEY_2", "").strip(),
        ]
        api_keys = [k for k in raw_keys if k and k.startswith("gsk_")]
        azure_endpoint = (os.getenv("AZURE_OPENAI_ENDPOINT", "").strip() or getattr(settings, "AZURE_OPENAI_ENDPOINT", "").strip()).rstrip("/")
        azure_key = os.getenv("AZURE_OPENAI_API_KEY", "").strip() or getattr(settings, "AZURE_OPENAI_API_KEY", "").strip()
        azure_model = (os.getenv("AZURE_OPENAI_MODEL", "").strip() or getattr(settings, "AZURE_OPENAI_MODEL", "").strip() or "gpt-4.1-mini")

        attempts = []
        if azure_endpoint and azure_key:
            attempts.append((f"{azure_endpoint}/chat/completions", {"api-key": azure_key, "Content-Type": "application/json"}, azure_model))
        for k in api_keys:
            for m in [self.GROQ_PRIMARY_MODEL, self.GROQ_FALLBACK_MODEL]:
                attempts.append(("https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {k}", "Content-Type": "application/json"}, m))

        lang_norm = (language or "en").strip().lower()
        lang_hint = "Tamil (தமிழ் Unicode script)" if lang_norm in ("ta", "tamil", "bilingual") else "English"
        prompt = (
            f"Story title: {story_title or 'Story'}\n"
            f"Current scene title: {scene_title}\n"
            f"Current scene narration: {narration}\n"
            f"Following scene narration (for continuity): {next_scene_narration or '(end of story)'}\n\n"
            f"Split or naturally expand the current scene into TWO consecutive spoken beats in {lang_hint} so a second visual image can be shown right after the first, with continuous storytelling and NO silence.\n"
            "RULES:\n"
            "- Keep speaker prefixes (like 'Narrator:' or 'Monkey:') in English if present.\n"
            "- Neither part1_narration nor part2_narration may be empty.\n"
            "- Return ONLY valid JSON: "
            "{\"part1_narration\": \"...\", \"part1_subtitle\": \"...\", \"part2_title\": \"...\", \"part2_narration\": \"...\", \"part2_subtitle\": \"...\"}"
        )

        for endpoint_url, headers, model in attempts:
            try:
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "You split a story scene into two continuous spoken beats. Respond ONLY in valid JSON."},
                        {"role": "user", "content": prompt}
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.25,
                    "max_tokens": 1024
                }
                if "gpt-oss" in model:
                    payload["reasoning_effort"] = "low"
                res = _http_post(endpoint_url, headers=headers, json=payload, timeout=30)
                if res.status_code == 200:
                    parsed = self._safe_parse_json(res.json()["choices"][0]["message"]["content"])
                    if parsed and parsed.get("part1_narration") and parsed.get("part2_narration"):
                        p1_sub = re.sub(r'^\s*[A-Za-z][A-Za-z0-9 _\.-]{0,30}:\s*', '', parsed.get("part1_subtitle") or parsed["part1_narration"]).strip()[:130]
                        p2_sub = re.sub(r'^\s*[A-Za-z][A-Za-z0-9 _\.-]{0,30}:\s*', '', parsed.get("part2_subtitle") or parsed["part2_narration"]).strip()[:130]
                        return {
                            "part1_narration": parsed["part1_narration"].strip(),
                            "part1_subtitle": p1_sub,
                            "part2_title": (parsed.get("part2_title") or f"{scene_title} (Part 2)").strip(),
                            "part2_narration": parsed["part2_narration"].strip(),
                            "part2_subtitle": p2_sub,
                        }
            except Exception:
                continue

        raise ValueError("Could not split scene narration with AI.")

script_agent = ScriptAgent()
