import re
from typing import List, Tuple
from PIL import Image
from fastapi import HTTPException, UploadFile
from ..config import settings
from ..models.enums import REQUIRED_VIEWS


def validate_vin(vin: str) -> str:
    vin = vin.upper().strip()
    
    if len(vin) < settings.vin_min_len or len(vin) > settings.vin_max_len:
        raise HTTPException(
            status_code=422,
            detail=f"VIN must be between {settings.vin_min_len} and {settings.vin_max_len} characters"
        )
    
    if not re.match(r'^[A-HJ-NPR-Z0-9]+$', vin):
        raise HTTPException(
            status_code=422,
            detail="VIN contains invalid characters"
        )
    
    return vin


def validate_view_tags(view_tags: List[str]) -> List[str]:
    if len(view_tags) != 5:
        raise HTTPException(
            status_code=422,
            detail="Exactly 5 view tags required"
        )
    
    view_tags_clean = [tag.strip().lower() for tag in view_tags]
    
    if set(view_tags_clean) != set(REQUIRED_VIEWS):
        raise HTTPException(
            status_code=422,
            detail=f"View tags must be exactly: {', '.join(REQUIRED_VIEWS)}"
        )
    
    duplicates = len(view_tags_clean) != len(set(view_tags_clean))
    if duplicates:
        raise HTTPException(
            status_code=422,
            detail="Duplicate view tags not allowed"
        )
    
    return view_tags_clean


def validate_images(files: List[UploadFile]) -> List[UploadFile]:
    if len(files) != 5:
        raise HTTPException(
            status_code=422,
            detail="Exactly 5 images required"
        )
    
    max_size = settings.max_image_size_mb * 1024 * 1024
    allowed_types = settings.allowed_content_types_list
    
    for i, file in enumerate(files):
        if file.content_type not in allowed_types:
            raise HTTPException(
                status_code=422,
                detail=f"Image {i+1}: Invalid content type. Allowed: {', '.join(allowed_types)}"
            )
        
        if hasattr(file, 'size') and file.size > max_size:
            raise HTTPException(
                status_code=422,
                detail=f"Image {i+1}: File size exceeds {settings.max_image_size_mb}MB limit"
            )
    
    return files


async def validate_and_process_image(
    image_bytes: bytes, 
    max_mp: int = None
) -> Tuple[bytes, int, int]:
    if max_mp is None:
        max_mp = settings.max_image_mp
    
    try:
        image = Image.open(io.BytesIO(image_bytes))
        width, height = image.size
        current_mp = (width * height) / 1_000_000
        
        if current_mp > max_mp:
            ratio = (max_mp / current_mp) ** 0.5
            new_width = int(width * ratio)
            new_height = int(height * ratio)
            
            image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
            
            import io
            output = io.BytesIO()
            image.save(output, format='JPEG', quality=85, optimize=True)
            return output.getvalue(), new_width, new_height
        
        return image_bytes, width, height
        
    except Exception as e:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid image format: {str(e)}"
        )


import io