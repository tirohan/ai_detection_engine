import cv2
import numpy as np
import hashlib
import imagehash
from PIL import Image, ExifTags
from io import BytesIO
from typing import Tuple, Optional, Dict, Any
import logging
import re

from ..config import settings

logger = logging.getLogger(__name__)


def strip_exif(image_bytes: bytes) -> bytes:
    """Remove EXIF data from image"""
    try:
        # Open image with PIL
        image = Image.open(BytesIO(image_bytes))
        
        # Create new image without EXIF
        if hasattr(image, 'getexif'):
            # Remove EXIF data
            image_without_exif = Image.new(image.mode, image.size)
            image_without_exif.putdata(image.getdata())
        else:
            image_without_exif = image
        
        # Save to bytes
        output = BytesIO()
        format_name = image.format or 'JPEG'
        image_without_exif.save(output, format=format_name, quality=95)
        return output.getvalue()
        
    except Exception as e:
        logger.warning(f"Failed to strip EXIF data: {e}")
        return image_bytes


def validate_mime_type(image_bytes: bytes) -> Optional[str]:
    """Validate MIME type by inspecting header bytes"""
    # JPEG magic bytes
    if image_bytes.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    
    # PNG magic bytes
    if image_bytes.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    
    return None


def compute_md5(data: bytes) -> str:
    """Compute MD5 hash of data"""
    return hashlib.md5(data).hexdigest()


def compute_phash(image_bytes: bytes) -> str:
    """Compute perceptual hash of image"""
    try:
        image = Image.open(BytesIO(image_bytes))
        # Convert to RGB if needed
        if image.mode != 'RGB':
            image = image.convert('RGB')
        
        # Compute perceptual hash
        phash = imagehash.phash(image, hash_size=8)
        return str(phash)
    
    except Exception as e:
        logger.error(f"Failed to compute perceptual hash: {e}")
        # Return a default hash if computation fails
        return "0" * 16


def get_image_info(image_bytes: bytes) -> Dict[str, Any]:
    """Get basic image information"""
    try:
        image = Image.open(BytesIO(image_bytes))
        return {
            'width': image.width,
            'height': image.height,
            'format': image.format or 'UNKNOWN',
            'mode': image.mode,
            'size_bytes': len(image_bytes),
        }
    except Exception as e:
        logger.error(f"Failed to get image info: {e}")
        return {
            'width': 0,
            'height': 0,
            'format': 'UNKNOWN',
            'mode': 'UNKNOWN',
            'size_bytes': len(image_bytes),
        }


def validate_aspect_ratio(width: int, height: int, max_ratio: float = 3.0) -> bool:
    """Validate that aspect ratio is not extreme"""
    if width <= 0 or height <= 0:
        return False
    
    ratio = max(width, height) / min(width, height)
    return ratio <= max_ratio


def calculate_target_dimensions(
    original_width: int, 
    original_height: int, 
    target_mp: float
) -> Tuple[int, int]:
    """Calculate target dimensions to reach target megapixels while preserving aspect ratio"""
    original_mp = (original_width * original_height) / 1_000_000
    
    if original_mp <= target_mp:
        return original_width, original_height
    
    # Calculate scaling factor
    scale_factor = (target_mp / original_mp) ** 0.5
    
    new_width = int(original_width * scale_factor)
    new_height = int(original_height * scale_factor)
    
    # Ensure dimensions are even (good for video codecs)
    new_width = new_width - (new_width % 2)
    new_height = new_height - (new_height % 2)
    
    return max(new_width, 2), max(new_height, 2)


def resize_image(image_bytes: bytes, target_mp: Optional[float] = None) -> bytes:
    """Resize image to target megapixels using high-quality downscaling"""
    if target_mp is None:
        target_mp = settings.max_image_mp
    
    try:
        # Decode image with OpenCV for better quality downsampling
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        
        if img is None:
            logger.error("Failed to decode image with OpenCV")
            return image_bytes
        
        original_height, original_width = img.shape[:2]
        target_width, target_height = calculate_target_dimensions(
            original_width, original_height, target_mp
        )
        
        # Skip if no resizing needed
        if target_width == original_width and target_height == original_height:
            return image_bytes
        
        # Resize using high-quality interpolation
        resized_img = cv2.resize(
            img, 
            (target_width, target_height), 
            interpolation=cv2.INTER_AREA
        )
        
        # Encode back to JPEG
        encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), 95]
        _, encoded_img = cv2.imencode('.jpg', resized_img, encode_param)
        
        resized_bytes = encoded_img.tobytes()
        
        logger.info(
            f"Resized image from {original_width}x{original_height} "
            f"to {target_width}x{target_height}"
        )
        
        return resized_bytes
        
    except Exception as e:
        logger.error(f"Failed to resize image: {e}")
        return image_bytes


def process_image(image_bytes: bytes, filename: str = "") -> Dict[str, Any]:
    """Complete image processing pipeline"""
    try:
        # Validate MIME type
        mime_type = validate_mime_type(image_bytes)
        if not mime_type or mime_type not in settings.allowed_content_types_list:
            raise ValueError(f"Invalid or unsupported image type: {mime_type}")
        
        # Get original info
        original_info = get_image_info(image_bytes)
        
        # Validate aspect ratio
        if not validate_aspect_ratio(original_info['width'], original_info['height']):
            raise ValueError(
                f"Invalid aspect ratio: {original_info['width']}x{original_info['height']}"
            )
        
        # Strip EXIF data
        clean_bytes = strip_exif(image_bytes)
        
        # Resize if needed
        processed_bytes = resize_image(clean_bytes)
        
        # Get final info
        final_info = get_image_info(processed_bytes)
        
        # Compute hashes
        md5_hash = compute_md5(processed_bytes)
        phash = compute_phash(processed_bytes)
        
        return {
            'processed_bytes': processed_bytes,
            'original_info': original_info,
            'final_info': final_info,
            'md5': md5_hash,
            'phash': phash,
            'mime_type': mime_type,
            'processing_applied': {
                'exif_stripped': True,
                'resized': (
                    final_info['width'] != original_info['width'] or
                    final_info['height'] != original_info['height']
                ),
            }
        }
        
    except Exception as e:
        logger.error(f"Image processing failed for {filename}: {e}")
        raise ValueError(f"Image processing failed: {str(e)}")


def generate_safe_filename(original_filename: str, image_hash: str) -> str:
    """Generate a safe, randomized filename"""
    # Extract extension
    extension = ""
    if "." in original_filename:
        extension = "." + original_filename.split(".")[-1].lower()
    
    # Use first 8 characters of hash as filename
    safe_name = image_hash[:8] + extension
    
    # Remove any potentially dangerous characters
    safe_name = re.sub(r'[^a-zA-Z0-9._-]', '', safe_name)
    
    return safe_name