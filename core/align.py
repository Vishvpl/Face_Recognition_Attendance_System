# core/align.py
import cv2
import numpy as np
import logging

logger = logging.getLogger(__name__)

# Dlib shape predictor (lazy loaded)
_shape_predictor = None

def _get_shape_predictor():
    """Lazy load dlib 5-point shape predictor."""
    global _shape_predictor
    if _shape_predictor is None:
        try:
            import dlib
            # Try to load the 5-point predictor model
            predictor_path = "models/shape_predictor_5_face_landmarks.dat"
            try:
                _shape_predictor = dlib.shape_predictor(predictor_path)
                logger.info("Dlib 5-point shape predictor loaded successfully")
            except RuntimeError:
                logger.warning(f"5-point predictor not found at {predictor_path}, face alignment disabled")
                _shape_predictor = False
        except ImportError:
            logger.warning("Dlib not available, face alignment disabled")
            _shape_predictor = False
    return _shape_predictor if _shape_predictor is not False else None

def get_facial_landmarks(gray_image, face_rect):
    """
    Extract 5-point facial landmarks using dlib.
    
    Args:
        gray_image: Grayscale image
        face_rect: Face bounding box (x, y, w, h)
        
    Returns:
        landmarks: numpy array of shape (5, 2) with landmark coordinates
                  or None if detection fails
    """
    predictor = _get_shape_predictor()
    if predictor is None:
        return None
        
    try:
        import dlib
        x, y, w, h = face_rect
        dlib_rect = dlib.rectangle(int(x), int(y), int(x + w), int(y + h))
        
        landmarks = predictor(gray_image, dlib_rect)
        
        # Convert to numpy array (5 points for 5-point model)
        points = np.array([[landmarks.part(i).x, landmarks.part(i).y] for i in range(5)], dtype=np.float32)
        return points
        
    except Exception as e:
        logger.debug(f"Landmark detection failed: {e}")
        return None

def align_face(image, landmarks, output_size=(160, 160)):
    """
    Align face using 5-point landmarks.
    
    Args:
        image: Input image (grayscale or color)
        landmarks: 5-point landmarks array of shape (5, 2)
        output_size: Target output size (width, height)
        
    Returns:
        aligned_face: Aligned face image
        or None if alignment fails
    """
    if landmarks is None or len(landmarks) != 5:
        return None
        
    try:
        # Standard 5-point template for alignment
        # Points: left_eye, right_eye, nose_tip, left_mouth, right_mouth
        template = np.array([
            [38.2946, 51.6963],    # left eye
            [73.5318, 51.5014],    # right eye  
            [56.0252, 71.7366],    # nose tip
            [41.5493, 92.3655],    # left mouth corner
            [70.7299, 92.2041]     # right mouth corner
        ], dtype=np.float32)
        
        # Scale template to output size
        template[:, 0] *= output_size[0] / 112.0
        template[:, 1] *= output_size[1] / 112.0
        
        # Compute similarity transform
        transform_matrix = cv2.estimateAffinePartial2D(landmarks, template)[0]
        
        if transform_matrix is None:
            logger.debug("Failed to compute transformation matrix")
            return None
            
        # Apply transformation
        aligned = cv2.warpAffine(image, transform_matrix, output_size, 
                               flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        
        return aligned
        
    except Exception as e:
        logger.debug(f"Face alignment failed: {e}")
        return None

def align_face_simple(image, face_rect, output_size=(160, 160)):
    """
    Simple face alignment using eye detection fallback.
    
    Args:
        image: Input image
        face_rect: Face bounding box (x, y, w, h)
        output_size: Target output size
        
    Returns:
        aligned_face: Aligned face or cropped face if alignment fails
    """
    # Try landmark-based alignment first
    if len(image.shape) == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        gray = image
        
    landmarks = get_facial_landmarks(gray, face_rect)
    if landmarks is not None:
        aligned = align_face(gray, landmarks, output_size)
        if aligned is not None:
            return aligned
    
    # Fallback: simple crop and resize
    x, y, w, h = face_rect
    
    # Add some padding
    padding = max(10, min(w, h) // 10)
    x_start = max(0, x - padding)
    y_start = max(0, y - padding)
    x_end = min(image.shape[1], x + w + padding)
    y_end = min(image.shape[0], y + h + padding)
    
    face_crop = gray[y_start:y_end, x_start:x_end]
    
    if face_crop.size == 0:
        face_crop = gray[y:y+h, x:x+w]
    
    # Resize to target size
    aligned = cv2.resize(face_crop, output_size, interpolation=cv2.INTER_CUBIC)
    
    return aligned

def estimate_head_pose(landmarks):
    """
    Estimate head pose from 5-point landmarks.
    
    Args:
        landmarks: 5-point landmarks array
        
    Returns:
        pose_angles: (pitch, yaw, roll) in degrees
        or None if estimation fails
    """
    if landmarks is None or len(landmarks) != 5:
        return None
        
    try:
        # Extract key points
        left_eye = landmarks[0]
        right_eye = landmarks[1]
        nose = landmarks[2]
        
        # Calculate eye center and angle
        eye_center = (left_eye + right_eye) / 2
        eye_vector = right_eye - left_eye
        
        # Roll angle (head tilt)
        roll = np.degrees(np.arctan2(eye_vector[1], eye_vector[0]))
        
        # Yaw angle (left-right turn) - simplified estimation
        nose_to_eye_center = nose - eye_center
        eye_distance = np.linalg.norm(eye_vector)
        yaw = np.degrees(np.arctan2(nose_to_eye_center[0], eye_distance)) * 2
        
        # Pitch angle (up-down tilt) - simplified estimation  
        pitch = np.degrees(np.arctan2(nose_to_eye_center[1], eye_distance)) * 1.5
        
        return (pitch, yaw, roll)
        
    except Exception as e:
        logger.debug(f"Head pose estimation failed: {e}")
        return None

def is_frontal_pose(landmarks, max_angle=25.0):
    """
    Check if face is in frontal pose based on landmarks.
    
    Args:
        landmarks: 5-point landmarks
        max_angle: Maximum allowed angle in degrees
        
    Returns:
        bool: True if face is frontal
    """
    pose = estimate_head_pose(landmarks)
    if pose is None:
        return True  # Assume frontal if we can't estimate
        
    pitch, yaw, roll = pose
    
    # Check if all angles are within acceptable range
    return (abs(pitch) <= max_angle and 
            abs(yaw) <= max_angle and 
            abs(roll) <= max_angle)
