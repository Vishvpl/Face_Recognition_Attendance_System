# core/training/progress_manager.py
import threading
import time
import uuid
from typing import Dict, Optional, Callable, Any
from dataclasses import dataclass, field
from enum import Enum
import logging

logger = logging.getLogger(__name__)

class JobStatus(Enum):
    """Training job status enumeration."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

@dataclass
class TrainingStage:
    """Represents a stage in the training process."""
    name: str
    description: str
    progress: float = 0.0  # 0.0 to 1.0
    status: str = "pending"
    message: str = ""
    start_time: Optional[float] = None
    end_time: Optional[float] = None

@dataclass
class TrainingJob:
    """Represents a training job with progress tracking."""
    job_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = "Training Job"
    status: JobStatus = JobStatus.PENDING
    overall_progress: float = 0.0  # 0.0 to 1.0
    current_stage: str = ""
    stages: Dict[str, TrainingStage] = field(default_factory=dict)
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    error_message: str = ""
    result: Any = None
    cancel_requested: bool = False
    
    def __post_init__(self):
        """Initialize default stages if none provided."""
        if not self.stages:
            self.stages = {
                "initialization": TrainingStage("initialization", "Initializing training"),
                "data_loading": TrainingStage("data_loading", "Loading training data"),
                "preprocessing": TrainingStage("preprocessing", "Preprocessing images"),
                "training": TrainingStage("training", "Training model"),
                "validation": TrainingStage("validation", "Validating model"),
                "saving": TrainingStage("saving", "Saving model")
            }

class ProgressManager:
    """Thread-safe progress manager for training jobs."""
    
    def __init__(self):
        self._jobs: Dict[str, TrainingJob] = {}
        self._lock = threading.RLock()
        self._callbacks: Dict[str, list] = {}  # job_id -> list of callbacks
        
    def create_job(self, name: str = "Training Job", stages: Optional[Dict[str, TrainingStage]] = None) -> str:
        """
        Create a new training job.
        
        Args:
            name: Job name
            stages: Custom stages (optional)
            
        Returns:
            job_id: Unique job identifier
        """
        with self._lock:
            job = TrainingJob(name=name)
            if stages:
                job.stages = stages
            
            self._jobs[job.job_id] = job
            self._callbacks[job.job_id] = []
            
            logger.info(f"Created training job: {job.job_id} - {name}")
            return job.job_id
    
    def get_job(self, job_id: str) -> Optional[TrainingJob]:
        """Get job by ID."""
        with self._lock:
            return self._jobs.get(job_id)
    
    def start_job(self, job_id: str) -> bool:
        """Mark job as started."""
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            
            job.status = JobStatus.RUNNING
            job.start_time = time.time()
            
            logger.info(f"Started training job: {job_id}")
            self._notify_callbacks(job_id, job)
            return True
    
    def update_stage_progress(self, job_id: str, stage_name: str, progress: float, 
                            message: str = "", status: str = "running") -> bool:
        """
        Update progress for a specific stage.
        
        Args:
            job_id: Job identifier
            stage_name: Stage name
            progress: Progress value (0.0 to 1.0)
            message: Optional status message
            status: Stage status
            
        Returns:
            bool: True if update successful
        """
        with self._lock:
            job = self._jobs.get(job_id)
            if not job or job.cancel_requested:
                return False
            
            stage = job.stages.get(stage_name)
            if not stage:
                logger.warning(f"Unknown stage '{stage_name}' for job {job_id}")
                return False
            
            # Update stage
            stage.progress = max(0.0, min(1.0, progress))
            stage.status = status
            stage.message = message
            
            if status == "running" and stage.start_time is None:
                stage.start_time = time.time()
            elif status in ["completed", "failed"] and stage.end_time is None:
                stage.end_time = time.time()
            
            # Update current stage and overall progress
            job.current_stage = stage_name
            job.overall_progress = self._calculate_overall_progress(job)
            
            logger.debug(f"Job {job_id} - Stage '{stage_name}': {progress:.1%} - {message}")
            self._notify_callbacks(job_id, job)
            return True
    
    def complete_job(self, job_id: str, result: Any = None) -> bool:
        """Mark job as completed."""
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            
            job.status = JobStatus.COMPLETED
            job.end_time = time.time()
            job.result = result
            job.overall_progress = 1.0
            
            logger.info(f"Completed training job: {job_id}")
            self._notify_callbacks(job_id, job)
            return True
    
    def fail_job(self, job_id: str, error_message: str) -> bool:
        """Mark job as failed."""
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            
            job.status = JobStatus.FAILED
            job.end_time = time.time()
            job.error_message = error_message
            
            logger.error(f"Failed training job: {job_id} - {error_message}")
            self._notify_callbacks(job_id, job)
            return True
    
    def cancel_job(self, job_id: str) -> bool:
        """Request job cancellation."""
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            
            job.cancel_requested = True
            
            if job.status == JobStatus.RUNNING:
                job.status = JobStatus.CANCELLED
                job.end_time = time.time()
                logger.info(f"Cancelled training job: {job_id}")
                self._notify_callbacks(job_id, job)
            
            return True
    
    def is_cancelled(self, job_id: str) -> bool:
        """Check if job cancellation was requested."""
        with self._lock:
            job = self._jobs.get(job_id)
            return job.cancel_requested if job else False
    
    def add_callback(self, job_id: str, callback: Callable[[TrainingJob], None]) -> bool:
        """
        Add progress callback for a job.
        
        Args:
            job_id: Job identifier
            callback: Function to call on progress updates
            
        Returns:
            bool: True if callback added successfully
        """
        with self._lock:
            if job_id not in self._jobs:
                return False
            
            if job_id not in self._callbacks:
                self._callbacks[job_id] = []
            
            self._callbacks[job_id].append(callback)
            return True
    
    def remove_callback(self, job_id: str, callback: Callable[[TrainingJob], None]) -> bool:
        """Remove progress callback."""
        with self._lock:
            if job_id not in self._callbacks:
                return False
            
            try:
                self._callbacks[job_id].remove(callback)
                return True
            except ValueError:
                return False
    
    def cleanup_job(self, job_id: str) -> bool:
        """Remove job and its callbacks."""
        with self._lock:
            if job_id in self._jobs:
                del self._jobs[job_id]
            if job_id in self._callbacks:
                del self._callbacks[job_id]
            
            logger.info(f"Cleaned up training job: {job_id}")
            return True
    
    def get_active_jobs(self) -> Dict[str, TrainingJob]:
        """Get all active (running) jobs."""
        with self._lock:
            return {
                job_id: job for job_id, job in self._jobs.items()
                if job.status == JobStatus.RUNNING
            }
    
    def get_all_jobs(self) -> Dict[str, TrainingJob]:
        """Get all jobs."""
        with self._lock:
            return self._jobs.copy()
    
    def _calculate_overall_progress(self, job: TrainingJob) -> float:
        """Calculate overall progress based on stage progress."""
        if not job.stages:
            return 0.0
        
        total_stages = len(job.stages)
        completed_progress = 0.0
        
        for stage in job.stages.values():
            if stage.status == "completed":
                completed_progress += 1.0
            elif stage.status == "running":
                completed_progress += stage.progress
        
        return completed_progress / total_stages
    
    def _notify_callbacks(self, job_id: str, job: TrainingJob):
        """Notify all callbacks for a job."""
        callbacks = self._callbacks.get(job_id, [])
        for callback in callbacks[:]:  # Copy list to avoid modification during iteration
            try:
                callback(job)
            except Exception as e:
                logger.error(f"Callback error for job {job_id}: {e}")
                # Remove problematic callback
                try:
                    callbacks.remove(callback)
                except ValueError:
                    pass

# Global progress manager instance
_progress_manager = None

def get_progress_manager() -> ProgressManager:
    """Get global progress manager instance."""
    global _progress_manager
    if _progress_manager is None:
        _progress_manager = ProgressManager()
    return _progress_manager

def create_training_job(name: str = "Training Job", stages: Optional[Dict[str, TrainingStage]] = None) -> str:
    """Convenience function to create a training job."""
    return get_progress_manager().create_job(name, stages)

def update_training_progress(job_id: str, stage_name: str, progress: float, 
                           message: str = "", status: str = "running") -> bool:
    """Convenience function to update training progress."""
    return get_progress_manager().update_stage_progress(job_id, stage_name, progress, message, status)
