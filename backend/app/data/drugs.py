# National Essential Medicines subset (aligned with NLEM-style categories)
# affinity: outbreak/disease signals that spike demand for this drug.
DRUGS = [
    {"code": "PCM500",  "name": "Paracetamol 500mg",        "form": "tablet",    "unit": "tabs",   "base_daily_per_10k": 220, "affinity": ["ILI", "DENGUE"]},
    {"code": "AMX500",  "name": "Amoxicillin 500mg",        "form": "capsule",   "unit": "caps",   "base_daily_per_10k": 95,  "affinity": ["PNEUMONIA", "ILI"]},
    {"code": "AZI500",  "name": "Azithromycin 500mg",       "form": "tablet",    "unit": "tabs",   "base_daily_per_10k": 40,  "affinity": ["ILI", "TYPHOID"]},
    {"code": "ORS",     "name": "ORS Sachet",               "form": "sachet",    "unit": "packs",  "base_daily_per_10k": 130, "affinity": ["ADD"]},
    {"code": "ZN50",    "name": "Zinc dispersible 50mg",    "form": "tablet",    "unit": "tabs",   "base_daily_per_10k": 60,  "affinity": ["ADD"]},
    {"code": "MET500",  "name": "Metformin 500mg",          "form": "tablet",    "unit": "tabs",   "base_daily_per_10k": 110, "affinity": []},
    {"code": "AML5",    "name": "Amlodipine 5mg",           "form": "tablet",    "unit": "tabs",   "base_daily_per_10k": 120, "affinity": []},
    {"code": "INS",     "name": "Insulin (regular)",        "form": "injection", "unit": "vials",  "base_daily_per_10k": 6,   "affinity": []},
    {"code": "SAL",     "name": "Salbutamol inhaler",       "form": "inhaler",   "unit": "units",  "base_daily_per_10k": 9,   "affinity": ["PNEUMONIA"]},
    {"code": "IFA",     "name": "Iron + Folic Acid",        "form": "tablet",    "unit": "tabs",   "base_daily_per_10k": 150, "affinity": []},
    {"code": "ALB400",  "name": "Albendazole 400mg",        "form": "tablet",    "unit": "tabs",   "base_daily_per_10k": 45,  "affinity": []},
    {"code": "OXY",     "name": "Oxytocin injection",       "form": "injection", "unit": "amps",   "base_daily_per_10k": 12,  "affinity": []},
]
DRUG_BY_CODE = {d["code"]: d for d in DRUGS}

# outbreak archetypes: demand multipliers per drug code, footfall multiplier, typical duration
OUTBREAKS = {
    "ADD":       {"label": "Acute Diarrhoeal Disease outbreak", "drugs": {"ORS": 4.5, "ZN50": 4.0}, "footfall": 1.7, "days": (14, 30)},
    "ILI":       {"label": "Influenza-like Illness surge",      "drugs": {"PCM500": 3.0, "AZI500": 2.4, "AMX500": 1.8}, "footfall": 1.8, "days": (10, 24)},
    "DENGUE":    {"label": "Dengue cluster",                    "drugs": {"PCM500": 3.4, "IFA": 1.5}, "footfall": 1.6, "days": (16, 32)},
    "PNEUMONIA": {"label": "Respiratory infection cluster",     "drugs": {"AMX500": 3.2, "SAL": 3.5, "PCM500": 1.6}, "footfall": 1.5, "days": (12, 26)},
    "TYPHOID":   {"label": "Typhoid cluster",                   "drugs": {"AZI500": 3.6, "ORS": 1.6}, "footfall": 1.4, "days": (14, 28)},
}
