# api/routers/web_fast.py
from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import List, Optional, Dict
from datetime import datetime, timedelta
import os, re, base64, csv, json, glob, time, shutil
import cv2
import numpy as np

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from scripts.init_db import Base, Student, AttendanceLog
from config.settings import settings

# --- core helpers (unified, robust path) ---
from core.detection import detect_faces, choose_primary_face
from core.preprocessing import to_gray, equalize, crop_face, is_good_quality_face
from core.trainer import train_and_save, MODEL_PATH
from core.recognizer_dlib import DlibFaceRecognizer

engine = create_engine(settings.DB_URL, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

router = APIRouter()

# -------------- utilities --------------

def _b64_to_image(b64: str) -> np.ndarray:
    if not b64:
        raise HTTPException(400, "Empty image data")
    if b64.startswith("data:"):
        try:
            b64 = b64.split(",", 1)[1]
        except Exception:
            pass
    data = base64.b64decode(b64)
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "Invalid image data")
    return img

def _sanitize_id(raw: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_\-]", "_", (raw or "").strip())
    s = re.sub(r"_+", "_", s).strip(" _-")
    return s

def _ensure_student(db, sid: str, name: Optional[str], email: Optional[str], class_name: Optional[str]):
    # sid is treated as "roll_no" in our schema
    stu = db.query(Student).filter(Student.roll_no == sid).first()
    if not stu:
        stu = Student(roll_no=sid, name=name or sid)
        db.add(stu)
        db.commit()
    return stu

def _export_mark(date_str: str, row: Dict[str, str]):
    os.makedirs("reports/exports", exist_ok=True)
    path = f"reports/exports/{date_str}.csv"
    is_new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["timestamp", "student_id", "status", "subject_id", "class_id", "confidence"])
        if is_new:
            w.writeheader()
        w.writerow(row)

# -------------- register student --------------

class RegisterIn(BaseModel):
    id: str
    name: Optional[str] = None
    email: Optional[str] = None
    class_name: Optional[str] = None
    photo_base64: Optional[str] = None  # optional one-off photo

class RegisterOut(BaseModel):
    ok: bool
    msg: str
    saved: int = 0

@router.post("/register_student", response_model=RegisterOut)
def register_student(payload: RegisterIn, tasks: BackgroundTasks):
    sid = _sanitize_id(payload.id)
    if not sid:
        raise HTTPException(400, "Invalid student id")

    dest = os.path.join("data", "faces", sid)
    os.makedirs(dest, exist_ok=True)

    saved = 0
    if payload.photo_base64:
        img = _b64_to_image(payload.photo_base64)
        gray = to_gray(img)
        faces = detect_faces(gray, min_size=120)
        rect, status = choose_primary_face(faces) if len(faces) else (None, "no_face")
        if status == "ok" and rect is not None:
            x, y, w, h = rect
            # Save BGR face (not grayscale) for better dlib training
            face_bgr = img[y:y+h, x:x+w]
            # Still check quality on grayscale (equalized)
            face_gray = crop_face(equalize(gray), (x, y, w, h))
            if is_good_quality_face(face_gray, min_variance=20.0):
                fn = os.path.join(dest, f"img_{saved:03d}.jpg")
                cv2.imwrite(fn, face_bgr)  # Save color image
                saved += 1

    # upsert student
    db = SessionLocal()
    try:
        _ensure_student(db, sid, payload.name, payload.email, payload.class_name)
    finally:
        db.close()

    # train asynchronously; return instantly
    tasks.add_task(train_and_save)

    return {"ok": True, "msg": "Student registered successfully. Training in background.", "saved": saved}

# -------------- capture 50 images --------------

class Capture50In(BaseModel):
    student_id: str
    student_name: Optional[str] = None
    photos_base64: List[str]

@router.post("/capture_50_images", response_model=RegisterOut)
def capture_50_images(payload: Capture50In, tasks: BackgroundTasks):
    sid = _sanitize_id(payload.student_id)
    if not sid:
        raise HTTPException(400, "Invalid student id")

    dest = os.path.join("data", "faces", sid)
    os.makedirs(dest, exist_ok=True)

    saved = 0
    for photo_b64 in payload.photos_base64[:50]:
        try:
            img = _b64_to_image(photo_b64)
            gray = to_gray(img)
            faces = detect_faces(gray, min_size=120)
            rect, status = choose_primary_face(faces) if len(faces) else (None, "no_face")
            if status != "ok" or rect is None:
                continue
            x, y, w, h = rect
            # Save BGR face (not grayscale) for better dlib training
            face_bgr = img[y:y+h, x:x+w]
            # Still check quality on grayscale (equalized)
            face_gray = crop_face(equalize(gray), (x, y, w, h))
            if not is_good_quality_face(face_gray, min_variance=20.0):
                continue
            fn = os.path.join(dest, f"img_{saved:03d}.jpg")
            cv2.imwrite(fn, face_bgr)  # Save color image for dlib
            saved += 1
        except Exception:
            continue

    if saved == 0:
        return {"ok": False, "msg": "No usable faces captured.", "saved": 0}

    # Add student to database
    db = SessionLocal()
    try:
        student = db.query(Student).filter(Student.roll_no == sid).first()
        if not student:
            # Use provided name or fallback to student_id
            student_name = payload.student_name if payload.student_name else sid
            student = Student(roll_no=sid, name=student_name)
            db.add(student)
            db.commit()
            print(f"[REGISTRATION] Added student {sid} ({student_name}) to database")
        else:
            # Update name if provided and different
            if payload.student_name and student.name != payload.student_name:
                student.name = payload.student_name
                db.commit()
                print(f"[REGISTRATION] Updated student {sid} name to {payload.student_name}")
    finally:
        db.close()

    # train later
    tasks.add_task(train_and_save)
    return {"ok": True, "msg": "Captured images saved. Training in background.", "saved": saved}

# -------------- mark attendance --------------

class MarkIn(BaseModel):
    photo_base64: str
    subject_id: Optional[int] = None
    class_id: Optional[int] = None

class MarkOut(BaseModel):
    student_id: Optional[str] = None
    status: str
    confidence: Optional[float] = None

@router.post("/mark", response_model=MarkOut)
def mark(payload: MarkIn):
    # load model
    rec = DlibFaceRecognizer()
    try:
        rec.load(MODEL_PATH)
        print(f"[RECOGNITION] Model loaded from {MODEL_PATH}")
    except Exception as e:
        print(f"[RECOGNITION] Failed to load model: {e}")
        raise HTTPException(500, f"Recognizer unavailable: {e}")

    # label map - use absolute path
    import os as _os
    base_dir = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
    label_map_path = _os.path.join(base_dir, "models", "label_map.json")
    
    try:
        with open(label_map_path, "r", encoding="utf-8") as f:
            label_map = json.load(f)
        print(f"[RECOGNITION] Label map loaded from {label_map_path}: {label_map}")
    except Exception as e:
        print(f"[RECOGNITION] Failed to load label map from {label_map_path}: {e}")
        label_map = {}
    inv = {}
    for k, v in label_map.items():
        try:
            inv[int(v)] = k
        except Exception:
            inv[v] = k
    print(f"[RECOGNITION] Inverse label map: {inv}")

    img = _b64_to_image(payload.photo_base64)
    gray = to_gray(img)
    faces = detect_faces(gray, min_size=120)
    print(f"[RECOGNITION] Detected {len(faces)} face(s)")
    rect, status = choose_primary_face(faces) if len(faces) else (None, "no_face")
    print(f"[RECOGNITION] Primary face status: {status}")

    if status == "no_face":
        return {"student_id": None, "status": "no_face", "confidence": None}
    if status == "multi_face":
        return {"student_id": None, "status": "multi_face", "confidence": None}

    if rect is None:
        return {"student_id": None, "status": "no_face", "confidence": None}
    x, y, w, h = rect
    # CRITICAL: Crop from BGR image for dlib (preserves color information)
    # Use grayscale only for detection, not for recognition
    face_gray = crop_face(equalize(gray), (x, y, w, h))
    face_bgr = img[y:y+h, x:x+w]  # Crop from original color image
    print(f"[RECOGNITION] Face cropped: BGR {face_bgr.shape}, Gray {face_gray.shape}")
    
    # Quality check on grayscale (for variance calculation)
    # Lowered from 25.0 to 15.0 to be more permissive
    if not is_good_quality_face(face_gray, min_variance=15.0):
        print(f"[RECOGNITION] Face quality check failed (variance < 15.0)")
        return {"student_id": None, "status": "low_quality", "confidence": None}

    # CRITICAL: Pass BGR face to dlib recognizer for true RGB color information
    lbl, conf = rec.predict(face_bgr)  # conf ∈ [0..1], higher is better
    person = inv.get(lbl, "Unknown")

    # Debug logging
    print(f"[RECOGNITION] Label: {lbl}, Person: {person}, Confidence: {conf:.3f}")

    # accept threshold (tune via env) - lowered from 0.40 to 0.20
    if conf < 0.20:
        print(f"[RECOGNITION] Rejected: confidence {conf:.3f} < 0.20")
        return {"student_id": None, "status": "unknown", "confidence": float(conf)}
    
    print(f"[RECOGNITION] ACCEPTED: {person} with confidence {conf:.3f}")

    # Check if person is Unknown
    if person == "Unknown":
        print(f"[RECOGNITION] Person is Unknown, not logging attendance")
        return {"student_id": None, "status": "unknown", "confidence": float(conf)}

    # DB + CSV
    now = datetime.now()
    db = SessionLocal()
    try:
        # map recognized external id (roll_no) to internal Student.id for FK
        stu = db.query(Student).filter(Student.roll_no == person).first()
        
        if not stu:
            print(f"[RECOGNITION] Student {person} not found in database")
            return {"student_id": None, "status": "unknown", "confidence": float(conf)}
        
        # Check for duplicate attendance within last 2 minutes (debounce)
        two_minutes_ago = now - timedelta(minutes=2)
        recent_log = db.query(AttendanceLog).filter(
            AttendanceLog.student_id == stu.id,
            AttendanceLog.timestamp >= two_minutes_ago
        ).first()
        
        if recent_log:
            print(f"[RECOGNITION] Duplicate attendance blocked - already logged at {recent_log.timestamp}")
            return {"student_id": person, "status": "debounced", "confidence": float(conf)}

        # Enforce one attendance per student per day
        day_start = datetime(now.year, now.month, now.day)
        day_end = day_start + timedelta(days=1)
        today_log = db.query(AttendanceLog).filter(
            AttendanceLog.student_id == stu.id,
            AttendanceLog.timestamp >= day_start,
            AttendanceLog.timestamp < day_end
        ).first()
        if today_log:
            print(f"[RECOGNITION] Already marked today at {today_log.timestamp}; skipping new entry")
            return {"student_id": person, "status": "already_marked", "confidence": float(conf)}

        # Log attendance
        log = AttendanceLog(
            timestamp=now,
            student_id=stu.id,
            subject_id=payload.subject_id,
            class_id=payload.class_id,
            status="present",
            note=f"Confidence: {conf:.3f}",
        )
        db.add(log)
        db.commit()
        print(f"[RECOGNITION] Attendance logged for {person}")
    finally:
        db.close()

    _export_mark(now.strftime("%Y-%m-%d"), {
        "timestamp": now.isoformat(timespec="seconds"),
        "student_id": person,
        "status": "present",
        "subject_id": str(payload.subject_id or ""),
        "class_id": str(payload.class_id or ""),
        "confidence": f"{conf:.3f}",
    })

    return {"student_id": person, "status": "ok", "confidence": float(conf)}

# -------------- stats & records --------------

@router.get("/students")
def get_students():
    """Get all students for dropdown/selection."""
    db = SessionLocal()
    try:
        students = db.query(Student).all()
        # Ensure proper type conversion for JSON serialization
        return [
            {
                "roll_no": str(s.roll_no) if s.roll_no else "",
                "name": str(s.name) if s.name else ""
            } 
            for s in students
        ]
    except Exception as e:
        print(f"[STUDENTS] Database error: {e}")
        # Return empty list on error to prevent frontend crash
        return []
    finally:
        db.close()

@router.get("/student_photo/{student_id}")
def get_student_photo(student_id: str):
    """Get a student's photo (first captured image)."""
    from fastapi.responses import FileResponse
    
    # Sanitize student_id
    student_id = _sanitize_id(student_id)
    if not student_id:
        raise HTTPException(400, "Invalid student ID")
    
    # Look for first image in student's folder
    student_dir = os.path.join("data", "faces", student_id)
    if not os.path.exists(student_dir):
        raise HTTPException(404, "Student photos not found")
    
    # Find first image
    for filename in sorted(os.listdir(student_dir)):
        if filename.endswith(('.jpg', '.jpeg', '.png')):
            photo_path = os.path.join(student_dir, filename)
            return FileResponse(photo_path, media_type="image/jpeg")
    
    raise HTTPException(404, "No photo found for student")

class ValidateFaceIn(BaseModel):
    photo_base64: str

@router.post("/validate_face")
def validate_face(payload: ValidateFaceIn):
    """
    Validate if a face is present in the image for registration.
    """
    try:
        img = _b64_to_image(payload.photo_base64)
        gray = to_gray(img)
        faces = detect_faces(gray, min_size=80)
        
        face_count = len(faces)
        
        if face_count == 0:
            return {
                "face_detected": False,
                "face_count": 0,
                "message": "No face detected - Position your face in the center"
            }
        elif face_count > 1:
            return {
                "face_detected": True,
                "face_count": face_count,
                "message": "Multiple faces detected - Ensure only one person in frame"
            }
        
        return {
            "face_detected": True,
            "face_count": 1,
            "message": "✓ Good! Hold steady..."
        }
    except Exception as e:
        print(f"[VALIDATE_FACE] Error: {e}")
        return {
            "face_detected": False,
            "face_count": 0,
            "message": "Error validating face"
        }

@router.get("/stats")
def stats():
    db = SessionLocal()
    try:
        total_students = db.query(Student).count()
        total_logs = db.query(AttendanceLog).count()
    except Exception as e:
        # Handle database errors gracefully
        print(f"[STATS] Database error: {e}")
        total_students = 0
        total_logs = 0
    finally:
        db.close()

    today = datetime.now().strftime("%Y-%m-%d")
    path = f"reports/exports/{today}.csv"
    present_today = 0
    if os.path.exists(path):
        try:
            with open(path, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    if (row.get("status") or "").lower() == "present":
                        present_today += 1
        except Exception:
            pass

    # Ensure all values are JSON serializable
    return {
        "total_students": int(total_students),
        "total_logs": int(total_logs),
        "present_today": int(present_today)
    }

@router.get("/records")
def records(date: Optional[str] = None):
    """Get attendance records for a specific date (defaults to today)."""
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    
    rows = []
    db = SessionLocal()
    try:
        # Parse the date
        target_date = datetime.strptime(date, "%Y-%m-%d")
        day_start = datetime(target_date.year, target_date.month, target_date.day)
        day_end = day_start + timedelta(days=1)
        
        # Query attendance logs for the date
        logs = db.query(AttendanceLog).filter(
            AttendanceLog.timestamp >= day_start,
            AttendanceLog.timestamp < day_end
        ).order_by(AttendanceLog.timestamp.desc()).all()
        
        # Transform to frontend format
        for log in logs:
            student = db.query(Student).filter(Student.id == log.student_id).first()
            student_id = student.roll_no if student else "Unknown"
            
            rows.append({
                "timestamp": log.timestamp.isoformat(),
                "person_id": student_id,  # Frontend expects 'person_id'
                "student_id": student_id,
                "status": log.status or "present",
                "subject_id": str(log.subject_id or ""),
                "class_id": str(log.class_id or ""),
            })
    except Exception as e:
        print(f"[RECORDS] Error fetching records: {e}")
        rows = []
    finally:
        db.close()
    
    return {"date": date, "rows": rows}

# -------------- DANGER ZONE: delete attendance --------------

@router.post("/danger/delete_attendance")
def danger_delete_attendance() -> dict:
    """
    Danger Zone: delete ALL attendance logs from DB and remove CSV exports.
    Always returns 200 with JSON so the frontend never tries to parse an empty body.
    Idempotent: safe to run multiple times.
    """
    deleted_db = 0
    errors: List[str] = []

    # 1) Delete DB rows (bulk)
    db = SessionLocal()
    try:
        deleted_db = db.query(AttendanceLog).delete(synchronize_session=False)
        db.commit()
    except Exception as e:
        db.rollback()
        errors.append(f"db:{e}")
    finally:
        db.close()

    # 2) Delete CSV exports (retry small lock windows on Windows)
    deleted_files = 0
    export_dir = os.path.join("reports", "exports")
    try:
        if os.path.isdir(export_dir):
            for p in glob.glob(os.path.join(export_dir, "*.csv")):
                try:
                    for _ in range(3):
                        try:
                            os.remove(p)
                            deleted_files += 1
                            break
                        except PermissionError:
                            time.sleep(0.05)
                except Exception as fe:
                    errors.append(f"file:{os.path.basename(p)}:{fe}")
    except Exception as dir_err:
        errors.append(f"dir:{dir_err}")

    return {
        "ok": len(errors) == 0,
        "deleted_db": int(deleted_db),
        "deleted_files": int(deleted_files),
        "errors": errors,
    }


# -------------- DANGER ZONE: reset entire database + assets --------------

@router.post("/reset_database")
def reset_database() -> dict:
    """
    Danger Zone: Drop and recreate all DB tables, clear generated face images,
    remove generated models/label maps (but keep large shipped dlib files),
    and delete exported CSV reports. Returns JSON with ok/errors so frontend
    can report status.
    """
    errors = []

    # 1) Drop and recreate DB schema
    try:
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
    except Exception as e:
        errors.append(f"db:{e}")

    # 2) Remove enrolled face images (data/faces/*)
    try:
        faces_root = os.path.join("data", "faces")
        if os.path.isdir(faces_root):
            for entry in glob.glob(os.path.join(faces_root, "*")):
                try:
                    if os.path.isdir(entry):
                        shutil.rmtree(entry)
                    else:
                        os.remove(entry)
                except Exception as fe:
                    errors.append(f"faces:{os.path.basename(entry)}:{fe}")
        # ensure directory exists afterwards
        os.makedirs(faces_root, exist_ok=True)
    except Exception as e:
        errors.append(f"faces_root:{e}")

    # 3) Remove generated model files (but keep shipped .dat files)
    try:
        models_dir = "models"
        candidates = [
            os.path.join(models_dir, "lbph_model.yml"),
            os.path.join(models_dir, "dlib_recognizer.pkl"),
            os.path.join(models_dir, "label_map.json"),
        ]
        for p in candidates:
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception as me:
                errors.append(f"models:{os.path.basename(p)}:{me}")
    except Exception as e:
        errors.append(f"models_dir:{e}")

    # 4) Delete exported report CSVs
    try:
        export_dir = os.path.join("reports", "exports")
        deleted_files = 0
        if os.path.isdir(export_dir):
            for p in glob.glob(os.path.join(export_dir, "*.csv")):
                try:
                    os.remove(p)
                    deleted_files += 1
                except Exception as fe:
                    errors.append(f"reports:{os.path.basename(p)}:{fe}")
    except Exception as e:
        errors.append(f"reports_dir:{e}")

    return {"ok": len(errors) == 0, "errors": errors}

@router.post("/delete_faces")
def delete_faces() -> dict:
    """Delete all enrolled face data."""
    try:
        faces_dir = os.path.join("data", "faces")
        if os.path.exists(faces_dir):
            shutil.rmtree(faces_dir)
            os.makedirs(faces_dir, exist_ok=True)
        
        # Also delete trained models
        models_to_delete = [
            "models/lbph_model.yml",
            "models/dlib_recognizer.pkl",
            "models/label_map.json"
        ]
        for model_file in models_to_delete:
            if os.path.exists(model_file):
                os.remove(model_file)
        
        return {"ok": True, "message": "All faces deleted successfully"}
    except Exception as e:
        return {"ok": False, "message": f"Face deletion failed: {str(e)}"}

@router.post("/delete_attendance")
def delete_attendance() -> dict:
    """Delete all attendance records (alias for danger/delete_attendance)."""
    return danger_delete_attendance()
