"""Pydantic models — request bodies for all endpoints."""
import re
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator

_HFR_RE = re.compile(r"^IN\d{10}$")

class LoginIn(BaseModel):
    username: str
    password: str

class PatientIn(BaseModel):
    name: str
    age: int
    gender: str
    phone: str
    department: str
    insurance_provider: Optional[str] = "Self-Pay"
    status: str = "Active"
    blood_group: Optional[str] = "O+"
    allergies: Optional[str] = ""

class PatientUpdate(BaseModel):
    name: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[str] = None
    phone: Optional[str] = None
    department: Optional[str] = None
    insurance_provider: Optional[str] = None
    status: Optional[str] = None
    blood_group: Optional[str] = None
    allergies: Optional[str] = None

class OPDVisitIn(BaseModel):
    patient_id: str
    chief_complaint: str
    vitals: Dict[str, Any] = Field(default_factory=dict)

class SOAPGenerateIn(BaseModel):
    patient_id: str
    chief_complaint: str
    vitals: Dict[str, Any] = Field(default_factory=dict)
    history: Optional[str] = ""

class OPDVisitUpdate(BaseModel):
    soap_subjective: Optional[str] = None
    soap_objective: Optional[str] = None
    soap_assessment: Optional[str] = None
    soap_plan: Optional[str] = None
    status: Optional[str] = None

class PharmacyItemIn(BaseModel):
    name: str
    sku: str
    category: str
    stock: int
    reorder_level: int
    unit_price: float
    expiry_date: str
    batch_no: str
    supplier: str

class DispenseIn(BaseModel):
    item_id: str
    quantity: int
    patient_id: Optional[str] = None

class PrescriptionIn(BaseModel):
    drug: str
    dose: str
    frequency: str
    duration_days: int = 7
    prescribed_by: Optional[str] = None

class ClaimIn(BaseModel):
    tpa: str
    amount: float
    status: str = "Pending"

class AgentRunIn(BaseModel):
    agent_id: str
    input_text: str

class VitalsIn(BaseModel):
    bp_sys: int
    bp_dia: int
    hr: int
    temp: float
    spo2: int
    rr: Optional[int] = 16
    notes: Optional[str] = ""

class AppointmentIn(BaseModel):
    patient_id: str
    doctor_username: str
    department: str
    start_time: str
    duration_min: int = 30
    type: str = "OPD"
    notes: Optional[str] = ""

class AppointmentStatusIn(BaseModel):
    status: str

class HospitalIn(BaseModel):
    name: str
    city: str
    beds: int
    doctors: int = 0
    code: str
    plan: Optional[str] = "Professional"
    status: Optional[str] = "active"
    # ABDM (Ayushman Bharat Digital Mission) — optional per-hospital config
    abdm_enabled: Optional[bool] = False
    hfr_id: Optional[str] = None                 # Health Facility Registry ID (10-digit)
    hpr_id: Optional[str] = None                 # Healthcare Professionals Registry — admin
    abdm_client_id: Optional[str] = None
    abdm_client_secret: Optional[str] = None
    abdm_environment: Optional[str] = "sandbox"  # sandbox | production

    @field_validator("hfr_id")
    @classmethod
    def _validate_hfr(cls, v: Optional[str]) -> Optional[str]:
        if v in (None, ""):
            return v
        v = v.upper().strip()
        if not _HFR_RE.match(v):
            raise ValueError("HFR ID must be 'IN' followed by exactly 10 digits (e.g. IN0123456789)")
        return v

    @field_validator("abdm_environment")
    @classmethod
    def _validate_env(cls, v: Optional[str]) -> Optional[str]:
        if v not in (None, "sandbox", "production"):
            raise ValueError("abdm_environment must be 'sandbox' or 'production'")
        return v or "sandbox"

class StaffIn(BaseModel):
    username: str
    password: str
    name: str
    email: str
    role: str
    hospital_id: Optional[str] = None
    department: Optional[str] = ""
    on_duty: Optional[bool] = True

class MARAdministerIn(BaseModel):
    slot_id: str
    barcode_scanned: str

class DispenseRxIn(BaseModel):
    prescription_id: str
    pharmacy_item_sku: Optional[str] = None
    barcode_scanned: Optional[str] = None
    quantity: int = 1

class ClaimActionIn(BaseModel):
    action: str
    reason: Optional[str] = ""

class LabResultEntryIn(BaseModel):
    findings: str
    values: Optional[Dict[str, Any]] = None
    impression: Optional[str] = ""
    verified: bool = False

class ConsentToggleIn(BaseModel):
    consent_id: str
    granted: bool
