"""Synthetic, read-only EHR adapter. No real clinical information."""

PATIENTS = [
    ("P-1001", "Asha Rao", "1984-06-12", "Internal medicine", "DR-01"),
    ("P-1002", "Rohan Mehta", "1992-02-17", "General practice", "DR-01"),
    ("P-1003", "Maya Iyer", "1975-11-04", "Internal medicine", "DR-01"),
    ("P-9001", "Demo Restricted", "1990-01-01", "Restricted chart", "DR-99"),
]
# These are invented chart entries, not treatment recommendations.
RECORDS = [
    ("R-101", "P-1001", "allergies", "2026-11-28", "Medication allergy", "Penicillin — rash (patient-reported)."),
    ("R-102", "P-1001", "medications", "2026-12-10", "Active medication list", "Metformin; losartan. Doses not recorded in this demo."),
    ("R-103", "P-1001", "conditions", "2026-12-10", "Problem list", "Type 2 diabetes; hypertension."),
    ("R-104", "P-1001", "labs", "2026-12-18", "HbA1c", "7.2% — recorded laboratory result."),
    ("R-105", "P-1001", "labs", "2026-12-18", "Creatinine", "0.88 mg/dL — recorded laboratory result."),
    ("R-106", "P-1001", "visits", "2026-12-20", "Outpatient follow-up", "Routine diabetes review; medication reconciliation documented."),
    ("R-107", "P-1001", "notes", "2026-12-20", "Clinician note", "Patient reported walking regularly and requested review of recent laboratory results."),
    ("R-201", "P-1002", "allergies", "2026-12-12", "Allergy review", "No known drug allergies documented at this encounter."),
    ("R-202", "P-1002", "medications", "2026-12-12", "Active medication list", "Cetirizine. Dose not recorded in this demo."),
    ("R-203", "P-1002", "conditions", "2026-12-12", "Problem list", "Seasonal allergic rhinitis."),
    ("R-204", "P-1002", "visits", "2026-12-12", "Outpatient visit", "Seasonal symptoms reviewed."),
    ("R-205", "P-1002", "notes", "2026-12-12", "Clinician note", "Patient reported seasonal nasal congestion."),
    ("R-301", "P-1003", "allergies", "2026-11-17", "Allergy review", "Allergy status not documented; verification required."),
    ("R-302", "P-1003", "conditions", "2026-11-17", "Problem list", "Hypothyroidism."),
    ("R-303", "P-1003", "medications", "2026-11-17", "Active medication list", "Levothyroxine. Dose not recorded in this demo."),
    ("R-304", "P-1003", "labs", "2026-12-04", "TSH", "3.1 mIU/L — recorded laboratory result."),
    ("R-305", "P-1003", "visits", "2026-12-05", "Routine review", "Follow-up visit recorded."),
    ("R-306", "P-1003", "notes", "2026-12-05", "Clinician note", "Patient asked about availability of previous thyroid laboratory results."),
    ("R-901", "P-9001", "notes", "2026-12-01", "Restricted chart", "This record is intentionally outside DR-01's assignment."),
]
