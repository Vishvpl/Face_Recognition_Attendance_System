"""
Dlib-based face detection module
Replaces OpenCV Haar Cascade with dlib's HOG detector
"""
import dlib
import cv2
import numpy as np
import logging

logger = logging.getLogger(__name__)

class DlibFaceDetector:
    def __init__(self):
        # Initialize dlib's face detector (HOG + SVM)
        self.detector = dlib.get_frontal_face_detector()
        
        # Check for CUDA support
        self.use_cuda = False
        if dlib.DLIB_USE_CUDA:  # type: ignore[attr-defined]
            cuda_devices = dlib.cuda.get_num_devices()  # type: ignore[attr-defined]
            if cuda_devices > 0:
                self.use_cuda = True
                logger.info(f"🚀 CUDA detected for face detection! Using GPU acceleration")
            else:
                logger.info("CUDA compiled but no GPU detected for detection. Using CPU.")
        else:
            logger.info("Dlib face detector using CPU (no CUDA support).")
        
    def detect_faces(self, gray_image, upsample_num_times=0):
        """
        Detect faces in grayscale image using dlib
        Returns list of (x, y, w, h) rectangles
        
        Args:
            gray_image: Grayscale input image
            upsample_num_times: Number of times to upsample (higher = detect smaller faces but slower)
                               0 = no upsampling (fastest)
                               1 = upsample once (recommended for GPU)
        """
        # dlib expects numpy array
        if not isinstance(gray_image, np.ndarray):
            gray_image = np.array(gray_image)
            
        # Detect faces using dlib
        # GPU acceleration is automatic if CUDA-enabled dlib is installed
        faces = self.detector(gray_image, upsample_num_times)
        
        # Convert dlib rectangles to (x, y, w, h) format
        face_rects = []
        for face in faces:
            x = face.left()
            y = face.top()
            w = face.width()
            h = face.height()
            face_rects.append((x, y, w, h))
            
        return face_rects

# Global detector instance
_detector = DlibFaceDetector()

def detect_faces(gray):
    """
    Drop-in replacement for OpenCV detect_faces function
    """
    # Use upsample=0 for speed (change to 1 if you want to detect smaller faces)
    return _detector.detect_faces(gray, upsample_num_times=0)

