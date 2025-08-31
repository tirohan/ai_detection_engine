import json
import hashlib
import asyncio
import time
import logging
from typing import Optional, Dict, Any, List
from io import BytesIO

import google.generativeai as genai
from PIL import Image

from ..config import settings
from ..schemas.detection import Phase1Response, Phase2Response, Phase1Defect, Phase2Defect
from ..schemas.enums import DefectClass, Panel, ViewTag, Severity
from ..utils.hashing import compute_prompt_hash

logger = logging.getLogger(__name__)


class GeminiTwoPhaseClient:
    """Two-phase Gemini Vision client for car damage detection"""
    
    def __init__(self):
        genai.configure(api_key=settings.gemini_api_key)
        self.model = genai.GenerativeModel(settings.gemini_model)
        self.system_instruction = self._get_system_instruction()
        self.phase1_template = self._get_phase1_template()
        self.phase2_template = self._get_phase2_template()
        self.prompt_hash = self._compute_prompt_hash()
        self.max_retries = 2
        
    def _get_system_instruction(self) -> str:
        """Shared system instruction for both phases"""
        return """You are a strict JSON generator. Return ONLY valid JSON that exactly matches the provided schema. No extra fields, no comments, no explanations. Classes must be one of the enumerated values. Bounding boxes must be normalized [xmin, ymin, xmax, ymax] with 0 ≤ xmin < xmax ≤ 1 and 0 ≤ ymin < ymax ≤ 1. If uncertain, exclude the detection."""
    
    def _get_phase1_template(self) -> str:
        """Phase 1 (Propose) - recall-oriented candidate detection"""
        defect_classes = [e.value for e in DefectClass]
        
        return f"""Be recall-oriented. Prefer including borderline defects rather than missing them.
        
Detect these exact classes only: {defect_classes}

Return JSON matching this schema:
{{
  "defects": [
    {{
      "class": "scratch",
      "confidence": 0.82,
      "bbox_norm": [0.123, 0.456, 0.234, 0.489]
    }}
  ]
}}

Few-shot examples:

Example 1 - Multi-defect:
{{
  "defects": [
    {{
      "class": "dent",
      "confidence": 0.75,
      "bbox_norm": [0.1, 0.3, 0.25, 0.5]
    }},
    {{
      "class": "scratch",
      "confidence": 0.68,
      "bbox_norm": [0.6, 0.2, 0.85, 0.4]
    }}
  ]
}}

Example 2 - No defects:
{{
  "defects": []
}}

Only normalized boxes; confidence ∈ [0,1]. Drop anything not in the enum."""
    
    def _get_phase2_template(self) -> str:
        """Phase 2 (Referee) - precision-oriented with panel and reasoning"""
        panel_enum = [e.value for e in Panel]
        
        return f"""Be precision-oriented. Remove duplicates and low-confidence items.

Panel enum: {panel_enum}
Attach panel from the enum if reasonably inferable; else omit the key.

Return JSON matching this schema:
{{
  "defects": [
    {{
      "class": "scratch",
      "confidence": 0.78,
      "bbox_norm": [0.123, 0.456, 0.234, 0.489],
      "panel": "door_front_left",
      "reasoning": "elongated linear abrasion crossing door seam",
      "severity_proposed": "moderate"
    }}
  ]
}}

Few-shot examples:

Example 1 - Confirmed defects:
{{
  "defects": [
    {{
      "class": "dent",
      "confidence": 0.85,
      "bbox_norm": [0.1, 0.3, 0.25, 0.5],
      "panel": "door_front_left",
      "reasoning": "circular depression with paint deformation",
      "severity_proposed": "moderate"
    }}
  ]
}}

Example 2 - No confirmed defects:
{{
  "defects": []
}}

Propose severity_proposed, but final severity is determined by the service."""
    
    def _compute_prompt_hash(self) -> str:
        """Compute deterministic hash of prompt templates and schemas"""
        schema_examples = {
            "phase1": {"defects": [{"class": "scratch", "confidence": 0.82, "bbox_norm": [0.123, 0.456, 0.234, 0.489]}]},
            "phase2": {"defects": [{"class": "scratch", "confidence": 0.78, "bbox_norm": [0.123, 0.456, 0.234, 0.489], "panel": "door_front_left", "reasoning": "elongated linear abrasion crossing door seam", "severity_proposed": "moderate"}]}
        }
        
        return compute_prompt_hash(
            system_instruction=self.system_instruction,
            phase1_template=self.phase1_template,
            phase2_template=self.phase2_template,
            defect_classes=[e.value for e in DefectClass],
            panel_enum=[e.value for e in Panel],
            severity_enum=[e.value for e in Severity],
            schema_examples=schema_examples
        )

    async def propose(self, image_bytes: bytes) -> Optional[Phase1Response]:
        """
        Phase 1: Propose candidate defects with high recall.
        
        Args:
            image_bytes: Raw image data
            
        Returns:
            Phase1Response with candidate detections or None on failure
        """
        image = self._load_image(image_bytes)
        if not image:
            return None
        
        prompt = f"{self.system_instruction}\n\n{self.phase1_template}"
        
        for attempt in range(self.max_retries + 1):
            start_time = time.time()
            
            try:
                response = await asyncio.wait_for(
                    self._call_gemini_api(image, prompt),
                    timeout=settings.gemini_timeout_s
                )
                
                if not response or not response.text:
                    logger.warning(f"Empty response from Gemini Phase 1, attempt {attempt + 1}")
                    continue
                
                # Parse and validate response
                result = self._parse_phase1_response(response.text)
                if result:
                    duration = time.time() - start_time
                    logger.info(f"Phase 1 success: {len(result.defects)} candidates ({duration:.2f}s)")
                    return result
                else:
                    logger.warning(f"Failed to parse Phase 1 response, attempt {attempt + 1}")
                    if attempt < self.max_retries:
                        await asyncio.sleep(0.5)  # Brief delay before retry
                        
            except asyncio.TimeoutError:
                logger.error(f"Phase 1 timeout, attempt {attempt + 1}")
            except Exception as e:
                logger.error(f"Phase 1 error: {e}, attempt {attempt + 1}")
        
        # All retries failed
        logger.error("Phase 1 failed after all retries")
        return None
    
    async def referee(
        self, 
        image_bytes: bytes, 
        cleaned_candidates: List[Dict[str, Any]], 
        view_tag: ViewTag
    ) -> Optional[Phase2Response]:
        """
        Phase 2: Referee - confirm/trim candidates and add panel/reasoning.
        
        Args:
            image_bytes: Raw image data
            cleaned_candidates: Heuristically cleaned Phase 1 candidates
            view_tag: Current view for panel mapping hints
            
        Returns:
            Phase2Response with confirmed detections or None on failure
        """
        image = self._load_image(image_bytes)
        if not image:
            return None
        
        # Build candidate context for Phase 2
        candidate_context = self._format_candidates_for_phase2(cleaned_candidates)
        panel_hints = self._get_panel_hints_for_view(view_tag)
        
        prompt = f"""{self.system_instruction}

{self.phase2_template}

View: {view_tag.value}
Panel mapping hints for this view: {panel_hints}

Candidate detections to review:
{candidate_context}"""
        
        for attempt in range(self.max_retries + 1):
            start_time = time.time()
            
            try:
                response = await asyncio.wait_for(
                    self._call_gemini_api(image, prompt),
                    timeout=settings.gemini_timeout_s
                )
                
                if not response or not response.text:
                    logger.warning(f"Empty response from Gemini Phase 2, attempt {attempt + 1}")
                    continue
                
                # Parse and validate response
                result = self._parse_phase2_response(response.text)
                if result:
                    duration = time.time() - start_time
                    logger.info(f"Phase 2 success: {len(result.defects)} confirmed ({duration:.2f}s)")
                    return result
                else:
                    logger.warning(f"Failed to parse Phase 2 response, attempt {attempt + 1}")
                    if attempt < self.max_retries:
                        await asyncio.sleep(0.5)  # Brief delay before retry
                        
            except asyncio.TimeoutError:
                logger.error(f"Phase 2 timeout, attempt {attempt + 1}")
            except Exception as e:
                logger.error(f"Phase 2 error: {e}, attempt {attempt + 1}")
        
        # All retries failed - return empty result to avoid blocking pipeline
        logger.error("Phase 2 failed after all retries, returning empty result")
        return Phase2Response(defects=[])

    def _load_image(self, image_bytes: bytes) -> Optional[Image.Image]:
        """Load and validate image from bytes"""
        try:
            return Image.open(BytesIO(image_bytes))
        except Exception as e:
            logger.error(f"Failed to load image: {e}")
            return None
    
    async def _call_gemini_api(self, image: Image.Image, prompt: str):
        """Make async Gemini API call"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.model.generate_content([prompt, image])
        )
    
    def _parse_phase1_response(self, response_text: str) -> Optional[Phase1Response]:
        """Parse Phase 1 JSON response with strict validation"""
        json_text = self._extract_json_from_response(response_text)
        if not json_text:
            logger.warning("No JSON found in Phase 1 response")
            return None
        
        try:
            data = json.loads(json_text)
            
            # Validate schema
            if "defects" not in data:
                logger.warning("Missing 'defects' field in Phase 1 response")
                return None
            
            # Validate each defect
            valid_defects = []
            for defect_data in data["defects"]:
                try:
                    defect = Phase1Defect(**defect_data)
                    valid_defects.append(defect)
                except Exception as e:
                    logger.warning(f"Invalid Phase 1 defect: {e}")
                    # Skip invalid defects but continue processing
                    continue
            
            return Phase1Response(defects=valid_defects)
            
        except json.JSONDecodeError as e:
            logger.error(f"Phase 1 JSON parse error: {e}")
            return None
        except Exception as e:
            logger.error(f"Phase 1 validation error: {e}")
            return None
    
    def _parse_phase2_response(self, response_text: str) -> Optional[Phase2Response]:
        """Parse Phase 2 JSON response with strict validation"""
        json_text = self._extract_json_from_response(response_text)
        if not json_text:
            logger.warning("No JSON found in Phase 2 response")
            return None
        
        try:
            data = json.loads(json_text)
            
            # Validate schema
            if "defects" not in data:
                logger.warning("Missing 'defects' field in Phase 2 response")
                return None
            
            # Validate each defect
            valid_defects = []
            for defect_data in data["defects"]:
                try:
                    defect = Phase2Defect(**defect_data)
                    valid_defects.append(defect)
                except Exception as e:
                    logger.warning(f"Invalid Phase 2 defect: {e}")
                    # Skip invalid defects but continue processing
                    continue
            
            return Phase2Response(defects=valid_defects)
            
        except json.JSONDecodeError as e:
            logger.error(f"Phase 2 JSON parse error: {e}")
            return None
        except Exception as e:
            logger.error(f"Phase 2 validation error: {e}")
            return None
    
    def _extract_json_from_response(self, text: str) -> Optional[str]:
        """Extract JSON from potentially mixed response content"""
        text = text.strip()
        
        # Remove markdown code blocks
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        
        # Find JSON object
        start = text.find('{')
        if start == -1:
            return None
        
        # Find matching closing brace
        brace_count = 0
        for i, char in enumerate(text[start:], start):
            if char == '{':
                brace_count += 1
            elif char == '}':
                brace_count -= 1
                if brace_count == 0:
                    return text[start:i+1]
        
        return None
    
    def _format_candidates_for_phase2(self, candidates: List[Dict[str, Any]]) -> str:
        """Format cleaned candidates for Phase 2 context"""
        if not candidates:
            return "No candidates to review."
        
        formatted = []
        for i, candidate in enumerate(candidates):
            formatted.append(
                f"{i+1}. {candidate['class']} (conf: {candidate['confidence']:.2f}, "
                f"bbox: {candidate['bbox_norm']})"
            )
        
        return "\n".join(formatted)
    
    def _get_panel_hints_for_view(self, view_tag: ViewTag) -> str:
        """Get panel mapping hints for specific view"""
        panel_hints = {
            ViewTag.FRONT_LEFT: ["door_front_left", "fender_front_left", "bumper_front", "glass_left"],
            ViewTag.FRONT_RIGHT: ["door_front_right", "fender_front_right", "bumper_front", "glass_right"],
            ViewTag.SIDE_LEFT: ["door_front_left", "door_rear_left", "rocker_left", "glass_left"],
            ViewTag.SIDE_RIGHT: ["door_front_right", "door_rear_right", "rocker_right", "glass_right"],
            ViewTag.REAR: ["bumper_rear", "trunk", "glass_rear", "camera_rear"],
        }
        
        return ", ".join(panel_hints.get(view_tag, []))
    
    def get_model_version(self) -> Dict[str, str]:
        """Return model version with prompt hash"""
        return {
            "name": settings.gemini_model,
            "prompt_hash": self.prompt_hash
        }


# Global client instance
gemini_client = GeminiTwoPhaseClient()