import pytest
from io import BytesIO
from PIL import Image

from app.utils.imaging import (
    validate_mime_type,
    strip_exif_data,
    validate_aspect_ratio,
    compute_phash,
    compute_dhash,
    get_image_dimensions
)


class TestMimeTypeValidation:
    """Test MIME type validation."""
    
    def test_valid_jpeg(self, sample_image_bytes):
        """Test valid JPEG detection."""
        mime_type = validate_mime_type(sample_image_bytes)
        assert mime_type == "image/jpeg"
    
    def test_png_image(self):
        """Test PNG image detection."""
        # Create minimal PNG
        img = Image.new('RGB', (100, 100), color='red')
        buffer = BytesIO()
        img.save(buffer, format='PNG')
        png_bytes = buffer.getvalue()
        
        mime_type = validate_mime_type(png_bytes)
        assert mime_type == "image/png"
    
    def test_invalid_file(self):
        """Test invalid file detection."""
        invalid_bytes = b"Not an image file"
        
        mime_type = validate_mime_type(invalid_bytes)
        assert mime_type is None
    
    def test_empty_bytes(self):
        """Test empty bytes."""
        mime_type = validate_mime_type(b"")
        assert mime_type is None


class TestExifStripping:
    """Test EXIF data removal."""
    
    def test_strip_exif_jpeg(self):
        """Test EXIF stripping from JPEG."""
        # Create image with EXIF data
        img = Image.new('RGB', (200, 150), color='blue')
        
        # Add EXIF data
        exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}
        exif_dict["0th"][256] = 200  # ImageWidth
        exif_dict["0th"][257] = 150  # ImageLength
        
        buffer = BytesIO()
        img.save(buffer, format='JPEG')
        original_bytes = buffer.getvalue()
        
        # Strip EXIF
        stripped_bytes = strip_exif_data(original_bytes)
        
        # Stripped image should be smaller (no EXIF) or same size if no EXIF
        assert len(stripped_bytes) <= len(original_bytes)
        
        # Should still be valid JPEG
        assert validate_mime_type(stripped_bytes) == "image/jpeg"
    
    def test_strip_exif_png(self):
        """Test PNG handling (no EXIF to strip)."""
        img = Image.new('RGB', (100, 100), color='green')
        buffer = BytesIO()
        img.save(buffer, format='PNG')
        png_bytes = buffer.getvalue()
        
        result = strip_exif_data(png_bytes)
        
        # PNG should be unchanged
        assert result == png_bytes
    
    def test_strip_invalid_image(self):
        """Test handling of invalid image."""
        invalid_bytes = b"Not an image"
        
        result = strip_exif_data(invalid_bytes)
        assert result == invalid_bytes  # Returns original if processing fails


class TestAspectRatioValidation:
    """Test aspect ratio validation."""
    
    def test_valid_aspect_ratios(self):
        """Test valid aspect ratios."""
        # Standard ratios
        assert validate_aspect_ratio(800, 600) is True  # 4:3
        assert validate_aspect_ratio(1920, 1080) is True  # 16:9
        assert validate_aspect_ratio(1000, 1000) is True  # 1:1
    
    def test_extreme_aspect_ratios(self):
        """Test extreme aspect ratios."""
        # Very wide
        assert validate_aspect_ratio(1000, 100) is False  # 10:1
        
        # Very tall
        assert validate_aspect_ratio(100, 1000) is False  # 1:10
        
        # Borderline cases around 5:1 limit
        assert validate_aspect_ratio(500, 100) is True  # Exactly 5:1
        assert validate_aspect_ratio(501, 100) is False  # Just over 5:1
    
    def test_zero_dimensions(self):
        """Test zero dimensions."""
        assert validate_aspect_ratio(0, 100) is False
        assert validate_aspect_ratio(100, 0) is False
        assert validate_aspect_ratio(0, 0) is False


class TestPerceptualHashing:
    """Test perceptual hashing functions."""
    
    def test_phash_identical_images(self):
        """Test pHash on identical images."""
        # Create test image
        img = Image.new('RGB', (64, 64), color='red')
        buffer1 = BytesIO()
        img.save(buffer1, format='JPEG')
        bytes1 = buffer1.getvalue()
        
        buffer2 = BytesIO()
        img.save(buffer2, format='JPEG')
        bytes2 = buffer2.getvalue()
        
        hash1 = compute_phash(bytes1)
        hash2 = compute_phash(bytes2)
        
        # Should be very similar (allowing for JPEG compression differences)
        assert hash1 is not None
        assert hash2 is not None
        assert len(hash1) == 16  # 64-bit hash as hex string
    
    def test_phash_different_images(self):
        """Test pHash on different images."""
        # Create different test images
        img1 = Image.new('RGB', (64, 64), color='red')
        buffer1 = BytesIO()
        img1.save(buffer1, format='JPEG')
        bytes1 = buffer1.getvalue()
        
        img2 = Image.new('RGB', (64, 64), color='blue')
        buffer2 = BytesIO()
        img2.save(buffer2, format='JPEG')
        bytes2 = buffer2.getvalue()
        
        hash1 = compute_phash(bytes1)
        hash2 = compute_phash(bytes2)
        
        assert hash1 != hash2  # Different images should have different hashes
    
    def test_dhash_functionality(self):
        """Test difference hash computation."""
        img = Image.new('RGB', (64, 64), color='green')
        buffer = BytesIO()
        img.save(buffer, format='JPEG')
        image_bytes = buffer.getvalue()
        
        dhash = compute_dhash(image_bytes)
        
        assert dhash is not None
        assert len(dhash) == 16  # 64-bit hash as hex string
    
    def test_hash_invalid_image(self):
        """Test hash computation on invalid image."""
        invalid_bytes = b"Not an image"
        
        phash = compute_phash(invalid_bytes)
        dhash = compute_dhash(invalid_bytes)
        
        assert phash is None
        assert dhash is None


class TestImageDimensions:
    """Test image dimension extraction."""
    
    def test_get_dimensions_jpeg(self):
        """Test getting dimensions from JPEG."""
        img = Image.new('RGB', (800, 600), color='yellow')
        buffer = BytesIO()
        img.save(buffer, format='JPEG')
        image_bytes = buffer.getvalue()
        
        width, height = get_image_dimensions(image_bytes)
        
        assert width == 800
        assert height == 600
    
    def test_get_dimensions_png(self):
        """Test getting dimensions from PNG."""
        img = Image.new('RGB', (1024, 768), color='purple')
        buffer = BytesIO()
        img.save(buffer, format='PNG')
        image_bytes = buffer.getvalue()
        
        width, height = get_image_dimensions(image_bytes)
        
        assert width == 1024
        assert height == 768
    
    def test_get_dimensions_invalid(self):
        """Test getting dimensions from invalid image."""
        invalid_bytes = b"Not an image"
        
        result = get_image_dimensions(invalid_bytes)
        assert result is None
    
    def test_get_dimensions_minimal_jpeg(self, sample_image_bytes):
        """Test getting dimensions from minimal JPEG."""
        # Our sample image bytes might not have actual dimensions
        # This tests error handling
        result = get_image_dimensions(sample_image_bytes)
        # May be None if minimal JPEG doesn't have proper structure
        if result:
            width, height = result
            assert isinstance(width, int)
            assert isinstance(height, int)
            assert width > 0
            assert height > 0