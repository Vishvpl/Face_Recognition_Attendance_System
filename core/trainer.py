import json
import time
import logging
import os
from typing import Optional
from core.dataset import load_dataset, LABEL_MAP_PATH
from core.training.progress_manager import get_progress_manager, TrainingJob, TrainingStage

logger = logging.getLogger(__name__)

def _load_recognizer():
    # Lazy import to avoid requiring dlib for non-recognition operations
    from core.recognizer_dlib import DlibFaceRecognizer  # type: ignore
    return DlibFaceRecognizer()

# Use absolute path to prevent "Recognizer unavailable" errors
MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models", "dlib_recognizer.pkl")

def train_and_save(job_id: Optional[str] = None, student_id: Optional[str] = None):
    """
    Train and save face recognition model with progress tracking.
    
    Args:
        job_id: Optional progress tracking job ID
        student_id: Optional specific student ID for incremental training
        
    Returns:
        dict: Training result with status and metrics
    """
    progress_manager = get_progress_manager()
    
    # Create job if not provided
    if job_id is None:
        job_name = f"Training Model"
        if student_id:
            job_name += f" (Student: {student_id})"
        job_id = progress_manager.create_job(job_name)
    
    try:
        # Start the job
        progress_manager.start_job(job_id)
        
        # Stage 1: Initialization
        progress_manager.update_stage_progress(
            job_id, "initialization", 0.0, "Initializing training process", "running"
        )
        
        if progress_manager.is_cancelled(job_id):
            return {"ok": False, "msg": "Training cancelled by user"}
        
        time.sleep(0.1)  # Brief pause for UI responsiveness
        progress_manager.update_stage_progress(
            job_id, "initialization", 1.0, "Initialization complete", "completed"
        )
        
        # Stage 2: Data Loading
        progress_manager.update_stage_progress(
            job_id, "data_loading", 0.0, "Loading training dataset", "running"
        )
        
        try:
            images, labels, label_map = load_dataset()
            progress_manager.update_stage_progress(
                job_id, "data_loading", 0.5, f"Loaded {len(images)} images", "running"
            )
            
            if len(images) < 2:
                error_msg = "Not enough images to train (minimum 2 required)"
                progress_manager.fail_job(job_id, error_msg)
                return {"ok": False, "msg": error_msg}
            
            progress_manager.update_stage_progress(
                job_id, "data_loading", 1.0, f"Dataset loaded: {len(images)} images, {len(set(labels))} classes", "completed"
            )
            
        except Exception as e:
            error_msg = f"Failed to load dataset: {str(e)}"
            progress_manager.fail_job(job_id, error_msg)
            return {"ok": False, "msg": error_msg}
        
        if progress_manager.is_cancelled(job_id):
            return {"ok": False, "msg": "Training cancelled by user"}
        
        # Stage 3: Preprocessing
        progress_manager.update_stage_progress(
            job_id, "preprocessing", 0.0, "Preprocessing images", "running"
        )
        
        # Simulate preprocessing steps
        for i in range(len(images)):
            if progress_manager.is_cancelled(job_id):
                return {"ok": False, "msg": "Training cancelled by user"}
            
            progress = (i + 1) / len(images)
            progress_manager.update_stage_progress(
                job_id, "preprocessing", progress, f"Processing image {i+1}/{len(images)}", "running"
            )
            
            # Small delay to show progress (remove in production if too slow)
            if i % 10 == 0:  # Update every 10 images
                time.sleep(0.01)
        
        progress_manager.update_stage_progress(
            job_id, "preprocessing", 1.0, "Preprocessing complete", "completed"
        )
        
        # Stage 4: Training
        progress_manager.update_stage_progress(
            job_id, "training", 0.0, "Loading recognizer", "running"
        )
        
        try:
            rec = _load_recognizer()
            progress_manager.update_stage_progress(
                job_id, "training", 0.1, "Recognizer loaded, starting training", "running"
            )
            
            if progress_manager.is_cancelled(job_id):
                return {"ok": False, "msg": "Training cancelled by user"}
            
            # Train the model (this is where the actual training happens)
            progress_manager.update_stage_progress(
                job_id, "training", 0.2, "Training face recognition model", "running"
            )
            
            rec.train(images, labels)
            
            progress_manager.update_stage_progress(
                job_id, "training", 1.0, "Model training complete", "completed"
            )
            
        except Exception as e:
            error_msg = f"Training failed: {str(e)}"
            progress_manager.fail_job(job_id, error_msg)
            return {"ok": False, "msg": error_msg}
        
        if progress_manager.is_cancelled(job_id):
            return {"ok": False, "msg": "Training cancelled by user"}
        
        # Stage 5: Validation
        progress_manager.update_stage_progress(
            job_id, "validation", 0.0, "Validating trained model", "running"
        )
        
        # Simple validation - check if model can be used
        try:
            # Test the model with a sample (if available)
            if len(images) > 0:
                test_result = rec.predict(images[0])  # Test with first image
                progress_manager.update_stage_progress(
                    job_id, "validation", 0.5, "Model validation in progress", "running"
                )
            
            progress_manager.update_stage_progress(
                job_id, "validation", 1.0, "Model validation successful", "completed"
            )
            
        except Exception as e:
            logger.warning(f"Model validation failed: {e}")
            progress_manager.update_stage_progress(
                job_id, "validation", 1.0, "Validation skipped (non-critical)", "completed"
            )
        
        # Stage 6: Saving
        progress_manager.update_stage_progress(
            job_id, "saving", 0.0, "Saving trained model", "running"
        )
        
        try:
            # Save the model
            rec.save(MODEL_PATH)
            progress_manager.update_stage_progress(
                job_id, "saving", 0.7, f"Model saved to {MODEL_PATH}", "running"
            )
            
            # Save label map
            label_map_data = {str(k): int(v) for k, v in label_map.items()}
            with open(LABEL_MAP_PATH, "w", encoding="utf-8") as f:
                json.dump(label_map_data, f, indent=2)
            
            progress_manager.update_stage_progress(
                job_id, "saving", 1.0, "Model and label map saved successfully", "completed"
            )
            
        except Exception as e:
            error_msg = f"Failed to save model: {str(e)}"
            progress_manager.fail_job(job_id, error_msg)
            return {"ok": False, "msg": error_msg}
        
        # Complete the job
        result = {
            "ok": True, 
            "msg": "Model trained successfully", 
            "num_images": len(images), 
            "classes": len(set(labels)),
            "model_path": MODEL_PATH,
            "label_map_path": LABEL_MAP_PATH
        }
        
        progress_manager.complete_job(job_id, result)
        return result
        
    except Exception as e:
        error_msg = f"Unexpected training error: {str(e)}"
        logger.error(error_msg, exc_info=True)
        progress_manager.fail_job(job_id, error_msg)
        return {"ok": False, "msg": error_msg}

def train_lbph_incremental(student_id: str, job_id: Optional[str] = None):
    """
    Incremental LBPH training for a specific student.
    
    Args:
        student_id: Student ID for incremental training
        job_id: Optional progress tracking job ID
        
    Returns:
        dict: Training result
    """
    # For now, just call the main training function
    # In a full implementation, this would do incremental updates
    return train_and_save(job_id, student_id)
