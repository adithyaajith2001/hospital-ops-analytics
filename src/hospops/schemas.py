"""Expected raw schemas (Synthea CSV v3 export) and allowed code categories.

Raw files are read with every column as string; typing happens in the
validation stage so that a bad value is quarantined instead of silently
becoming null.
"""
from pyspark.sql.types import StringType, StructField, StructType

REQUIRED_COLUMNS = {
    "patients": ["Id", "BIRTHDATE", "DEATHDATE", "RACE", "ETHNICITY", "GENDER"],
    "encounters": ["Id", "START", "STOP", "PATIENT", "ORGANIZATION", "PAYER",
                   "ENCOUNTERCLASS", "CODE", "DESCRIPTION", "REASONCODE", "REASONDESCRIPTION"],
    "conditions": ["START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION"],
    "organizations": ["Id", "NAME", "CITY"],
    "payers": ["Id", "NAME"],
}

# Columns that are personal identifiers and are dropped at the validated layer.
PII_COLUMNS = ["SSN", "DRIVERS", "PASSPORT", "PREFIX", "FIRST", "MIDDLE", "LAST", "SUFFIX",
               "MAIDEN", "ADDRESS", "LAT", "LON", "ZIP", "FIPS", "BIRTHPLACE", "INCOME",
               "HEALTHCARE_EXPENSES", "HEALTHCARE_COVERAGE", "MARITAL", "CITY", "COUNTY"]

ENCOUNTER_CLASSES = {"ambulatory", "wellness", "outpatient", "urgentcare", "emergency",
                     "inpatient", "home", "virtual", "hospice", "snf"}
HOSPITAL_CLASSES = ["inpatient", "emergency"]
GENDERS = {"M", "F"}
MAX_PLAUSIBLE_LOS_DAYS = 365

# Chronic-condition flags used as point-in-time features (SNOMED description keywords).
CHRONIC_FLAGS = {
    "chf": "heart failure",
    "diabetes": "diabetes",
    "ckd": "chronic kidney disease",
    "copd": "chronic obstructive",
    "hypertension": "hypertension",
    "cancer": "malignant|carcinoma|neoplasm",
    "ihd": "ischemic heart disease|coronary",
    "substance": "drug abuse|alcohol|opioid",
}


def string_schema(cols):
    return StructType([StructField(c, StringType(), True) for c in cols])
