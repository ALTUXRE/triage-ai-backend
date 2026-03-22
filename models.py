from sqlalchemy import Column, Integer, String, Text, ForeignKey, DateTime, JSON
from sqlalchemy.sql import func
from database import Base

class HealthWorker(Base):
    __tablename__ = "health_workers"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    phone = Column(String, unique=True, index=True)
    location = Column(String)
    password = Column(String) 
    
    # --- NEW COLUMNS ---
    security_question = Column(String)
    security_answer = Column(String)
    otp_code = Column(String, nullable=True) # <-- ADD THIS LINE

class Patient(Base):
    __tablename__ = "patients"

    id = Column(String, primary_key=True, index=True) # e.g., P-1042
    worker_id = Column(Integer, ForeignKey("health_workers.id")) # <-- NEW LINK
    name = Column(String, index=True)
    phone = Column(String)
    age = Column(Integer)
    gender = Column(String)

class TriageAssessment(Base):
    __tablename__ = "assessments"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(String, ForeignKey("patients.id"))
    symptoms_text = Column(Text)
    image_path = Column(String, nullable=True) 
    
    urgency_level = Column(String) 
    predicted_disease = Column(String)
    action_plan = Column(JSON) 
    visual_findings = Column(JSON, nullable=True) 
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())