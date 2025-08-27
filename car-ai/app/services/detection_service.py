from typing import List, Dict, Any, Tuple
from ..services.gemini_client import GeminiClient
from ..schemas.inspections import DetectionResult, GeminiDetectionResult
from ..models.enums import Severity, DEFECT_CLASSES
from ..utils.logging import get_logger
from ..telemetry import detection_count
import asyncio


logger = get_logger(__name__)


class DetectionService:
    def __init__(self):
        self.gemini_client = GeminiClient()
    
    async def process_images(
        self,
        images_data: List[Dict[str, Any]],
        vin: str
    ) -> Tuple[List[DetectionResult], Dict[str, Any], str]:
        """
        Process all images for damage detection.
        Returns: (detection_results, summary, reasoning_overall)
        """
        detection_results = []
        all_detections = []
        
        # Process images concurrently
        tasks = []
        for image_data in images_data:
            task = self._process_single_image(
                image_data["image_bytes"],
                image_data["view_tag"],
                image_data["width"],
                image_data["height"],
                vin
            )
            tasks.append(task)
        
        gemini_results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Build detection results
        for i, (image_data, gemini_result) in enumerate(zip(images_data, gemini_results)):
            if isinstance(gemini_result, Exception):
                logger.error(
                    "Image processing failed",
                    view_tag=image_data["view_tag"],
                    error=str(gemini_result)
                )
                # Create empty result for failed detection
                detection_result = DetectionResult(
                    view_tag=image_data["view_tag"],
                    image_width=image_data["width"],
                    image_height=image_data["height"],
                    defects=[],
                    reasoning_image="detection failed",
                    damage_severity=Severity.NONE,
                    overall_report="Image processing failed."
                )
            else:
                detection_result = self._create_detection_result(
                    gemini_result,
                    image_data["view_tag"],
                    image_data["width"],
                    image_data["height"]
                )
                all_detections.extend(detection_result.defects)
            
            detection_results.append(detection_result)
        
        # Create summary and overall reasoning
        summary = self._create_summary(all_detections)
        reasoning_overall = self._create_reasoning_overall(detection_results, vin)
        
        return detection_results, summary, reasoning_overall
    
    async def _process_single_image(
        self,
        image_bytes: bytes,
        view_tag: str,
        width: int,
        height: int,
        vin: str
    ) -> GeminiDetectionResult:
        """Process a single image through Gemini."""
        result = await self.gemini_client.detect_damage(
            image_bytes, vin, view_tag, width, height
        )
        
        if result is None:
            # Return empty result on failure
            return GeminiDetectionResult(
                image_width=width,
                image_height=height,
                defects=[],
                reasoning_image="detection failed"
            )
        
        return result
    
    def _create_detection_result(
        self,
        gemini_result: GeminiDetectionResult,
        view_tag: str,
        width: int,
        height: int
    ) -> DetectionResult:
        """Create detection result with per-image aggregations."""
        
        # Record detection metrics
        for defect in gemini_result.defects:
            detection_count.labels(
                status="detected",
                defect_class=defect.class_name.value
            ).inc()
        
        # Calculate per-image damage severity
        damage_severity = self._calculate_damage_severity(gemini_result.defects)
        
        # Generate per-image overall report
        overall_report = self._generate_overall_report(gemini_result.defects, view_tag)
        
        return DetectionResult(
            view_tag=view_tag,
            image_width=width,
            image_height=height,
            defects=gemini_result.defects,
            reasoning_image=gemini_result.reasoning_image,
            damage_severity=damage_severity,
            overall_report=overall_report
        )
    
    def _calculate_damage_severity(self, defects: List[Any]) -> Severity:
        """Calculate aggregate damage severity for an image."""
        if not defects:
            return Severity.NONE
        
        severities = [defect.severity for defect in defects]
        
        # Hierarchy: severe > moderate > minor
        if Severity.SEVERE in severities:
            return Severity.SEVERE
        elif Severity.MODERATE in severities:
            return Severity.MODERATE
        elif Severity.MINOR in severities:
            return Severity.MINOR
        else:
            return Severity.NONE
    
    def _generate_overall_report(self, defects: List[Any], view_tag: str) -> str:
        """Generate per-image overall report (1-3 sentences)."""
        if not defects:
            return f"{view_tag.replace('_', ' ').title()} view shows no visible damage."
        
        # Group by severity and panel
        severe_defects = [d for d in defects if d.severity == Severity.SEVERE]
        moderate_defects = [d for d in defects if d.severity == Severity.MODERATE]
        minor_defects = [d for d in defects if d.severity == Severity.MINOR]
        
        view_display = view_tag.replace('_', '-').title()
        reports = []
        
        if severe_defects:
            severe_classes = [d.class_name.value.replace('_', ' ') for d in severe_defects]
            panels = [d.panel.value.replace('_', ' ') for d in severe_defects]
            reports.append(f"Severe {', '.join(set(severe_classes))} on {', '.join(set(panels))}.")
        
        if moderate_defects:
            moderate_classes = [d.class_name.value.replace('_', ' ') for d in moderate_defects]
            panels = [d.panel.value.replace('_', ' ') for d in moderate_defects]
            reports.append(f"Moderate {', '.join(set(moderate_classes))} on {', '.join(set(panels))}.")
        
        if minor_defects and not severe_defects and not moderate_defects:
            minor_classes = [d.class_name.value.replace('_', ' ') for d in minor_defects]
            reports.append(f"Minor {', '.join(set(minor_classes))} visible.")
        
        if not reports:
            return f"{view_display} view processed successfully."
        
        result = f"{view_display} shows " + " ".join(reports)
        
        # Ensure it doesn't exceed length limits
        if len(result) > 500:
            result = result[:497] + "..."
        
        return result
    
    def _create_summary(self, all_detections: List[Any]) -> Dict[str, Any]:
        """Create inspection-level summary."""
        by_class = {defect_class: 0 for defect_class in DEFECT_CLASSES}
        by_severity = {"minor": 0, "moderate": 0, "severe": 0}
        
        for defect in all_detections:
            by_class[defect.class_name.value] += 1
            by_severity[defect.severity.value] += 1
        
        return {
            "by_class": by_class,
            "by_severity": by_severity
        }
    
    def _create_reasoning_overall(
        self,
        detection_results: List[DetectionResult],
        vin: str
    ) -> str:
        """Create inspection-level reasoning summary (<= 40 words)."""
        
        # Collect all damage severities
        severities = [result.damage_severity for result in detection_results]
        
        if all(sev == Severity.NONE for sev in severities):
            return f"VIN {vin[:8]}... inspection complete: no damage detected across all views."
        
        # Find views with damage
        damaged_views = [
            result.view_tag.replace('_', '-') 
            for result in detection_results 
            if result.damage_severity != Severity.NONE
        ]
        
        # Count by severity
        severe_count = sum(1 for s in severities if s == Severity.SEVERE)
        moderate_count = sum(1 for s in severities if s == Severity.MODERATE)
        minor_count = sum(1 for s in severities if s == Severity.MINOR)
        
        # Build concise summary
        damage_parts = []
        if severe_count > 0:
            damage_parts.append(f"{severe_count} severe")
        if moderate_count > 0:
            damage_parts.append(f"{moderate_count} moderate")
        if minor_count > 0:
            damage_parts.append(f"{minor_count} minor")
        
        damage_summary = ", ".join(damage_parts)
        
        if len(damaged_views) <= 2:
            views_text = " and ".join(damaged_views)
        else:
            views_text = f"{len(damaged_views)} views"
        
        result = f"VIN {vin[:8]}... shows {damage_summary} damage in {views_text}."
        
        # Ensure within word limit
        words = result.split()
        if len(words) > 40:
            result = " ".join(words[:37]) + "..."
        
        return result
    
    def get_model_version(self) -> Dict[str, str]:
        """Get model version information."""
        return self.gemini_client.get_model_version()