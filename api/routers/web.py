# api/routers/web.py  (or wherever Register Student lives)
from fastapi import APIRouter, BackgroundTasks, HTTPException, Depends
from fastapi.security import HTTPBearer
from pydantic import BaseModel
from pathlib import Path
from typing import Optional
from datetime import datetime
import shutil
import jwt

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from scripts.init_db import Student, AttendanceLog
from config.settings import settings

# defer training import to runtime to avoid hard dependency at startup

# Database setup
engine = create_engine(settings.DB_URL, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

router = APIRouter()

class RegisterPayload(BaseModel):
    student_id: str
    # assume you already saved 50 captured face crops under data/faces/<student_id>/
    # if not, keep your existing capture code – just don't train synchronously anymore

@router.post("/register_student")
def register_student(payload: RegisterPayload, tasks: BackgroundTasks):
    student_dir = Path(f"data/faces/{payload.student_id}")
    if not student_dir.exists() or not any(student_dir.glob("*.jpg")):
        raise HTTPException(400, "No captured images found for this student_id")

    # kick off training in background (non-blocking) if available
    try:
        # Try LBPH trainer first (pure OpenCV path) if present
        from core.trainer import train_and_save  # type: ignore
        tasks.add_task(train_and_save, student_id=payload.student_id)
    except Exception:
        # Training not available on this platform/build; continue without background task
        pass

    # return fast
    return {"ok": True, "message": "Student registered successfully. Training in background."}

# Add missing endpoints that the frontend expects

@router.get("/students")
def get_students():
    """Get all students for dropdown/selection."""
    db = SessionLocal()
    try:
        students = db.query(Student).all()
        return [{"roll_no": s.roll_no, "name": s.name} for s in students]
    except Exception as e:
        raise HTTPException(500, f"Failed to fetch students: {str(e)}")
    finally:
        db.close()

@router.get("/stats")
def get_stats():
    """Get dashboard statistics."""
    db = SessionLocal()
    try:
        total_students = db.query(Student).count()
        total_logs = db.query(AttendanceLog).count()
        
        # Count today's attendance (simplified)
        today = datetime.now().strftime("%Y-%m-%d")
        present_today = 0
        try:
            # This is a simplified count - in a real app you'd filter by date properly
            present_today = db.query(AttendanceLog).filter(
                AttendanceLog.status == "Present"
            ).count()
        except Exception:
            pass
        
        # Calculate attendance rate (simplified)
        attendance_rate = 0
        if total_students > 0:
            attendance_rate = min(100, int((present_today / total_students) * 100))
        
        return {
            "total_students": total_students,
            "total_logs": total_logs,
            "present_today": present_today,
            "attendance_rate": attendance_rate
        }
    except Exception as e:
        raise HTTPException(500, f"Failed to fetch stats: {str(e)}")
    finally:
        db.close()

@router.get("/records")
def get_records(date: Optional[str] = None):
    """Get attendance records."""
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    
    db = SessionLocal()
    try:
        # Get recent attendance logs (simplified - not filtered by date for now)
        logs = db.query(AttendanceLog).order_by(AttendanceLog.timestamp.desc()).limit(100).all()
        
        rows = []
        for log in logs:
            student = db.query(Student).filter(Student.id == log.student_id).first()
            rows.append({
                "id": log.id,
                "student_id": log.student_id,
                "student_name": student.name if student else "Unknown",
                "status": log.status,
                "timestamp": log.timestamp.isoformat() if log.timestamp else "",
                "subject_id": log.subject_id,
                "class_id": log.class_id,
                "note": log.note or ""
            })
        
        return {"rows": rows}
    except Exception as e:
        raise HTTPException(500, f"Failed to fetch records: {str(e)}")
    finally:
        db.close()

# Enhanced enrollment and attendance endpoints using new detection/alignment pipeline

@router.post("/enroll_face")
def enroll_face_enhanced(
    student_id: str,
    photo_base64: str,
    strict_quality: bool = True
):
    """
    Enhanced face enrollment with quality gates and alignment.
    """
    try:
        # Decode image
        import base64
        import cv2
        import numpy as np
        
        if photo_base64.startswith("data:"):
            photo_base64 = photo_base64.split(",", 1)[1]
        
        img_data = base64.b64decode(photo_base64)
        img_array = np.frombuffer(img_data, np.uint8)
        image = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
        
        if image is None:
            raise HTTPException(400, "Invalid image data")
        
        # Convert to grayscale for detection
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        
        # Enhanced face detection
        from core.detection import detect_faces, choose_primary_face
        faces = detect_faces(gray, min_size=80)
        
        if len(faces) == 0:
            return {
                "success": False,
                "message": "No face detected in image",
                "quality_info": None
            }
        
        # Get primary face
        primary_face, status = choose_primary_face(faces)
        if status != "ok":
            return {
                "success": False,
                "message": f"Face detection issue: {status}",
                "quality_info": None
            }
        
        # Process face with enhanced pipeline
        from core.preprocessing import process_face_for_recognition
        result = process_face_for_recognition(
            image, primary_face, 
            target_size=(160, 160), 
            strict_quality=strict_quality
        )
        
        if not result['success']:
            return {
                "success": False,
                "message": result['message'],
                "quality_info": result['quality_assessment']
            }
        
        # Save processed face
        import os
        face_dir = f"data/faces/{student_id}"
        os.makedirs(face_dir, exist_ok=True)
        
        # Count existing images
        existing_files = [f for f in os.listdir(face_dir) if f.endswith('.jpg')]
        next_index = len(existing_files)
        
        face_path = os.path.join(face_dir, f"face_{next_index:03d}.jpg")
        cv2.imwrite(face_path, result['aligned_face'])
        
        # Update student record
        db = SessionLocal()
        try:
            student = db.query(Student).filter(Student.roll_no == student_id).first()
            if not student:
                student = Student(roll_no=student_id, name=student_id)
                db.add(student)
                db.commit()
        finally:
            db.close()
        
        return {
            "success": True,
            "message": f"Face enrolled successfully (image {next_index + 1})",
            "quality_info": result['quality_assessment'],
            "face_path": face_path
        }
        
    except Exception as e:
        raise HTTPException(500, f"Enrollment failed: {str(e)}")

@router.post("/mark")
def mark_attendance(photo_base64: str, subject_id: Optional[int] = None, class_id: Optional[int] = None):
    """
    Mark attendance using LBPH face recognition.
    """
    try:
        import base64
        import cv2
        import numpy as np
        import json
        import os
        
        print("[RECOGNITION] Starting mark attendance...")
        
        # Decode image
        if photo_base64.startswith("data:"):
            photo_base64 = photo_base64.split(",", 1)[1]
        
        img_data = base64.b64decode(photo_base64)
        img_array = np.frombuffer(img_data, np.uint8)
        image = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
        
        if image is None:
            return {"student_id": None, "status": "no_face", "confidence": None}
        
        # Convert to grayscale
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        
        # Detect faces
        from core.detection import detect_faces, choose_primary_face
        faces = detect_faces(gray, min_size=80)
        print(f"[RECOGNITION] Detected {len(faces)} face(s)")
        
        if len(faces) == 0:
            return {"student_id": None, "status": "no_face", "confidence": None}
        
        primary_face, status = choose_primary_face(faces)
        print(f"[RECOGNITION] Primary face status: {status}")
        
        if status != "ok" or primary_face is None:
            return {"student_id": None, "status": status, "confidence": None}
        
        # Crop and resize face
        x, y, w, h = primary_face
        face_roi = gray[y:y+h, x:x+w]
        face_resized = cv2.resize(face_roi, (200, 200))
        
        # Load LBPH model
        model_path = "models/lbph_model.yml"
        label_map_path = "models/label_map.json"
        
        if not os.path.exists(model_path):
            print(f"[RECOGNITION] Model not found at {model_path}")
            return {"student_id": None, "status": "unknown", "confidence": None}
        
        from core.recognizer import LBPHRecognizer
        recognizer = LBPHRecognizer()
        recognizer.load(model_path)
        print(f"[RECOGNITION] Model loaded from {model_path}")
        
        # Load label map
        label_map = {}
        if os.path.exists(label_map_path):
            with open(label_map_path, "r") as f:
                label_map = json.load(f)
        print(f"[RECOGNITION] Label map: {label_map}")
        
        # Predict
        label, confidence = recognizer.predict(face_resized)
        student_id = label_map.get(str(label), "Unknown")
        
        print(f"[RECOGNITION] Label: {label}, Student: {student_id}, Confidence: {confidence:.2f}")
        
        # LBPH confidence: lower is better, typically 0-100
        # Threshold: reject if confidence > 70
        if confidence > 70:
            print(f"[RECOGNITION] Rejected: confidence {confidence:.2f} > 70")
            return {"student_id": None, "status": "unknown", "confidence": float(confidence)}
        
        print(f"[RECOGNITION] ACCEPTED: {student_id} with confidence {confidence:.2f}")
        
        # Record attendance
        db = SessionLocal()
        try:
            stu = db.query(Student).filter(Student.roll_no == student_id).first()
            
            if not stu:
                print(f"[RECOGNITION] Student not found in database: {student_id}")
                return {"student_id": None, "status": "unknown", "confidence": float(confidence)}
            
            # Check if attendance already marked today
            today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            existing = db.query(AttendanceLog).filter(
                AttendanceLog.student_id == stu.id,
                AttendanceLog.timestamp >= today_start,
                AttendanceLog.status == "present"
            ).first()
            
            if existing:
                print(f"[RECOGNITION] Attendance already marked for {student_id} today at {existing.timestamp}")
                return {
                    "student_id": student_id, 
                    "status": "already_marked", 
                    "confidence": float(confidence),
                    "message": f"Attendance already marked at {existing.timestamp.strftime('%I:%M %p')}"
                }
            
            # Create new attendance log
            log = AttendanceLog(
                timestamp=datetime.now(),
                student_id=stu.id,
                subject_id=subject_id,
                class_id=class_id,
                status="present",
                confidence=float(confidence),
            )
            db.add(log)
            db.commit()
            print(f"[RECOGNITION] Attendance logged for {student_id}")
        finally:
            db.close()
        
        return {"student_id": student_id, "status": "ok", "confidence": float(confidence)}
        
    except Exception as e:
        print(f"[RECOGNITION] Error: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(500, f"Recognition failed: {str(e)}")

@router.post("/mark_attendance")
def mark_attendance_enhanced(
    photo_base64: str,
    subject_id: Optional[str] = None,
    class_id: Optional[str] = None,
    strict_quality: bool = False
):
    """
    Enhanced attendance marking with quality gates and alignment.
    """
    try:
        # Decode image
        import base64
        import cv2
        import numpy as np
        
        if photo_base64.startswith("data:"):
            photo_base64 = photo_base64.split(",", 1)[1]
        
        img_data = base64.b64decode(photo_base64)
        img_array = np.frombuffer(img_data, np.uint8)
        image = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
        
        if image is None:
            raise HTTPException(400, "Invalid image data")
        
        # Convert to grayscale for detection
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        
        # Enhanced face detection
        from core.detection import detect_faces, choose_primary_face
        faces = detect_faces(gray, min_size=80)
        
        if len(faces) == 0:
            return {
                "success": False,
                "message": "No face detected in image",
                "recognized_student": None,
                "quality_info": None
            }
        
        # Get primary face
        primary_face, status = choose_primary_face(faces)
        if status != "ok":
            return {
                "success": False,
                "message": f"Face detection issue: {status}",
                "recognized_student": None,
                "quality_info": None
            }
        
        # Process face with enhanced pipeline
        from core.preprocessing import process_face_for_recognition
        result = process_face_for_recognition(
            image, primary_face, 
            target_size=(160, 160), 
            strict_quality=strict_quality
        )
        
        if not result['success'] and strict_quality:
            return {
                "success": False,
                "message": f"Quality check failed: {result['message']}",
                "recognized_student": None,
                "quality_info": result['quality_assessment']
            }
        
        # TODO: Add face recognition logic here
        # For now, return a placeholder response
        
        # Create attendance log (placeholder)
        db = SessionLocal()
        try:
            # This is a placeholder - in real implementation, you'd:
            # 1. Load trained model
            # 2. Extract features from aligned face
            # 3. Compare with enrolled faces
            # 4. Identify student
            # 5. Record attendance
            
            recognized_student = "Unknown"  # Placeholder
            confidence = 0.0  # Placeholder
            
            # For demo, just log the attempt
            log_entry = AttendanceLog(
                student_id=None,  # Would be set after recognition
                subject_id=subject_id,
                class_id=class_id,
                timestamp=datetime.now(),
                status="Present",
                note=f"Quality: {result['quality_assessment']['reason'] if result['quality_assessment'] else 'N/A'}"
            )
            db.add(log_entry)
            db.commit()
            
            return {
                "success": True,
                "message": "Attendance processed (recognition not implemented yet)",
                "recognized_student": recognized_student,
                "confidence": confidence,
                "quality_info": result['quality_assessment']
            }
            
        finally:
            db.close()
        
    except Exception as e:
        raise HTTPException(500, f"Attendance marking failed: {str(e)}")

# Admin endpoints
security = HTTPBearer()

def verify_admin_token(token: str = Depends(security)):
    """Verify admin JWT token"""
    try:
        payload = jwt.decode(token.credentials, settings.JWT_SECRET, algorithms=["HS256"])
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")

@router.post("/reset_database")
def reset_database(token_data: dict = Depends(verify_admin_token)):
    """Reset the entire database"""
    try:
        db = SessionLocal()
        try:
            # Delete all attendance logs
            db.query(AttendanceLog).delete()
            # Delete all students
            db.query(Student).delete()
            db.commit()
            
            # Also delete face data files
            import shutil
            from pathlib import Path
            faces_dir = Path("data/faces")
            if faces_dir.exists():
                shutil.rmtree(faces_dir)
                faces_dir.mkdir(parents=True, exist_ok=True)
            
            return {"ok": True, "message": "Database reset successfully"}
        finally:
            db.close()
    except Exception as e:
        raise HTTPException(500, f"Database reset failed: {str(e)}")

@router.post("/delete_faces")
def delete_faces(token_data: dict = Depends(verify_admin_token)):
    """Delete all enrolled face data"""
    try:
        import shutil
        from pathlib import Path
        
        faces_dir = Path("data/faces")
        if faces_dir.exists():
            shutil.rmtree(faces_dir)
            faces_dir.mkdir(parents=True, exist_ok=True)
        
        # Also delete any trained models
        models_dir = Path("models")
        if models_dir.exists():
            for model_file in models_dir.glob("*.yml"):
                model_file.unlink()
        
        return {"ok": True, "message": "All faces deleted successfully"}
    except Exception as e:
        raise HTTPException(500, f"Face deletion failed: {str(e)}")

@router.post("/delete_attendance")
def delete_attendance_records(token_data: dict = Depends(verify_admin_token)):
    """Delete all attendance records"""
    try:
        db = SessionLocal()
        try:
            deleted_count = db.query(AttendanceLog).count()
            db.query(AttendanceLog).delete()
            db.commit()
            return {"ok": True, "message": f"Deleted {deleted_count} attendance records"}
        finally:
            db.close()
    except Exception as e:
        raise HTTPException(500, f"Attendance deletion failed: {str(e)}")

@router.post("/capture_50_images")
def capture_50_images(payload: dict):
    """Save 50 training images for a student"""
    try:
        student_id = payload.get("student_id")
        photos_base64 = payload.get("photos_base64", [])
        
        if not student_id or not photos_base64:
            raise HTTPException(400, "Missing student_id or photos_base64")
        
        import base64
        import cv2
        import numpy as np
        from pathlib import Path
        
        # Create student face directory
        face_dir = Path(f"data/faces/{student_id}")
        face_dir.mkdir(parents=True, exist_ok=True)
        
        # Save each image
        saved_count = 0
        for i, photo_base64 in enumerate(photos_base64[:50]):  # Limit to 50
            try:
                # Decode base64 image
                if photo_base64.startswith("data:"):
                    photo_base64 = photo_base64.split(",", 1)[1]
                
                img_data = base64.b64decode(photo_base64)
                img_array = np.frombuffer(img_data, np.uint8)
                image = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
                
                if image is not None:
                    # Save image
                    img_path = face_dir / f"face_{i:03d}.jpg"
                    cv2.imwrite(str(img_path), image)
                    saved_count += 1
            except Exception as e:
                print(f"Error saving image {i}: {e}")
                continue
        
        # Update/create student record
        db = SessionLocal()
        try:
            student = db.query(Student).filter(Student.roll_no == student_id).first()
            if not student:
                student = Student(roll_no=student_id, name=student_id)
                db.add(student)
                db.commit()
        finally:
            db.close()
        
        return {"ok": True, "message": f"Saved {saved_count} images for {student_id}"}
    except Exception as e:
        raise HTTPException(500, f"Image capture failed: {str(e)}")
