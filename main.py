from fastapi import FastAPI, Depends, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
import uuid
import os
import random
from fastapi import FastAPI, Depends, UploadFile, File, Form, HTTPException, Header
from pydantic import BaseModel
from database import engine, Base, get_db
import models
from ai_engine import analyze_patient_data
import requests

# Create DB Tables
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="TRIAGE-AI Backend")

# --- CORS SETUP ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # The wildcard '*' tells it to trust your phone's IP
    allow_credentials=True,
    allow_methods=["*"], # This explicitly allows the 'OPTIONS' request!
    allow_headers=["*"],
)

# Pydantic models for incoming Auth data
class RegisterData(BaseModel):
    name: str
    location: str
    phone: str
    password: str
    security_question: str # <-- NEW
    security_answer: str   # <-- NEW

class VerifyUserData(BaseModel):
    phone: str

class ResetPasswordData(BaseModel):
    phone: str
    answer: str
    new_password: str

class LoginData(BaseModel):
    phone: str
    password: str

class OTPRequestData(BaseModel):
    phone: str

class OTPVerifyData(BaseModel):
    phone: str
    otp: str

# 1. AUTHENTICATION ENDPOINTS
@app.post("/api/register")
def register_worker(data: RegisterData, db: Session = Depends(get_db)):
    existing = db.query(models.HealthWorker).filter(models.HealthWorker.phone == data.phone).first()
    if existing:
        raise HTTPException(status_code=400, detail="Phone number already registered")
    
    new_worker = models.HealthWorker(**data.dict())
    db.add(new_worker)
    db.commit()
    db.refresh(new_worker)
    return {"worker_id": new_worker.id, "name": new_worker.name}

@app.post("/api/login")
def login_worker(data: LoginData, db: Session = Depends(get_db)):
    worker = db.query(models.HealthWorker).filter(models.HealthWorker.phone == data.phone, models.HealthWorker.password == data.password).first()
    if not worker:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return {"worker_id": worker.id, "name": worker.name}

# --- 1. GENERATE & SEND (SIMULATE) OTP ---
@app.post("/api/request-recovery-otp")
def request_recovery_otp(data: OTPRequestData, db: Session = Depends(get_db)):
    worker = db.query(models.HealthWorker).filter(models.HealthWorker.phone == data.phone).first()
    if not worker:
        raise HTTPException(status_code=404, detail="Phone number not found")
    
    # Generate a 6-digit OTP
    otp = str(random.randint(100000, 999999))
    worker.otp_code = otp
    db.commit()
    
    # 🚨 THE SIMULATION: Print it to the backend terminal beautifully
    print(f"\n{'='*50}")
    print(f"📲 MOCK SMS GATEWAY")
    print(f"To: {data.phone}")
    print(f"Message: Your TRIAGE-AI recovery OTP is {otp}. Do not share this with anyone.")
    print(f"{'='*50}\n")
    
    return {"message": "OTP generated successfully"}

# --- 2. VERIFY OTP ---
@app.post("/api/verify-otp")
def verify_otp(data: OTPVerifyData, db: Session = Depends(get_db)):
    worker = db.query(models.HealthWorker).filter(models.HealthWorker.phone == data.phone).first()
    if not worker or worker.otp_code != data.otp:
        raise HTTPException(status_code=401, detail="Invalid OTP")
    
    return {"security_question": worker.security_question}

# --- 3. VERIFY ANSWER & RESET PASSWORD ---
@app.post("/api/reset-password")
def reset_password(data: ResetPasswordData, db: Session = Depends(get_db)):
    worker = db.query(models.HealthWorker).filter(models.HealthWorker.phone == data.phone).first()
    if not worker:
        raise HTTPException(status_code=404, detail="Worker not found")
    
    if worker.security_answer.strip().lower() != data.answer.strip().lower():
        raise HTTPException(status_code=401, detail="Incorrect security answer")
    
    worker.password = data.new_password
    worker.otp_code = None # Clear the OTP so it can't be reused
    db.commit()
    return {"message": "Password updated successfully"}

@app.post("/api/reset-password")
def reset_password(data: ResetPasswordData, db: Session = Depends(get_db)):
    worker = db.query(models.HealthWorker).filter(models.HealthWorker.phone == data.phone).first()
    if not worker:
        raise HTTPException(status_code=404, detail="Worker not found")
    
    # Simple case-insensitive check for the answer
    if worker.security_answer.strip().lower() != data.answer.strip().lower():
        raise HTTPException(status_code=401, detail="Incorrect security answer")
    
    # Update password and save
    worker.password = data.new_password
    db.commit()
    return {"message": "Password updated successfully"}

UPLOAD_DIR = "uploads/images"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# SERVE STATIC FILES: This exposes the uploads folder so the React dashboard can display the images
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# 2. UPDATE TRIAGE ENDPOINT
@app.post("/api/triage/analyze")
async def process_triage(
    name: str = Form(...),
    phone: str = Form(...),
    age: int = Form(...),
    gender: str = Form(...),
    symptoms: str = Form(""),
    image: UploadFile = File(None),
    worker_id: int = Header(...), # <-- Require worker_id from frontend
    db: Session = Depends(get_db)
):
    try:
        # 1. Handle Optional Image Upload
        image_path = None
        image_bytes = None
        if image:
            image_bytes = await image.read()
            image_path = f"{UPLOAD_DIR}/{uuid.uuid4()}_{image.filename}"
            with open(image_path, "wb") as f:
                f.write(image_bytes)

        # 2. Call Gemini Engine
        ai_result = analyze_patient_data(age, gender, symptoms, image_bytes)

        # 3. SEQUENTIAL ID GENERATION
        # Look for the last inserted patient ID in the database
        last_patient = db.query(models.Patient).order_by(models.Patient.id.desc()).first()
        
        if last_patient and last_patient.id.startswith("P-"):
            try:
                last_num = int(last_patient.id.split("-")[1])
                new_num = last_num + 1
            except ValueError:
                new_num = 1001
        else:
            new_num = 1001 # Start at P-1001 if database is empty
            
        patient_id = f"P-{new_num:04d}" 
        
        # 4. Save to Database
        new_patient = models.Patient(id=patient_id, worker_id=worker_id, name=name, phone=phone, age=age, gender=gender)
        db.add(new_patient)
        
        new_assessment = models.TriageAssessment(
            patient_id=patient_id,
            symptoms_text=symptoms,
            image_path=image_path,
            urgency_level=ai_result["level"],
            predicted_disease=ai_result["disease"],
            action_plan=ai_result["actionPlan"],
            visual_findings=ai_result["visualFindings"]
        )
        db.add(new_assessment)
        db.commit()

        return {
            "patientId": patient_id,
            "aiAnalysis": ai_result
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/patients")
def get_patients(worker_id: int = Header(...), db: Session = Depends(get_db)): # <-- Require worker_id
    records = db.query(models.TriageAssessment, models.Patient).join(
        models.Patient, models.TriageAssessment.patient_id == models.Patient.id
    ).filter(
        models.Patient.worker_id == worker_id # <-- FILTER BY LOGGED IN WORKER
    ).order_by(models.TriageAssessment.created_at.desc()).all()

    results = []
    for assessment, patient in records:
        symptoms_list = [s.strip() for s in assessment.symptoms_text.split(",") if s.strip()]
        
        # Format the full URL so the frontend can render the image
        image_url = f"https://triage-ai-api.onrender.com/{assessment.image_path}" if assessment.image_path else None

        # --- NEW: Convert old 'Low' database entries to 'Stable' ---
        db_severity = assessment.urgency_level
        display_severity = "Stable" if db_severity == "Low" else db_severity

        results.append({
            "id": patient.id,
            "name": patient.name,
            "phone": patient.phone,
            "gender": patient.gender,
            "date": assessment.created_at.isoformat(),
            "displayDate": assessment.created_at.strftime("%b %d"),
            "time": assessment.created_at.strftime("%I:%M %p"),
            "disease": assessment.predicted_disease,
            "severity": display_severity, # <-- Use the converted severity
            "symptoms": symptoms_list,
            "actionPlan": assessment.action_plan,
            "imageUrl": image_url,
            "visualFindings": assessment.visual_findings or []
        })
        
    return results
