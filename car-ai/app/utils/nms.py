from typing import List, Dict, Any, Tuple
import logging
from ..schemas.detection import compute_iou, Phase1Defect
from ..config import settings

logger = logging.getLogger(__name__)


def clip_coordinates(bbox: List[float]) -> List[float]:
    """Clip bounding box coordinates to [0, 1] range"""
    return [
        max(0.0, min(1.0, bbox[0])),  # xmin
        max(0.0, min(1.0, bbox[1])),  # ymin  
        max(0.0, min(1.0, bbox[2])),  # xmax
        max(0.0, min(1.0, bbox[3])),  # ymax
    ]


def validate_min_box_size(
    bbox: List[float], 
    image_width: int, 
    image_height: int
) -> bool:
    """
    Validate minimum box size based on 1080p scaling.
    
    Reject boxes smaller than MIN_BOX_PX_1080 scaled to current resolution.
    """
    xmin, ymin, xmax, ymax = bbox
    
    # Convert to absolute pixels
    width_px = (xmax - xmin) * image_width
    height_px = (ymax - ymin) * image_height
    
    min_dim_px = min(width_px, height_px)
    
    # Scale minimum size based on image height relative to 1080p
    scale_factor = image_height / 1080.0
    min_required_px = settings.min_box_px_1080 * scale_factor
    
    return min_dim_px >= min_required_px


def apply_confidence_floor(detections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Apply confidence thresholds with per-class overrides"""
    filtered = []
    
    for detection in detections:
        class_name = detection.get("class", "")
        confidence = detection.get("confidence", 0.0)
        
        # Get confidence threshold for this class
        threshold = settings.confidence_floor_overrides.get(
            class_name, 
            settings.conf_floor_default
        )
        
        if confidence >= threshold:
            filtered.append(detection)
        else:
            logger.debug(f"Filtered out {class_name} with confidence {confidence:.3f} < {threshold}")
    
    return filtered


def nms_by_class(
    detections: List[Dict[str, Any]], 
    iou_threshold: float = None
) -> List[Dict[str, Any]]:
    """
    Apply Non-Maximum Suppression (NMS) separately for each class.
    
    Args:
        detections: List of detection dicts with 'class', 'confidence', 'bbox_norm'
        iou_threshold: IoU threshold for suppression (default from settings)
    
    Returns:
        Filtered list of detections after NMS
    """
    if iou_threshold is None:
        iou_threshold = settings.nms_iou_threshold
    
    # Group detections by class
    class_detections: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
    
    for i, detection in enumerate(detections):
        class_name = detection.get("class", "")
        if class_name not in class_detections:
            class_detections[class_name] = []
        class_detections[class_name].append((i, detection))
    
    # Apply NMS per class
    kept_indices = set()
    
    for class_name, class_dets in class_detections.items():
        # Sort by confidence (descending)
        class_dets.sort(key=lambda x: x[1]["confidence"], reverse=True)
        
        class_kept = []
        
        for idx, detection in class_dets:
            bbox = detection["bbox_norm"]
            
            # Check against already kept detections of this class
            suppress = False
            for kept_idx in class_kept:
                kept_bbox = detections[kept_idx]["bbox_norm"]
                iou = compute_iou(bbox, kept_bbox)
                
                if iou > iou_threshold:
                    suppress = True
                    break
            
            if not suppress:
                class_kept.append(idx)
                kept_indices.add(idx)
    
    # Return detections in original order
    result = []
    for i, detection in enumerate(detections):
        if i in kept_indices:
            result.append(detection)
    
    logger.info(f"NMS: {len(detections)} -> {len(result)} detections")
    return result


def apply_heuristic_validation(
    detections: List[Dict[str, Any]],
    image_width: int,
    image_height: int
) -> List[Dict[str, Any]]:
    """
    Apply complete heuristic validation pipeline:
    1. Clip coordinates to [0,1]
    2. Filter by minimum box size
    3. Apply confidence floor
    4. Apply class-wise NMS
    """
    logger.info(f"Applying heuristic validation to {len(detections)} detections")
    
    # Step 1: Clip coordinates
    for detection in detections:
        detection["bbox_norm"] = clip_coordinates(detection["bbox_norm"])
    
    # Step 2: Filter by minimum box size
    size_filtered = []
    for detection in detections:
        if validate_min_box_size(detection["bbox_norm"], image_width, image_height):
            size_filtered.append(detection)
        else:
            bbox = detection["bbox_norm"]
            logger.debug(f"Filtered small box: {bbox} for class {detection.get('class', '')}")
    
    logger.info(f"Size filter: {len(detections)} -> {len(size_filtered)} detections")
    
    # Step 3: Apply confidence floor
    conf_filtered = apply_confidence_floor(size_filtered)
    logger.info(f"Confidence filter: {len(size_filtered)} -> {len(conf_filtered)} detections")
    
    # Step 4: Apply NMS
    final_detections = nms_by_class(conf_filtered)
    
    logger.info(f"Final validation result: {len(detections)} -> {len(final_detections)} detections")
    return final_detections


def convert_phase1_to_dict(phase1_detections: List[Phase1Defect]) -> List[Dict[str, Any]]:
    """Convert Phase1Defect objects to dict format for heuristic processing"""
    return [
        {
            "class": det.class_.value,
            "confidence": det.confidence,
            "bbox_norm": det.bbox_norm
        }
        for det in phase1_detections
    ]