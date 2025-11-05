import cv2
import numpy as np
import logging

logger = logging.getLogger(__name__)

def to_gray(img):
    """Convert image to grayscale with improved conversion"""
    if len(img.shape) == 3:
        # Use weighted conversion for better grayscale representation
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    else:
        gray = img.copy()
    return gray

def equalize(gray):
    """Enhanced histogram equalization for better contrast"""
    # Apply CLAHE (Contrast Limited Adaptive Histogram Equalization) for better results
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
    return clahe.apply(gray)

def enhance_image(img):
    """Apply multiple enhancement techniques for better face recognition"""
    # Convert to grayscale if needed
    if len(img.shape) == 3:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    else:
        gray = img.copy()
    
    # Apply Gaussian blur to reduce noise
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    
    # Apply histogram equalization
    equalized = equalize(blurred)
    
    # Apply bilateral filter to reduce noise while preserving edges
    filtered = cv2.bilateralFilter(equalized, 9, 75, 75)
    
    return filtered

def crop_face(gray, box, target=(160,160)):
    """Improved face cropping with better padding and alignment"""
    x, y, w, h = box
    
    # Calculate dynamic padding based on face size
    padding = max(20, min(w, h) // 3)  # More generous padding
    
    # Ensure we don't go out of bounds
    x_start = max(0, x - padding)
    y_start = max(0, y - padding)
    x_end = min(gray.shape[1], x + w + padding)
    y_end = min(gray.shape[0], y + h + padding)
    
    # Extract the face region with padding
    face = gray[y_start:y_end, x_start:x_end]
    
    # If the face region is too small, use the original box
    if face.size == 0 or face.shape[0] < 20 or face.shape[1] < 20:
        x, y, w, h = box
        face = gray[y:y+h, x:x+w]
    
    # Apply image enhancement before resizing
    face = enhance_image(face)
    
    # Resize to target size with better interpolation
    face = cv2.resize(face, target, interpolation=cv2.INTER_CUBIC)
    
    # Apply final enhancement
    face = equalize(face)
    
    return face

def laplacian_variance(gray):
    """Calculate Laplacian variance for blur detection"""
    return cv2.Laplacian(gray, cv2.CV_64F).var()

def calculate_sharpness(image):
    """Calculate image sharpness using Laplacian variance."""
    return cv2.Laplacian(image, cv2.CV_64F).var()

def calculate_brightness_stats(image):
    """Calculate brightness statistics."""
    mean_brightness = np.mean(image)
    std_brightness = np.std(image)
    return mean_brightness, std_brightness

def detect_motion_blur(image):
    """Detect motion blur using FFT analysis."""
    try:
        # Convert to frequency domain
        f_transform = np.fft.fft2(image)
        f_shift = np.fft.fftshift(f_transform)
        magnitude = np.abs(f_shift)
        
        # Calculate blur metric
        h, w = image.shape
        center_y, center_x = h // 2, w // 2
        
        # Sample high frequency components
        high_freq_region = magnitude[center_y-10:center_y+10, center_x-10:center_x+10]
        blur_metric = np.mean(high_freq_region)
        
        return blur_metric
    except Exception:
        return 0.0

def check_face_quality(face_img, landmarks=None, strict=False):
    """
    Comprehensive face quality assessment with multiple gates.
    
    Args:
        face_img: Face image (grayscale)
        landmarks: Optional 5-point landmarks for pose checking
        strict: Whether to apply strict quality thresholds
        
    Returns:
        dict: Quality assessment results with scores and pass/fail status
    """
    if face_img is None or face_img.size == 0:
        return {
            'overall_pass': False,
            'reason': 'Invalid image',
            'scores': {}
        }
    
    scores = {}
    reasons = []
    
    # 1. Size check
    h, w = face_img.shape[:2]
    min_size = 80 if strict else 50
    size_pass = h >= min_size and w >= min_size
    scores['size'] = min(h, w)
    if not size_pass:
        reasons.append(f'Image too small: {min(h,w)} < {min_size}')
    
    # 2. Sharpness check (blur detection)
    sharpness = calculate_sharpness(face_img)
    sharpness_threshold = 100.0 if strict else 50.0
    sharpness_pass = sharpness >= sharpness_threshold
    scores['sharpness'] = sharpness
    if not sharpness_pass:
        reasons.append(f'Image too blurry: {sharpness:.1f} < {sharpness_threshold}')
    
    # 3. Brightness check
    mean_brightness, std_brightness = calculate_brightness_stats(face_img)
    brightness_pass = 40 <= mean_brightness <= 200 and std_brightness >= 15
    scores['brightness_mean'] = mean_brightness
    scores['brightness_std'] = std_brightness
    if not brightness_pass:
        if mean_brightness < 40:
            reasons.append(f'Image too dark: {mean_brightness:.1f}')
        elif mean_brightness > 200:
            reasons.append(f'Image too bright: {mean_brightness:.1f}')
        if std_brightness < 15:
            reasons.append(f'Low contrast: {std_brightness:.1f}')
    
    # 4. Motion blur check
    motion_blur_score = detect_motion_blur(face_img)
    motion_blur_threshold = 1000.0 if strict else 500.0
    motion_blur_pass = motion_blur_score >= motion_blur_threshold
    scores['motion_blur'] = motion_blur_score
    if not motion_blur_pass:
        reasons.append(f'Motion blur detected: {motion_blur_score:.1f}')
    
    # 5. Pose check (if landmarks available)
    pose_pass = True
    if landmarks is not None:
        try:
            from core.align import estimate_head_pose, is_frontal_pose
            max_angle = 20.0 if strict else 30.0
            pose_pass = is_frontal_pose(landmarks, max_angle)
            pose_angles = estimate_head_pose(landmarks)
            if pose_angles:
                scores['pose_pitch'], scores['pose_yaw'], scores['pose_roll'] = pose_angles
                if not pose_pass:
                    reasons.append(f'Non-frontal pose: pitch={pose_angles[0]:.1f}°, yaw={pose_angles[1]:.1f}°, roll={pose_angles[2]:.1f}°')
        except ImportError:
            pass  # Alignment module not available
    
    # Overall assessment
    all_checks = [size_pass, sharpness_pass, brightness_pass, motion_blur_pass, pose_pass]
    overall_pass = all(all_checks)
    
    return {
        'overall_pass': overall_pass,
        'reason': '; '.join(reasons) if reasons else 'Good quality',
        'scores': scores,
        'individual_checks': {
            'size': size_pass,
            'sharpness': sharpness_pass, 
            'brightness': brightness_pass,
            'motion_blur': motion_blur_pass,
            'pose': pose_pass
        }
    }

def process_face_for_recognition(image, face_rect, target_size=(160, 160), strict_quality=False):
    """
    Complete face processing pipeline with detection, alignment, and quality gates.
    
    Args:
        image: Input image (color or grayscale)
        face_rect: Face bounding box (x, y, w, h)
        target_size: Target output size
        strict_quality: Whether to apply strict quality thresholds
        
    Returns:
        dict: Processing results with aligned face and quality assessment
    """
    result = {
        'success': False,
        'aligned_face': None,
        'quality_assessment': None,
        'landmarks': None,
        'message': ''
    }
    
    try:
        # Convert to grayscale if needed
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image.copy()
        
        # Get facial landmarks for alignment and pose estimation
        try:
            from core.align import get_facial_landmarks, align_face_simple
            landmarks = get_facial_landmarks(gray, face_rect)
            result['landmarks'] = landmarks
            
            # Align face using landmarks or simple crop
            aligned_face = align_face_simple(gray, face_rect, target_size)
            
        except ImportError:
            logger.debug("Alignment module not available, using simple crop")
            landmarks = None
            # Fallback to simple crop and resize
            x, y, w, h = face_rect
            padding = max(10, min(w, h) // 10)
            x_start = max(0, x - padding)
            y_start = max(0, y - padding)
            x_end = min(gray.shape[1], x + w + padding)
            y_end = min(gray.shape[0], y + h + padding)
            
            face_crop = gray[y_start:y_end, x_start:x_end]
            if face_crop.size == 0:
                face_crop = gray[y:y+h, x:x+w]
            
            aligned_face = cv2.resize(face_crop, target_size, interpolation=cv2.INTER_CUBIC)
        
        if aligned_face is None:
            result['message'] = 'Face alignment failed'
            return result
        
        # Apply image enhancement
        enhanced_face = enhance_image(aligned_face)
        
        # Quality assessment
        quality_assessment = check_face_quality(enhanced_face, landmarks, strict_quality)
        result['quality_assessment'] = quality_assessment
        
        if quality_assessment['overall_pass']:
            result['success'] = True
            result['aligned_face'] = enhanced_face
            result['message'] = 'Face processed successfully'
        else:
            result['message'] = f"Quality check failed: {quality_assessment['reason']}"
            # Still return the face for debugging purposes
            result['aligned_face'] = enhanced_face
        
        return result
        
    except Exception as e:
        logger.error(f"Face processing failed: {e}")
        result['message'] = f'Processing error: {str(e)}'
        return result

def is_good_quality_face(face_img, min_variance=50.0, landmarks=None, strict=False):
    """
    Legacy function for backward compatibility.
    Check if the face image is of good quality for recognition.
    """
    quality_result = check_face_quality(face_img, landmarks, strict)
    return quality_result['overall_pass']
