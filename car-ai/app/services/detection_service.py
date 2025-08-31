import asyncio
import logging
import time
from datetime import datetime
from typing import List, Dict, Any, Tuple, Optional

from ..schemas.enums import ViewTag, DefectClass, Severity, Panel
from ..schemas.detection import Defect, BoundingBoxNorm, ProcessingStats, Phase1Response, Phase2Response
from ..schemas.inspections import InspectionSummary
from ..services.gemini_client import gemini_client
from ..services.severity_scorer import severity_scorer
from ..services.overlay_service import overlay_service
from ..utils.nms import apply_heuristic_validation, convert_phase1_to_dict
from ..utils.imaging import process_image

logger = logging.getLogger(__name__)


class DetectionService:
    """
    Main detection service implementing two-phase VLM detection with heuristic validation.
    
    Pipeline:
    1. Process images (resize, strip EXIF, compute hashes)
    2. Phase 1 - Gemini Propose: over-recall candidate boxes
    3. Heuristic Clean: clip, size filter, NMS, confidence floor
    4. Phase 2 - Gemini Referee: confirm/trim boxes + panel/reasoning
    5. Deterministic Severity: override Gemini's proposed severity
    6. Create overlays and final results
    """
    
    def __init__(self):
        pass
    
    async def detect_damage(
        self,
        image_uploads: Dict[ViewTag, bytes],  # view_tag -> image_bytes
        vin: str
    ) -> Tuple[List[Dict[str, Any]], InspectionSummary, ProcessingStats]:
        """
        Complete two-phase detection pipeline for all view images.
        
        Args:
            image_uploads: Mapping of view tags to raw image bytes
            vin: Vehicle identification number
            
        Returns:
            Tuple of (view_results, summary, processing_stats)
        """
        start_time = time.time()
        gemini_timings = []
        
        # Step 1: Process all images (parallel)
        logger.info(f"Processing {len(image_uploads)} images for VIN {vin}")
        
        processed_images = {}
        process_tasks = []
        
        for view_tag, image_bytes in image_uploads.items():
            task = self._process_single_image(image_bytes, view_tag.value)
            process_tasks.append((view_tag, task))
        
        # Wait for all image processing
        for view_tag, task in process_tasks:
            try:
                processed_data = await task
                processed_images[view_tag] = processed_data
            except Exception as e:
                logger.error(f"Failed to process image {view_tag}: {e}")
                # Skip failed images - could also create empty results
                continue
        
        if not processed_images:
            raise ValueError("No images were successfully processed")
        
        # Step 2: Two-phase detection (parallel per image)
        detection_tasks = []
        for view_tag, processed_data in processed_images.items():
            task = self._two_phase_detection(
                processed_data["processed_bytes"], 
                view_tag,
                processed_data["final_info"]["width"],
                processed_data["final_info"]["height"]
            )
            detection_tasks.append((view_tag, processed_data, task))
        
        # Execute detection tasks
        view_results = []
        all_defects = []
        
        for view_tag, processed_data, task in detection_tasks:
            try:
                defects, phase_timings = await task
                gemini_timings.extend(phase_timings)
                
                # Step 3: Create overlay
                overlay_start = time.time()
                annotated_bytes = overlay_service.create_annotated_image(
                    processed_data["processed_bytes"], defects, view_tag.value
                )
                overlay_ms = int((time.time() - overlay_start) * 1000)
                
                # Build view result
                view_result = {
                    "view_tag": view_tag.value,
                    "width": processed_data["final_info"]["width"],
                    "height": processed_data["final_info"]["height"],
                    "original_bytes": processed_data["processed_bytes"],
                    "annotated_bytes": annotated_bytes,
                    "metadata": {
                        "hashes": {
                            "md5": processed_data["md5"],
                            "phash": processed_data["phash"]
                        },
                        "width": processed_data["final_info"]["width"],
                        "height": processed_data["final_info"]["height"],
                    },
                    "defects": [self._defect_to_dict(d) for d in defects]
                }
                
                view_results.append(view_result)
                all_defects.extend(defects)
                
            except Exception as e:
                logger.error(f"Detection failed for {view_tag}: {e}")
                # Could create empty result here
                continue
        
        # Step 4: Create summary
        summary = self._create_inspection_summary(all_defects)
        
        # Step 5: Build processing stats
        total_ms = int((time.time() - start_time) * 1000)
        processing_stats = ProcessingStats(
            total_ms=total_ms,
            gemini_ms=gemini_timings,
            overlay_ms=sum(overlay_ms for _, _, _ in detection_tasks),  # Simplified
            storage_ms=0  # Will be filled by storage service
        )
        
        logger.info(f"Detection complete: {len(view_results)} views, {len(all_defects)} total defects, {total_ms}ms")
        
        return view_results, summary, processing_stats
    
    async def _process_single_image(self, image_bytes: bytes, view_tag: str) -> Dict[str, Any]:
        """Process single image through imaging pipeline"""
        try:
            return await asyncio.get_event_loop().run_in_executor(
                None, process_image, image_bytes, f"{view_tag}.jpg"
            )
        except Exception as e:
            logger.error(f"Image processing failed for {view_tag}: {e}")
            raise
    
    async def _two_phase_detection(
        self, 
        image_bytes: bytes, 
        view_tag: ViewTag, 
        width: int, 
        height: int
    ) -> Tuple[List[Defect], List[int]]:
        """
        Execute two-phase detection pipeline for a single image.
        
        Returns:
            (final_defects, gemini_timings_ms)
        """
        gemini_timings = []
        
        # Phase 1: Propose candidates
        phase1_start = time.time()
        phase1_response = await gemini_client.propose(image_bytes)
        phase1_ms = int((time.time() - phase1_start) * 1000)
        gemini_timings.append(phase1_ms)
        
        if not phase1_response or not phase1_response.defects:
            logger.info(f"Phase 1 returned no candidates for {view_tag.value}")
            return [], gemini_timings
        
        logger.debug(f"Phase 1: {len(phase1_response.defects)} candidates for {view_tag.value}")
        
        # Heuristic validation
        phase1_dicts = convert_phase1_to_dict(phase1_response.defects)
        cleaned_candidates = apply_heuristic_validation(phase1_dicts, width, height)
        
        if not cleaned_candidates:
            logger.info(f"Heuristic validation removed all candidates for {view_tag.value}")
            return [], gemini_timings
        
        logger.debug(f"Heuristic validation: {len(cleaned_candidates)} candidates remain for {view_tag.value}")
        
        # Phase 2: Referee
        phase2_start = time.time()
        phase2_response = await gemini_client.referee(image_bytes, cleaned_candidates, view_tag)
        phase2_ms = int((time.time() - phase2_start) * 1000)
        gemini_timings.append(phase2_ms)
        
        if not phase2_response or not phase2_response.defects:
            logger.info(f"Phase 2 confirmed no defects for {view_tag.value}")
            return [], gemini_timings
        
        logger.debug(f"Phase 2: {len(phase2_response.defects)} confirmed defects for {view_tag.value}")
        
        # Convert to final defects with deterministic severity
        final_defects = []
        for phase2_defect in phase2_response.defects:
            # Convert to normalized bbox
            bbox_norm = BoundingBoxNorm.from_list(phase2_defect.bbox_norm)
            bbox_abs = bbox_norm.to_absolute(width, height)
            
            # Compute deterministic severity (override Gemini's proposal)
            final_severity = severity_scorer.compute_severity(
                defect_class=phase2_defect.class_,
                bbox_norm=bbox_norm,
                panel=phase2_defect.panel,
                image_width=width,
                image_height=height
            )
            
            # Calculate area ratio for summary
            area_ratio = (bbox_abs.area()) / (width * height)
            
            # Create final defect
            final_defect = Defect(
                class_=phase2_defect.class_,
                confidence=phase2_defect.confidence,
                bbox_norm=bbox_norm,
                bbox_abs=bbox_abs,
                panel=phase2_defect.panel,
                reasoning=phase2_defect.reasoning,
                severity_proposed=phase2_defect.severity_proposed,
                severity_final=final_severity,
                area_ratio=area_ratio
            )
            
            final_defects.append(final_defect)
        
        logger.info(f"Final: {len(final_defects)} defects for {view_tag.value}")
        return final_defects, gemini_timings
    
    def _defect_to_dict(self, defect: Defect) -> Dict[str, Any]:
        """Convert Defect to dictionary for API response"""
        return {
            "class": defect.class_.value,
            "confidence": defect.confidence,
            "bbox_norm": defect.bbox_norm.to_list(),
            "bbox_abs": [defect.bbox_abs.xmin, defect.bbox_abs.ymin, defect.bbox_abs.xmax, defect.bbox_abs.ymax],
            "panel": defect.panel.value if defect.panel else None,
            "reasoning": defect.reasoning,
            "severity_proposed": defect.severity_proposed.value,
            "severity_final": defect.severity_final.value,
            "area_ratio": defect.area_ratio
        }
    
    def _create_inspection_summary(self, all_defects: List[Defect]) -> InspectionSummary:
        """Create inspection-level summary statistics"""
        by_class = {}
        by_severity = {}
        per_panel = {}
        
        for defect in all_defects:
            # Count by class
            class_key = defect.class_
            by_class[class_key] = by_class.get(class_key, 0) + 1
            
            # Count by final severity
            severity_key = defect.severity_final
            by_severity[severity_key] = by_severity.get(severity_key, 0) + 1
            
            # Count by panel (if available)
            if defect.panel:
                panel_key = defect.panel
                per_panel[panel_key] = per_panel.get(panel_key, 0) + 1
        
        return InspectionSummary(
            by_class=by_class,
            by_severity=by_severity,
            per_panel=per_panel,
            total_defects=len(all_defects)
        )
    
    def get_model_version(self) -> Dict[str, str]:
        """Get model version information"""
        return gemini_client.get_model_version()


# Global detection service instance
detection_service = DetectionService()