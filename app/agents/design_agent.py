import re
from typing import List, Dict, Any, Optional

class DesignAgent:
    """
    Dedicated Visual & Design Agent:
    Specializes in visual art direction, character consistency, and scene aesthetic framing.
    Translates script concepts and user design inputs into structured, high-detail prompts for AI rendering.
    Dynamically infers characters, environments, visual actions, and facial motions from narration and script context.
    """

    STYLE_PRESETS = {
        "cinematic_realistic": {
            "name": "Realistic Educational Cinema",
            "aesthetic": "Photorealistic cinematic educational film still, natural authentic human features, shot on 35mm Arri Alexa lens, cinematic depth of field, clear natural lighting",
            "render_suffix": "photorealistic educational visual, 8k resolution, cinematic documentary still, 16:9 widescreen composition, beautifully proportioned character anatomy, clean visual without text or typography"
        },
        "pixar_3d": {
            "name": "3D Pixar / Disney 3D",
            "aesthetic": "3D Disney Pixar animated film aesthetic, soft warm expressive lighting, Octane render 8K",
            "render_suffix": "16:9 widescreen composition, adorable stylized character design, clean visual without text"
        },
        "storybook_watercolor": {
            "name": "Vintage Watercolor Storybook",
            "aesthetic": "Classic children's storybook illustration, whimsical soft watercolor washes, delicate ink line art, gentle pastel color palette",
            "render_suffix": "watercolor and ink illustration, vintage storybook art, high resolution, 16:9 widescreen, charming illustrative composition, clean visual without text"
        },
        "anime_ghibli": {
            "name": "Japanese Anime (Studio Ghibli)",
            "aesthetic": "Studio Ghibli inspired anime aesthetic, hand-drawn animation lines, Makoto Shinkai vibrant sky and lighting, lush painted textures",
            "render_suffix": "Japanese animation masterpiece, vibrant anime aesthetic, 16:9 widescreen, expressive character art, clean visual without text"
        },
        "claymation": {
            "name": "Claymation & Stop-Motion",
            "aesthetic": "Handcrafted claymation character, tactile clay surface textures, charming sculpted details, miniature physical tabletop set, Aardman style stop-motion aesthetic",
            "render_suffix": "physical clay sculpture, stop-motion animation frame, warm tactile lighting, 16:9 widescreen, charming tactile composition, clean visual without text"
        },
        "cyberpunk_scifi": {
            "name": "Futuristic Sci-Fi & Cyberpunk",
            "aesthetic": "Futuristic sci-fi concept art, sleek augmented details, volumetric blue and amber lighting, state-of-the-art holographic interface",
            "render_suffix": "futuristic sci-fi concept art, Octane render, volumetric atmosphere, 16:9 widescreen, clean visual without text"
        }
    }

    def get_available_styles(self) -> List[Dict[str, str]]:
        """Returns the list of selectable visual design styles."""
        return [
            {"id": key, "name": val["name"]}
            for key, val in self.STYLE_PRESETS.items()
        ]

    def design_scenes(
        self,
        scenes: List[Dict[str, Any]],
        style_id: str = "pixar_3d",
        custom_character: Optional[str] = None,
        custom_environment: Optional[str] = None,
        custom_design_prompt: Optional[str] = None,
        character_profiles: Optional[Dict[str, str]] = None,
        primary_setting: Optional[str] = None,
        narration_mode: str = "presenter_plus_visuals",
        selected_avatar: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """
        Takes raw scenes from ScriptAgent and crafts contextually accurate visual prompts,
        motion prompts, and camera movements conforming to the script's actual topic.
        Enforces character appearance, clothing/dress, setting consistency, unique per-scene prompts,
        rich facial emotions, and narration-mode separation across all scenes.
        Default style is 3D Pixar Animation.
        """
        style = self.STYLE_PRESETS.get(style_id, self.STYLE_PRESETS["pixar_3d"])
        auto_motions = ["zoom_in", "pan_right", "zoom_out", "pan_left"]
        framing_variants = [
            "wide establishing shot",
            "medium-wide three-quarter shot",
            "eye-level cinematic shot",
            "dynamic side-angle medium shot"
        ]
        profiles = character_profiles or {}
        base_setting = (primary_setting or "").strip()
        n_mode = (narration_mode or "presenter_plus_visuals").strip().lower()
        total_scenes = len(scenes)
        seen_activity_blocks = set()

        designed_scenes = []
        for idx, s in enumerate(scenes):
            s_num = s.get("scene_number", idx + 1)
            narration = s.get("narration", "")
            concept = s.get("concept_summary", narration[:120])
            is_presenter_slot = (
                n_mode == "presenter_plus_visuals"
                and total_scenes >= 2
                and (idx == 0 or idx == total_scenes - 1)
            )

            # In On-Screen Narrator + Visuals mode, Intro & Outro use the selected presenter avatar
            if is_presenter_slot and selected_avatar:
                p_name = selected_avatar.get("name", "Presenter")
                p_gender = selected_avatar.get("gender", "female")
                p_role = selected_avatar.get("role", "Studio Educator")
                beat_label = "welcoming viewers and introducing the story" if idx == 0 else "wrapping up the lesson and smiling warmly at viewers"
                activity_block = (
                    f"Medium-wide shot of {p_name}, a friendly {p_gender} {p_role} standing and presenting warmly in a bright 3D Pixar RBIQ studio "
                    f"with the RBIQ (Right Brain Intelligence Quotient) logo visible on the wall behind, {beat_label}"
                )
                facial_motion = (
                    "warm welcoming smile, expressive animated eyebrows, gentle hand gestures while speaking directly to the camera"
                    if idx == 0
                    else "proud encouraging smile, gentle nod, warm closing hand gesture facing the camera"
                )
                blocks = [activity_block, ", ".join([style["aesthetic"], style["render_suffix"]])]
                s["image_prompt"] = "\n\n".join(blocks)
                s["motion_prompt"] = facial_motion
                s["motion_style"] = "none"
                s["design_style"] = style_id
                designed_scenes.append(s)
                continue

            # Dynamically infer character, setting, action, and motion from scene context
            char, setting, visual_action, facial_motion = self._infer_scene_elements(
                narration=narration,
                concept=concept,
                custom_char=custom_character,
                custom_env=custom_environment
            )

            # If Groq provided bespoke visual action or facial motion, prioritize and sanitize it!
            groq_action = s.get("visual_action")
            groq_motion = s.get("facial_motion")

            g_act = groq_action.strip().lstrip(',').strip() if (groq_action and groq_action.strip()) else ""
            if not re.search(r'\b(student|students|teacher|professor|school|classroom)\b', narration, re.IGNORECASE):
                g_act = re.sub(r'\b(highlighting\s+student\s+exploration|student\s+exploration|student|students|classroom|school)\b', '', g_act, flags=re.IGNORECASE).strip().strip(', ')

            # Ensure the action has concrete story subjects, not just empty camera movement words
            camera_movement_only = any(p in g_act.lower() for p in ["core visual concept", "educational demonstration", "visual concept", "student exploration"]) or len(g_act.split()) < 4

            if not g_act or camera_movement_only:
                action_raw = visual_action
            else:
                action_raw = g_act

            # Enforce locked character appearance & outfit consistency from character_profiles
            # Resolve primary character BEFORE _disambiguate_and_clarify_visual so animal anatomy matches the on-screen animal
            locked_chars = []
            if not (custom_character and custom_character.strip()) and profiles:
                present_names = s.get("characters_present") or []
                matched_names = []
                for cname in present_names:
                    for pkey, pdesc in profiles.items():
                        if pkey.lower() == str(cname).lower() or str(cname).lower() in pkey.lower():
                            if pkey not in matched_names:
                                matched_names.append(pkey)

                # Chimera guard: classify animal vs human profiles before scanning narration/action
                animal_kw_re = re.compile(r'\b(monkey|monkeys|crocodile|crocodiles|fox|jackal|crow|bird|lion|tiger|bear|wolf|dog|puppy|cat|kitten|rabbit|deer|elephant|eagle|owl|sparrow|falcon|dragon|dinosaur|snake|horse)\b', re.IGNORECASE)
                all_profile_animals = [p for p in profiles if animal_kw_re.search(f"{p} {profiles.get(p, '')}")]
                combined_scene_txt = f"{action_raw} {narration}".lower()

                # Always match any human character mentioned in action_raw or narration (never drop co-acting humans like Mother + Baby)
                for pkey in profiles:
                    if pkey not in all_profile_animals and pkey not in matched_names:
                        if pkey.lower() in combined_scene_txt:
                            matched_names.append(pkey)

                # If still no characters matched (e.g. animals omitted from characters_present), scan text for all profiles
                if not matched_names:
                    for pkey in profiles:
                        if pkey.lower() in combined_scene_txt:
                            matched_names.append(pkey)

                # Collaborative Parent & Baby / Child guard: if one of the pair is present in a non-presenter scene and the other exists in profiles, keep both together!
                if not is_presenter_slot:
                    parent_keys = [p for p in profiles if p not in all_profile_animals and re.search(r'\b(mother|mom|mama|father|dad|parent)\b', f"{p} {profiles.get(p, '')}", re.IGNORECASE)]
                    child_keys = [p for p in profiles if p not in all_profile_animals and re.search(r'\b(baby|infant|toddler|child|son|daughter)\b', f"{p} {profiles.get(p, '')}", re.IGNORECASE)]
                    if parent_keys and child_keys:
                        has_parent = any(p in matched_names for p in parent_keys)
                        has_child = any(c in matched_names for c in child_keys)
                        if has_parent or has_child:
                            for pk in parent_keys + child_keys:
                                if pk not in matched_names:
                                    matched_names.append(pk)

                animal_matches = [m for m in matched_names if m in all_profile_animals]
                if len(animal_matches) > 1:
                    primary_animal = animal_matches[0]
                    matched_names = [m for m in matched_names if m not in animal_matches or m == primary_animal]
                elif len(animal_matches) == 1:
                    primary_animal = animal_matches[0]
                else:
                    primary_animal = None

                # Strip references to OTHER animal species from action_raw BEFORE disambiguation so FLUX never blends 2 species
                if primary_animal and len(all_profile_animals) > 1:
                    other_animals = [oa for oa in all_profile_animals if oa != primary_animal]
                    for oa in other_animals:
                        m_sp = animal_kw_re.search(f"{oa} {profiles.get(oa, '')}")
                        if m_sp:
                            sp_word = re.escape(m_sp.group(1))
                            action_raw = re.sub(
                                rf'\b(at|to|with|toward|towards|for|beside|near|from)\s+(the\s+|a\s+)?{sp_word}s?\b',
                                r'\1 the distance',
                                action_raw,
                                flags=re.IGNORECASE,
                            )
                            action_raw = re.sub(
                                rf'\b(the\s+|a\s+)?{sp_word}s?(\'s)?\b',
                                'the other',
                                action_raw,
                                flags=re.IGNORECASE,
                            )

                for mkey in matched_names:
                    pdesc = str(profiles[mkey]).strip()
                    if pdesc:
                        locked_chars.append(f"{mkey} ({pdesc})")

            action_clarified = self._disambiguate_and_clarify_visual(action_raw, narration=narration)

            # Enforce locked setting/environment consistency
            scene_setting = (s.get("setting_location") or base_setting or "").strip()

            # Block 1: Character Appearance & Setting
            appearance_parts = []
            if custom_character and custom_character.strip():
                appearance_parts.append(f"featuring {custom_character.strip()}")
            elif locked_chars:
                appearance_parts.append("; ".join(locked_chars))

            if custom_environment and custom_environment.strip():
                appearance_parts.append(f"set in {custom_environment.strip()}")
            elif scene_setting:
                appearance_parts.append(f"environment: {scene_setting}")

            # Block 2: Main Activity / Scene Action & Emotion
            activity_block = action_clarified.strip()
            if n_mode == "story_voiceover":
                activity_block = re.sub(
                    r'\b(the\s+)?(studio\s+)?(presenter|host|narrator)\s+(maya|arjun|priya|vikram)?\b',
                    '',
                    activity_block,
                    flags=re.IGNORECASE
                ).strip().strip(', ')

            # Zero-Duplicate-Prompt Guarantee: enrich with unique narration beat + framing if seen before
            norm_key = re.sub(r'\s+', ' ', activity_block.lower()).strip()
            if norm_key in seen_activity_blocks:
                clean_nar = re.sub(r'^\s*[A-Za-z][A-Za-z0-9 _\.-]{0,25}:\s*', '', narration).strip()
                first_clause = re.split(r'[.!?;]', clean_nar)[0].strip()[:110]
                framing = framing_variants[idx % len(framing_variants)]
                activity_block = f"{framing} depicting {first_clause}, {activity_block}" if first_clause else f"{framing}, {activity_block}"
                norm_key = re.sub(r'\s+', ' ', activity_block.lower()).strip()
            seen_activity_blocks.add(norm_key)

            # Block 3: Screen Ratio, Art Style & Render Settings
            screen_parts = [style["aesthetic"]]
            if custom_design_prompt and custom_design_prompt.strip():
                screen_parts.append(custom_design_prompt.strip())
            screen_parts.append(style["render_suffix"])

            if groq_motion and len(groq_motion.strip()) >= 12 and "N/A" not in groq_motion:
                facial_motion = groq_motion.strip()
            else:
                facial_motion = self._infer_emotion_motion(narration, activity_block)

            blocks = []
            if appearance_parts:
                blocks.append(", ".join(appearance_parts))
            blocks.append(activity_block)
            blocks.append(", ".join(screen_parts))

            full_image_prompt = "\n\n".join(blocks)

            s["image_prompt"] = full_image_prompt
            s["motion_prompt"] = facial_motion
            s["motion_style"] = "none"
            s["design_style"] = style_id

            designed_scenes.append(s)

        return designed_scenes

    def _infer_emotion_motion(self, narration: str, action_text: str) -> str:
        """Infers vivid physical facial emotion & expression when LLM facial_motion is missing or too brief."""
        txt = f"{narration} {action_text}".lower()
        if any(w in txt for w in ["angry", "furious", "shout", "rage", "scold", "yell"]):
            return "furious expression — brows furrowed into a sharp V, lips pressed tight, jaw clenched, leaning forward"
        if any(w in txt for w in ["shock", "surpris", "amazed", "gasp", "dropped", "astonish"]):
            return "wide-eyed shock — eyebrows raised high, eyes wide open, mouth dropped open in sudden astonishment"
        if any(w in txt for w in ["scared", "afraid", "fear", "panic", "fright", "trembl"]):
            return "anxious fear — eyes darting nervously, mouth slightly tense, shoulders hunched defensively"
        if any(w in txt for w in ["sad", "cry", "tears", "sorry", "disappoint", "lonely", "upset"]):
            return "gentle sorrow — downcast eyes, quivering lower lip, head tilted slightly downward with drooping shoulders"
        if any(w in txt for w in ["confus", "wonder", "puzzle", "scratch", "curious", "question"]):
            return "curious puzzlement — head tilted slightly, one eyebrow raised higher than the other, thoughtful expression"
        if any(w in txt for w in ["happy", "joy", "laugh", "celebrat", "delight", "cheer", "smile", "clever", "proud"]):
            return "bright joyful expression — beaming warm smile, eyes crinkled happily at the corners, lively animated posture"
        return "engaged expressive look — bright attentive eyes, natural mouth movement, subtle head nod matching the scene beat"

    def _disambiguate_and_clarify_visual(self, visual_prompt: str, narration: str = "") -> str:
        """
        Enhances visual prompts for Disney Pixar aesthetics and eliminates diffusion model hallucinations:
        1. Jackal -> Cute, charming Disney Pixar red fox with bushy tail & pointed ears (prevents headless deer deformities).
        2. Vada -> Crispy golden-brown savory doughnut fritter with center hole (prevents mango/fruit confusion).
        3. Grandmother -> Consistent Disney Pixar elderly grandmother character (Dadi with silver bun & spectacles) ONLY in kitchen/village scenes.
        4. Crow -> Charming Disney Pixar black crow with glossy feathers and curious eyes.
        5. Tree Height -> Extreme low-angle vertical scale showing the ground far below.
        6. Strips toxic negative words (e.g. 'no morphed heads', 'no chimera') that confuse FLUX.
        """
        s = visual_prompt.strip()

        # 0. Universal Diffusion Composition: Diffusion models generate ONE single cohesive still frame.
        # Normalize multi-cut film directions (which cause collage, split-screen, split bodies, or floating inset heads) into a unified composition.
        s = re.sub(r'\b(shot[- ]reverse[- ]shot|cut to|split[- ]screen|split[- ]view|side[- ]by[- ]side panel|collage|picture[- ]in[- ]picture|inset box|two shots?|multiple angles?)\b', 'single cohesive unified shot', s, flags=re.IGNORECASE)
        s = re.sub(r'\b(in the corner of the (frame|image)|in the corner)\b', 'in the background', s, flags=re.IGNORECASE)
        s = re.sub(r'\b(extreme )?close[- ]up of (hands|feet|legs|eyes|mouth|fingers|toes)\b', 'medium-wide shot showing complete intact fully clothed character', s, flags=re.IGNORECASE)
        # Prevent shirtless/undressed generations caused by "upper body" or "torso" framing terms
        s = re.sub(r'\b(full\s+)?upper[- ]body\s+(shot|portrait|view|framing)?\b', 'three-quarter length shot of fully clothed character', s, flags=re.IGNORECASE)
        s = re.sub(r'\b(visible\s+)?upper\s+body\b', 'fully clothed figure from head to knees', s, flags=re.IGNORECASE)
        s = re.sub(r'\btorso\b', 'clothed chest and shoulders', s, flags=re.IGNORECASE)

        # 0B. Strict Presenter vs. Character Separation Guard:
        # Never allow a studio presenter (Maya/host) and demonstration characters (mother/baby) to mix in the same image frame.
        has_demo_chars = bool(re.search(r'\b(mother|mom|baby|infant|toddler)\b', s, re.IGNORECASE))
        has_studio_host = bool(re.search(r'\b(maya|presenter|tv studio|studio wall|logo wall)\b', s, re.IGNORECASE))
        if has_demo_chars and has_studio_host:
            s = re.sub(r'\b(while\s+)?(maya|the\s+presenter|the\s+host)\s+(explains|narrates|watches|stands|speaks|in\s+the\s+studio)[^,.]*[,.]?\s*', '', s, flags=re.IGNORECASE).strip()
            s = re.sub(r'\b(in\s+the\s+tv\s+studio|at\s+the\s+studio\s+wall)\b', 'in a warm sunlit nursery', s, flags=re.IGNORECASE)

        # 1. Cultural food disambiguation: Vada -> physical doughnut fritter description
        if "golden-brown crispy savory fried doughnut fritter" not in s.lower():
            vada_regex = r'\b(a\s+)?(golden\s+)?(round\s+)?(vada|vadai|vadas|medu\s+vada)\b'
            vada_desc = "a round golden-brown crispy savory fried doughnut fritter with a center hole (medu vada snack, savory pastry, not fruit)"
            s = re.sub(vada_regex, vada_desc, s, flags=re.IGNORECASE)

        # 2. Universal Human & Animal Anatomical Grounding:
        combined_text = f"{s} {narration}".lower()

        # Check for Mother & Baby / Parent-Child Multi-Character Pair
        is_parent_child = bool(re.search(r'\b(mother|mom|parent|caregiver|family)\b', combined_text, re.IGNORECASE)) and bool(re.search(r'\b(baby|infant|toddler|child)\b', combined_text, re.IGNORECASE))
        if is_parent_child:
            if not any(k in s.lower() for k in ["both characters", "mother and baby clearly visible", "two-character"]):
                s = f"two-character medium shot featuring BOTH the loving mother and her adorable baby clearly visible together in the frame, mother warmly interacting with the baby, {s}"
        else:
            has_human = bool(re.search(r'\b(man|woman|elderly|person|grandmother|grandpa|grandfather|child|boy|girl|king|queen|knight|prince|princess|chef|farmer|villager|dadi|maya|presenter|host|teacher|doctor|scientist|astronaut|explorer|warrior|hero|seller|peddler|hat seller)\b', combined_text, re.IGNORECASE))
            if has_human:
                if not any(k in s.lower() for k in ["medium shot", "medium-wide", "three-quarter", "wide shot", "wide establishing", "low-angle", "character portrait", "full body", "full-body", "connected head", "two-character"]):
                    s = f"medium-wide shot of fully clothed character, {s}"

        # 2B. Material Grounding (Only for parent-child / baby RBIQ lessons):
        if is_parent_child:
            if "swing" in combined_text and not any(k in s.lower() for k in ["fabric swing", "infant swing", "cradle swing"]):
                s += ", the baby is safely seated in a cozy fabric infant swing, gently supported by the mother's loving hands"
            if "strawberry" in combined_text and "strawberry" not in s.lower():
                s += ", the mother is holding a fresh bright red ripe strawberry for the baby to observe and smell"
            if "mirror" in combined_text and not any(k in s.lower() for k in ["baby mirror", "floor mirror", "child-size mirror", "mirror"]):
                s += ", the mother is holding a round child-safe baby mirror reflecting both smiling faces"

        # 2C. Environmental Color-Bleed Prevention (Eliminates green skin and green studios):
        if "mint" in s.lower() or "green" in s.lower():
            s = re.sub(r'\b(in\s+(the\s+)?)?(mint[- ]green studio|green studio)\b', 'in the bright modern educational studio with warm neutral cream lighting and RBIQ logo wall', s, flags=re.IGNORECASE)
            s = re.sub(r'\b(mint[- ]green background|green background)\b', 'neutral warm cream and wood studio background with RBIQ logo wall', s, flags=re.IGNORECASE)
            if "maya" in s.lower() and "warm radiant" not in s.lower():
                s += ", Maya has natural warm radiant human skin tone and healthy authentic facial complexion (never green skin)"

        # 2D. Universal animal full-body grounding:
        # AI image generators tend to render ONLY the head/face of animals (monkeys, dogs, cats, lions, etc.)
        # For EVERY animal found in the scene, inject a full-body anchor so the whole creature is visible.
        ANIMAL_ANATOMY = {
            # animal keyword -> (body parts descriptor, locomotion descriptor)
            "monkey":    ("four limbs, fur-covered body, long curling tail", "arms and legs visible"),
            "monkeys":   ("four limbs, fur-covered body, long curling tails", "arms and legs visible"),
            "dog":       ("four paws, fur-covered body, tail wagging", "standing or sitting"),
            "puppy":     ("four small paws, fluffy body, short wagging tail", "sitting or trotting"),
            "cat":       ("four paws, sleek body, long tail", "sitting or prowling"),
            "kitten":    ("four tiny paws, fluffy body, upright tail", "sitting or playing"),
            "lion":      ("four strong paws, muscular body, full mane, long tail with tuft", "standing"),
            "tiger":     ("four powerful legs, striped body, long tail", "prowling or standing"),
            "bear":      ("four stocky paws, large rounded body, short tail", "standing or sitting"),
            "wolf":      ("four paws, bushy tail, lean muscular body", "standing or howling"),
            "elephant":  ("four pillar-like legs, massive body, long trunk, large ears, short tail", "standing"),
            "rabbit":    ("four legs with long hind legs, fluffy tail, tall ears", "sitting upright"),
            "deer":      ("four slender hooves, graceful body, short tail, antlers", "standing"),
            "horse":     ("four hooves, muscular body, flowing mane and tail", "standing or running"),
            "fox":       ("four paws, bushy tail, slender body, pointed ears", "trotting or sitting"),
            "jackal":    ("four paws, lean body, bushy tail, pointed ears", "standing"),
            "snake":     ("long coiled body, no limbs, scales visible from head to tail-tip", "coiled or slithering"),
            "crocodile": ("four short legs, long scaly body, wide snout, long tail", "lying or walking"),
            "eagle":     ("two taloned feet, large body, broad wings, hooked beak, tail feathers", "perched or soaring"),
            "owl":       ("two taloned feet, rounded body, large eyes, two wings", "perched on branch"),
            "crow":      ("two taloned feet, black body, two wings, beak", "perched or flying"),
            "bird":      ("two feet, full-body feathers, two wings, beak and tail feathers", "perched or in flight"),
            "sparrow":   ("two tiny feet, small body, two wings, short beak", "perched"),
            "falcon":    ("two taloned feet, streamlined body, two wings, hooked beak", "perched or diving"),
            "dragon":    ("four legs, large body, two wings, long tail, scales", "standing or flying"),
            "dinosaur":  ("four legs or two legs plus tail, full scaly body", "standing"),
        }

        animal_grounded = False
        for animal_key, (body_parts, locomotion) in ANIMAL_ANATOMY.items():
            if re.search(rf'\b{re.escape(animal_key)}\b', s, re.IGNORECASE):
                already_grounded = any(phrase in s.lower() for phrase in [
                    "full-body", "full body", "head to tail", "complete body", "whole body",
                    "complete animal", "cohesive animal", "natural connected", "connected body"
                ])
                if not already_grounded:
                    s = f"wide shot showing full-body {animal_key} from head to tail with {body_parts}, {s}"
                    animal_grounded = True
                    break

        if not animal_grounded:
            has_animal = bool(re.search(r'\b(animal|animals|creature|wildlife|frog|turtle|tortoise|hare|giraffe|zebra|penguin|duck|swan|goat|sheep|cow|buffalo|camel|kangaroo|squirrel|parrot|peacock|fox|jackal|crow|bird|lion|tiger|bear|wolf|dog|puppy|cat|rabbit|deer|monkey|monkeys|elephant|eagle|owl|sparrow|falcon|crocodile|dragon|dinosaur|snake|horse)\b', s, re.IGNORECASE))
            if has_animal and not any(k in s.lower() for k in ["connected head", "cohesive animal", "complete animal", "avian anatomy", "connected body", "natural connected", "full-body", "full body", "head to tail"]):
                s = f"wide shot showing full-body animal from head to tail, {s}"

        # 3. Character Model Consistency: Fox / Jackal in Disney Pixar style
        # FLUX produces deformed deer when prompted with 'golden jackal'. Re-anchoring to cute Pixar fox guarantees adorable results.
        if "charming disney pixar red fox" not in s.lower():
            fox_regex = r'\b(a\s+)?(golden\s+)?(jackal|jackals|sly\s+jackal|clever\s+jackal|fox)\b'
            fox_desc = "medium shot of a clever charming Disney Pixar red fox character with cute pointed ears, warm amber eyes, and a fluffy bushy tail, complete cohesive animal anatomy with natural connected head and body"
            s = re.sub(fox_regex, fox_desc, s, flags=re.IGNORECASE)

        # 3. Character Model Consistency: Crow in Disney Pixar style
        if "charming stylized disney pixar black crow" not in s.lower():
            crow_regex = r'\b(a\s+)?(black\s+crow|crow|curious\s+crow|shiny\s+crow)\b'
            crow_desc = "medium shot of a charming stylized Disney Pixar black crow character with glossy feathers, big expressive eyes, and dark beak, complete cohesive bird anatomy with natural connected head and wings"
            s = re.sub(crow_regex, crow_desc, s, flags=re.IGNORECASE)

        # 4. Character Model Consistency: Grandmother ONLY when scene is actually about the kitchen / grandmother
        # Explicitly specifies full upper body with connected head, neck and shoulders to eliminate detached/floating heads
        if "adorable disney pixar elderly indian grandmother" not in s.lower():
            grandma_scene = any(w in s.lower() for w in ["grandmother", "grandma", "paati", "elderly woman", "kitchen", "cooking stove", "clay stove", "frying"])
            if grandma_scene:
                grandma_anchor = "medium-wide shot of an adorable Disney Pixar elderly Indian grandmother character named Dadi, fully clothed with natural connected head, neck and shoulders, silver hair in a neat bun, round kind expressive eyes, wearing a traditional yellow and red cotton saree, standing cheerfully beside her rustic open-air clay stove"
                s = re.sub(r'\b(an?\s+)?(elderly grandmother|grandmother|grandma|paati|elderly woman)(\s+(character\s+)?named\s+dadi)?\b', grandma_anchor, s, flags=re.IGNORECASE)
                if "dadi" not in s.lower() and ("stove" in s.lower() or "kitchen" in s.lower()):
                    s = f"{grandma_anchor}, {s}"

        # 5. Tree Height & Elevation (only when a character/animal is perched high in a tree)
        if re.search(r'\b(perched|high up|top branches)\b', s, re.IGNORECASE) and "fox" not in s.lower():
            if not any(w in s.lower() for w in ["towering", "elevation", "far below", "vertical scale"]):
                s += ", towering tall tree canopy with the forest floor far below, dramatic vertical scale"

        # 6. Remove rogue student / teacher / classroom words if not in narration
        if not re.search(r'\b(student|students|teacher|professor|school|classroom)\b', narration, re.IGNORECASE):
            s = re.sub(r'\b(highlighting\s+student\s+exploration|student\s+exploration|student|students|classroom|school)\b', '', s, flags=re.IGNORECASE)

        # 7. Remove toxic negative words that confuse FLUX
        toxic_negatives = [
            r'no animal hybrid', r'no hybrid animal', r'no chimera',
            r'no morphed heads or bodies', r'no morphed heads', r'no morphed limbs',
            r'distinct separate character anatomy', r'distinct character anatomy',
            r'distinct separate animals in distinct positions, realistic anatomy'
        ]
        for tn in toxic_negatives:
            s = re.sub(tn, '', s, flags=re.IGNORECASE)

        s = re.sub(r'\s*,\s*', ', ', s)
        s = re.sub(r',\s*,+', ', ', s)
        return s.strip(', ')

    def _clean_script_text(self, text: str) -> str:
        """Removes LMS, pedagogical guide headers, and formatting artifacts."""
        cleaned = re.sub(r'(?i)(Parent/LMS guide|LMS guide|Teacher guide|Guide|Targeted development|Safety|Step \d+)[:\-]', '', text)
        cleaned = re.sub(r'\[.*?\]|\(.*?\)', '', cleaned)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        return cleaned

    def _infer_scene_elements(
        self,
        narration: str,
        concept: str,
        custom_char: Optional[str] = None,
        custom_env: Optional[str] = None
    ) -> tuple[str, str, str, str]:
        """
        Analyzes the scene's content to determine:
          1. Character (e.g. mother and baby, pirate, chef, scientist, cute puppy)
          2. Environment setting (e.g. cozy nursery with floor mirror, island beach, kitchen, lab)
          3. Visual action (what is physically happening in the 16:9 frame)
          4. Facial motion prompt (natural blinking, expressions, smile, gestures)
        """
        combined = f"{concept} {narration}".lower()
        cleaned_text = self._clean_script_text(concept if len(concept) > 20 else narration)

        # 1. Baby / Infant / Toddler / Sensory Play
        if any(k in combined for k in ["baby", "infant", "toddler", "mirror play", "baby mirror", "caregiver", "sensory", "nursery", "parent"]):
            char = (
                custom_char.strip() if custom_char and custom_char.strip() else
                "Loving caring mother and an adorable happy 8-month-old baby with two large bright expressive eyes, a cute button nose, rosy cheeks, and a joyful smile, perfect facial symmetry, complete well-formed human anatomy"
            )
            setting = (
                custom_env.strip() if custom_env and custom_env.strip() else
                "warm sunlit cozy nursery playroom, soft pastel playmat, baby-safe floor mirror reflecting the baby"
            )
            action = "the happy baby looking curiously into the floor mirror at their reflection, smiling and clapping small hands delightedly with mother"
            motion = (
                "Baby smiling delightfully with open-mouthed joy, natural eye blinking, gentle curious head tilting, "
                "clapping small hands, mother smiling warmly with affectionate eye contact"
            )
            return char, setting, action, motion

        # 2. Puppy / Dog / Pets / Wildlife / Animals
        if any(k in combined for k in ["puppy", "dog", "bark", "barking", "kitten", "cat", "pet", "animal", "lion", "bear", "bird", "rabbit"]):
            animal_name = "golden retriever puppy"
            for a in ["puppy", "dog", "kitten", "cat", "rabbit", "bear", "lion", "elephant", "bird", "fox"]:
                if a in combined:
                    animal_name = a
                    break
            char = (
                custom_char.strip() if custom_char and custom_char.strip() else
                f"Cute fluffy {animal_name} with shiny expressive dark eyes and friendly energetic posture"
            )
            setting = (
                custom_env.strip() if custom_env and custom_env.strip() else
                "vibrant sunny green park with blooming wildflowers, soft golden morning light and lush grass"
            )
            action = f"the playful {animal_name} trotting forward happily, tilting its head with lively curious expression"
            motion = "Playful head tilt, shiny blinking eyes, cheerful open-mouth panting or barking motion, lively energetic movement"
            return char, setting, action, motion

        # 3. Pirate / Treasure Island / Adventure
        if any(k in combined for k in ["pirate", "treasure", "ship", "ocean", "island", "sea", "captain", "sword"]):
            char = (
                custom_char.strip() if custom_char and custom_char.strip() else
                "Charismatic expressive pirate with weathered tricorn hat, rustic adventurer coat, and deeply emotive eyes"
            )
            setting = (
                custom_env.strip() if custom_env and custom_env.strip() else
                "windswept tropical treasure island beach with turquoise waves, palm trees, and an open rustic wooden chest on white sand"
            )
            action = "the pirate kneeling beside an ancient glowing treasure chest, showing heartfelt emotion and wonder"
            motion = "Deeply expressive emotive facial animation, natural eye blinking, subtle head movement, authentic gesturing"
            return char, setting, action, motion

        # 4. Cooking / Baking / Kitchen / Chef
        if any(k in combined for k in ["cook", "chef", "recipe", "kitchen", "baking", "bake", "cake", "food", "dish", "meal", "ingredient"]):
            char = (
                custom_char.strip() if custom_char and custom_char.strip() else
                "Cheerful passionate chef in crisp white chef jacket and apron with friendly warm smile"
            )
            setting = (
                custom_env.strip() if custom_env and custom_env.strip() else
                "bright modern rustic kitchen with warm wooden shelves, marble countertop, and fresh colorful ingredients"
            )
            action = "the chef demonstrating culinary preparation with fresh ingredients and welcoming enthusiasm"
            motion = "Warm welcoming smile, direct eye contact with camera, expressive nodding, natural eye blinking, engaging hand gestures"
            return char, setting, action, motion

        # 5. Space / Astronomy / Planet / Gravity / Universe
        if any(k in combined for k in ["space", "planet", "orbit", "solar", "star", "galaxy", "gravity", "universe", "astronaut", "cosmos"]):
            char = (
                custom_char.strip() if custom_char and custom_char.strip() else
                "Curious enthusiastic astronomer in modern explorer jumpsuit with expressive bright eyes"
            )
            setting = (
                custom_env.strip() if custom_env and custom_env.strip() else
                "futuristic astronomy observatory planetarium with floating luminous 3D planetary orbits and nebula projections"
            )
            action = "exploring floating luminous planetary models and gravitational cosmic orbits"
            motion = "Awe-inspired wide smile, expressive blinking eyes, enthusiastic pointing and engaging presentation gestures"
            return char, setting, action, motion

        # 6. Biology / Cells / DNA / Plants / Photosynthesis
        if any(k in combined for k in ["plant", "photosynthesis", "leaf", "chloroplast", "cell", "dna", "microscope", "biology", "molecule"]):
            char = (
                custom_char.strip() if custom_char and custom_char.strip() else
                "Curious nature researcher in casual field jacket with warm friendly demeanor and magnifying glass"
            )
            setting = (
                custom_env.strip() if custom_env and custom_env.strip() else
                "glowing botanical greenhouse laboratory surrounded by vibrant living plant leaves absorbing golden sunlight"
            )
            action = "observing living plant structures and transparent 3D holographic cellular models"
            motion = "Curious warm smile, engaged eye contact, gentle inquisitive head nod, natural blinking"
            return char, setting, action, motion

        # 7. Science / Physics / Chemistry / Discovery
        if any(k in combined for k in ["science", "scientist", "physics", "chemistry", "experiment", "laboratory", "lab"]):
            char = (
                custom_char.strip() if custom_char and custom_char.strip() else
                "Enthusiastic curious scientist in clean modern lab attire with stylish glasses and engaging warm smile"
            )
            setting = (
                custom_env.strip() if custom_env and custom_env.strip() else
                "high-tech modern science laboratory with glowing interactive holographic diagrams and clean ambient lighting"
            )
            action = "demonstrating an exciting scientific principle with interactive glowing models"
            motion = "Enthusiastic warm smile, direct eye contact with camera, natural eye blinking, lively demonstrative gestures"
            return char, setting, action, motion

        # 8. Doctor / Healthcare / Medicine / Clinic
        if any(k in combined for k in ["doctor", "nurse", "hospital", "clinic", "health", "medicine", "patient"]):
            char = (
                custom_char.strip() if custom_char and custom_char.strip() else
                "Compassionate healthcare professional in clean modern scrubs with stethoscope and comforting warm smile"
            )
            setting = (
                custom_env.strip() if custom_env and custom_env.strip() else
                "contemporary bright wellness clinic with calm natural lighting and soothing decor"
            )
            action = "providing reassuring health and wellness guidance with genuine empathy"
            motion = "Comforting gentle smile, reassuring eye contact, attentive nodding, natural blinking"
            return char, setting, action, motion

        # 9. Teacher / Educator (ONLY if explicitly mentioned in user prompt or character request!)
        if any(k in combined for k in ["teacher", "professor", "instructor", "lecturer"]):
            char = (
                custom_char.strip() if custom_char and custom_char.strip() else
                "Friendly charismatic educator with warm expressive smile and engaging presence"
            )
            setting = (
                custom_env.strip() if custom_env and custom_env.strip() else
                "vibrant modern interactive learning studio with colorful educational visuals and warm ambient lighting"
            )
            action = "presenting the concept with welcoming clarity"
            motion = "Warm friendly smile, direct engaging eye contact, natural blinking, expressive head nods"
            return char, setting, action, motion

        # 10. General / Custom Fallback
        char = (
            custom_char.strip() if custom_char and custom_char.strip() else
            "Expressive friendly character with warm natural facial features and engaging smile"
        )
        setting = (
            custom_env.strip() if custom_env and custom_env.strip() else
            "beautifully lit atmospheric studio setting matching the theme with soft depth of field"
        )
        action_summary = cleaned_text[:80] if cleaned_text else "the main concept"
        action = f"engaging with {action_summary}"
        motion = "Warm friendly smile, direct eye contact with camera, natural eye blinking, gentle nodding motion, lively gestures"
        return char, setting, action, motion

design_agent = DesignAgent()
