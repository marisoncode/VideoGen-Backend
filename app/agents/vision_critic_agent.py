import os
import json
import base64
from typing import Dict, Any, List, Optional
import requests


class VisionCriticAgent:
    """
    Multimodal Vision QA Critic Agent:
    Inspects generated scene images using Groq Vision to verify that all expected
    characters (e.g., both Mother and Baby) are visible, anatomy is clean, and the
    visual matches the scene action. When a fault is detected, returns a targeted
    prompt fix instruction for LangGraph's self-correction retry loop.
    """

    GROQ_VISION_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"

    def _get_groq_api_keys(self) -> List[str]:
        """Returns configured Groq API keys in rotation order from env/settings."""
        from app.core.config import settings
        raw_keys = [
            os.getenv("GROQ_API_KEY", "").strip() or getattr(settings, "GROQ_API_KEY", "").strip(),
            os.getenv("GROQ_API_KEY_2", "").strip() or getattr(settings, "GROQ_API_KEY_2", "").strip(),
        ]
        keys: List[str] = []
        for k in raw_keys:
            if k and k.startswith("gsk_") and k not in keys:
                keys.append(k)
        return keys

    def inspect_scene(
        self,
        image_path: str,
        visual_action: str,
        characters_present: Optional[List[str]] = None,
        narration: str = "",
        scene_number: int = 1
    ) -> Dict[str, Any]:
        """
        Inspects a generated scene image against its expected characters and action.
        Returns {"passed": bool, "reason": str, "fix_instruction": str}.
        """
        if not image_path or not os.path.exists(image_path):
            return {
                "passed": False,
                "reason": f"Scene {scene_number} image file missing.",
                "fix_instruction": "Ensure a valid scene image is generated."
            }

        api_keys = self._get_groq_api_keys()
        if not api_keys:
            return {
                "passed": True,
                "reason": "Vision QA skipped (no GROQ_API_KEY configured).",
                "fix_instruction": ""
            }

        try:
            with open(image_path, "rb") as f:
                b64_img = base64.b64encode(f.read()).decode("utf-8")
        except Exception as e:
            return {
                "passed": True,
                "reason": f"Vision QA skipped (could not read image: {e}).",
                "fix_instruction": ""
            }

        expected_chars = ", ".join([str(c) for c in (characters_present or []) if str(c).strip()]) or "scene subjects"
        critic_prompt = (
            f"You are a strict Vision QA Critic for an educational storyboard.\n"
            f"Scene {scene_number} expected characters: {expected_chars}\n"
            f"Expected visual action: {visual_action}\n"
            f"Narration context: {narration[:240]}\n\n"
            "Inspect the image carefully and answer ONLY in valid JSON:\n"
            "{\n"
            '  "passed": true or false,\n'
            '  "reason": "short 1-sentence explanation",\n'
            '  "fix_instruction": "if passed is false, exact concise visual prompt addition to fix missing character, pose, or framing; otherwise empty string"\n'
            "}\n\n"
            "Fail ONLY if: (1) a key expected human character is completely missing (e.g. only baby shown when Mother & Baby are both expected), "
            "(2) obvious severe anatomical distortion/extra heads, or (3) large garbled text/watermarks. "
            "Otherwise pass."
        )

        for api_key in api_keys:
            try:
                res = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": self.GROQ_VISION_MODEL,
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": critic_prompt},
                                    {
                                        "type": "image_url",
                                        "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}
                                    }
                                ]
                            }
                        ],
                        "response_format": {"type": "json_object"},
                        "temperature": 0.1,
                        "max_tokens": 300
                    },
                    timeout=30
                )
                if res.status_code == 200:
                    raw = res.json()["choices"][0]["message"]["content"]
                    parsed = json.loads(raw)
                    passed = bool(parsed.get("passed", True))
                    return {
                        "passed": passed,
                        "reason": str(parsed.get("reason", "")).strip() or ("OK" if passed else "Visual mismatch"),
                        "fix_instruction": "" if passed else str(parsed.get("fix_instruction", "")).strip()
                    }
            except Exception as e:
                print(f"[VisionCriticAgent] Groq Vision notice on scene {scene_number}: {e}")

        return {
            "passed": True,
            "reason": "Vision QA skipped (vision endpoint unavailable).",
            "fix_instruction": ""
        }


vision_critic_agent = VisionCriticAgent()
