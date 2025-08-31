import hashlib
from typing import List, Dict, Any
import json


def compute_request_hash(
    vin: str,
    ordered_view_tags: List[str],
    image_phashes: List[str],
    prompt_hash: str,
    model_name: str
) -> str:
    """
    Compute deterministic request hash for idempotency.
    
    Hash components:
    - VIN
    - Ordered view tags (comma-separated)  
    - Image perceptual hashes (pipe-separated)
    - Prompt hash
    - Model name
    """
    # Ensure consistent ordering
    view_tags_str = ",".join(sorted(ordered_view_tags))
    phashes_str = "|".join(sorted(image_phashes))
    
    # Build hash input string
    hash_input = f"{vin}|{view_tags_str}|{phashes_str}|{prompt_hash}|{model_name}"
    
    # Compute SHA256
    return hashlib.sha256(hash_input.encode('utf-8')).hexdigest()


def compute_prompt_hash(
    system_instruction: str,
    phase1_template: str,
    phase2_template: str,
    defect_classes: List[str],
    panel_enum: List[str],
    severity_enum: List[str],
    schema_examples: Dict[str, Any]
) -> str:
    """
    Compute hash of prompt templates and schemas for versioning.
    
    This ensures that changes to prompts invalidate cached results.
    """
    prompt_data = {
        "system_instruction": system_instruction,
        "phase1_template": phase1_template, 
        "phase2_template": phase2_template,
        "defect_classes": sorted(defect_classes),
        "panels": sorted(panel_enum),
        "severities": sorted(severity_enum),
        "schema_examples": schema_examples,
    }
    
    # Convert to deterministic JSON string
    json_str = json.dumps(prompt_data, sort_keys=True, separators=(',', ':'))
    
    # Compute SHA256
    return hashlib.sha256(json_str.encode('utf-8')).hexdigest()


def compute_file_hash(data: bytes, algorithm: str = "sha256") -> str:
    """Compute hash of file data"""
    if algorithm == "md5":
        hasher = hashlib.md5()
    elif algorithm == "sha1":
        hasher = hashlib.sha1()
    elif algorithm == "sha256":
        hasher = hashlib.sha256()
    else:
        raise ValueError(f"Unsupported hash algorithm: {algorithm}")
    
    hasher.update(data)
    return hasher.hexdigest()


def verify_hash_integrity(data: bytes, expected_hash: str, algorithm: str = "sha256") -> bool:
    """Verify data integrity against expected hash"""
    computed_hash = compute_file_hash(data, algorithm)
    return computed_hash.lower() == expected_hash.lower()