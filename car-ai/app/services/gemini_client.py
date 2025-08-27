import json
import hashlib
import asyncio
from typing import Optional, Dict, Any
import google.generativeai as genai
from PIL import Image
import io
from ..config import settings
from ..schemas.inspections import GeminiDetectionResult
from ..utils.logging import get_logger
from ..telemetry import gemini_api_duration
import time


logger = get_logger(__name__)


class GeminiClient:
    def __init__(self):
        genai.configure(api_key=settings.gemini_api_key)
        self.model = genai.GenerativeModel(settings.gemini_model)
        self.prompt_template = self._get_detection_prompt()
        self.prompt_hash = hashlib.sha256(self.prompt_template.encode()).hexdigest()[:12]
    
    def _get_detection_prompt(self) -> str:
        return '''You are a strict visual inspector for car exterior damage.
VIN: {vin}. View: {view_tag}.
Return STRICT JSON only.

Detect exactly these 16 classes:
["dent","scratch","stone_chip","door_damage","glass_crack","hole",
 "scuff_paint_transfer","paint_chip","ding","clearcoat_peel",
 "sill_rocker_damage","crease","fading","hail_pockmarks","oxidation",
 "reverse_camera_crack"]

For each detection return:
- class (one of 16)
- confidence [0..1]
- bbox [x,y,w,h] pixels (original resolution)
- severity {"minor","moderate","severe"} with these rubrics:
  dent: ≤20mm shallow=minor; 20–60mm or curvature change=moderate; crease/deformation=severe
  scratch: ≤20mm=minor; 20–60mm or through paint=moderate; >60mm/substrate visible=severe
  stone_chip/paint_chip: ≤5mm=minor; 6–15mm=moderate; >15mm/edge-critical=severe
  glass_crack: ≤25mm hairline=minor; >25mm/branching=moderate; in driver sweep/multi-zone=severe
  hole: ≤5mm=minor; 6–15mm=moderate; >15mm/structural=severe
  scuff_paint_transfer: light removable=minor; repaint likely=moderate; deep abrasion=severe
  door_damage: cosmetic only=minor; panel/edge repair=moderate; function impaired=severe
  (others: best-judgment mapping)

- panel one of:
["front_bumper","rear_bumper","hood","roof","trunk",
 "door_front_left","door_front_right","door_rear_left","door_rear_right",
 "fender_fl","fender_fr","fender_rl","fender_rr",
 "sill_rocker","windshield","window_fl","window_fr","window_rl","window_rr",
 "camera_module","other"]

- reasoning: concise evidence (<=25 words)

Also return "reasoning_image" (<=25 words) summarizing this image.

Output STRICT JSON:
{
  "image_width": W,
  "image_height": H,
  "defects":[
    {"class":"scratch","confidence":0.87,"bbox":[x,y,w,h],
     "severity":"moderate","panel":"door_front_left",
     "reasoning":"linear groove, edges expose primer, ~40mm"}
  ],
  "reasoning_image":"one moderate scratch on left front door; no cracks"
}
If none: {"image_width":W,"image_height":H,"defects":[],"reasoning_image":"no clear defects"}'''

    async def detect_damage(
        self,
        image_bytes: bytes,
        vin: str,
        view_tag: str,
        image_width: int,
        image_height: int
    ) -> Optional[GeminiDetectionResult]:
        """
        Call Gemini 2.5 Flash to detect damage in image.
        Returns parsed detection result or None on failure.
        """
        start_time = time.time()
        status = "success"
        
        try:
            image = Image.open(io.BytesIO(image_bytes))
            
            prompt = self.prompt_template.format(
                vin=vin,
                view_tag=view_tag
            )
            
            response = await asyncio.wait_for(
                self._call_gemini(image, prompt),
                timeout=settings.gemini_timeout_s
            )
            
            if not response or not response.text:
                logger.error("Empty response from Gemini", vin=vin, view_tag=view_tag)
                status = "empty_response"
                return None
            
            result = self._parse_response(response.text, image_width, image_height)
            
            if result:
                logger.info(
                    "Gemini detection successful",
                    vin=vin,
                    view_tag=view_tag,
                    detections_count=len(result.defects)
                )
            else:
                status = "parse_failed"
                
            return result
            
        except asyncio.TimeoutError:
            logger.error("Gemini API timeout", vin=vin, view_tag=view_tag)
            status = "timeout"
            return None
        except Exception as e:
            logger.error("Gemini API error", error=str(e), vin=vin, view_tag=view_tag)
            status = "error"
            return None
        finally:
            duration = time.time() - start_time
            gemini_api_duration.labels(status=status).observe(duration)

    async def _call_gemini(self, image: Image.Image, prompt: str):
        """Make the actual Gemini API call asynchronously."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.model.generate_content([prompt, image])
        )

    def _parse_response(
        self,
        response_text: str,
        image_width: int,
        image_height: int
    ) -> Optional[GeminiDetectionResult]:
        """Parse Gemini JSON response with robust error handling."""
        
        # Try to extract JSON from response
        json_text = self._extract_json(response_text)
        if not json_text:
            return None
        
        try:
            data = json.loads(json_text)
            
            # Validate required fields
            if "image_width" not in data or "image_height" not in data:
                data["image_width"] = image_width
                data["image_height"] = image_height
            
            if "reasoning_image" not in data:
                data["reasoning_image"] = "analysis completed"
            
            if "defects" not in data:
                data["defects"] = []
            
            # Validate defects structure
            validated_defects = []
            for defect in data.get("defects", []):
                if self._validate_defect(defect):
                    validated_defects.append(defect)
            
            data["defects"] = validated_defects
            
            return GeminiDetectionResult(**data)
            
        except json.JSONDecodeError as e:
            logger.error("JSON decode error", error=str(e), response=json_text[:200])
            return None
        except Exception as e:
            logger.error("Response parsing error", error=str(e), response=json_text[:200])
            return None

    def _extract_json(self, text: str) -> Optional[str]:
        """Extract JSON from potentially mixed content."""
        # Try to find JSON block
        text = text.strip()
        
        # Remove markdown code blocks if present
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        
        # Find JSON-like content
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

    def _validate_defect(self, defect: Dict[str, Any]) -> bool:
        """Validate individual defect structure."""
        required_fields = ["class", "confidence", "bbox", "severity", "panel", "reasoning"]
        
        if not all(field in defect for field in required_fields):
            return False
        
        # Validate bbox format
        bbox = defect.get("bbox", [])
        if not isinstance(bbox, list) or len(bbox) != 4:
            return False
        
        if not all(isinstance(x, (int, float)) and x >= 0 for x in bbox[:2]):
            return False
        
        if not all(isinstance(x, (int, float)) and x > 0 for x in bbox[2:]):
            return False
        
        # Validate confidence
        confidence = defect.get("confidence")
        if not isinstance(confidence, (int, float)) or not (0 <= confidence <= 1):
            return False
        
        return True

    def get_model_version(self) -> Dict[str, str]:
        """Return model version information."""
        return {
            "name": settings.gemini_model,
            "prompt_hash": self.prompt_hash
        }