"""Draw docs/img/architecture.png (system architecture and data flow)."""
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

fig, ax = plt.subplots(figsize=(14, 7.2), dpi=160)
ax.set_xlim(0, 14); ax.set_ylim(0, 7.2); ax.axis("off")
C = {"src": "#e8eef7", "spark": "#fff1e0", "store": "#eaf5ea", "ml": "#f1eafa", "ui": "#e6f4f9", "ops": "#f3f3f3"}

def box(x, y, w, h, title, body, color):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", fc=color, ec="#555", lw=1))
    ax.text(x + 0.12, y + h - 0.28, title, fontsize=10.5, fontweight="bold", va="top")
    ax.text(x + 0.12, y + h - 0.62, body, fontsize=8.4, va="top", linespacing=1.35)

def arrow(x1, y1, x2, y2, label=""):
    ax.annotate("", (x2, y2), (x1, y1), arrowprops=dict(arrowstyle="-|>", lw=1.3, color="#333"))
    if label:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.1, label, fontsize=7.5, ha="center", color="#333")

box(0.2, 4.3, 2.4, 2.5, "1 Source (SIMULATED)", "Synthea v3 generator\n13,708 synthetic patients\nMassachusetts, seed 2548\n5 CSV files, 340 MB\n+60 injected fault rows", C["src"])
box(3.1, 4.3, 2.7, 2.5, "2 Ingest + Validate", "PySpark, all-string read\nschema check (fail fast)\ntype casts, 7 DQ rules\nde-duplicate, quarantine\nPII drop, salted SHA-256 IDs", C["spark"])
box(6.3, 4.3, 3.0, 2.5, "3 Curate (Spark)", "spell stitching (window fns)\npoint-in-time features\nnon-equi condition join\nbroadcast dim joins\nmidnight census (explode)\nSpark SQL KPIs", C["spark"])
box(9.8, 4.3, 3.9, 2.5, "4 Storage layers (Parquet)", "raw/        CSV untouched + SHA-256 manifest\nvalidated/  partitioned by encounter_class\nquarantine/ rejected rows + reason\ncurated/    stays (by admit_year),\n            daily_census (by year), KPIs,\n            predictions, forecast", C["store"])
box(0.2, 0.9, 3.0, 2.8, "5 Analytics + ML", "Spark MLlib logistic regression\nscikit-learn gradient boosting\nbaselines: service-line rate,\nseasonal-naive forecast\ntime split + 30-day gaps\ncalibration, subgroups", C["ml"])
box(3.7, 0.9, 2.9, 2.8, "6 Simulated stream", "replay thread writes CSV\nmicro-batches (atomic rename)\nStructured Streaming\n1-day windows + watermark\nforeachBatch -> Parquet\nlatency logged", C["spark"])
box(7.1, 0.9, 3.2, 2.8, "7 Streamlit app", "Bed Manager persona\n7 tabs, filters, drill-down\nworklist + review status\nwhat-if discharge delay\nOBSERVED / ESTIMATE /\nPREDICTION / SIMULATED tags", C["ui"])
box(10.8, 0.9, 2.9, 2.8, "8 Ops + Quality", "run_all.py orchestration\nlogs + run manifest JSON\npytest: unit, DQ, ML,\nend-to-end integration\nHive / Pig / MapReduce /\nHDFS equivalents", C["ops"])
arrow(2.6, 5.55, 3.1, 5.55, "CSV")
arrow(5.8, 5.55, 6.3, 5.55, "Parquet")
arrow(9.3, 5.55, 9.8, 5.55)
arrow(11.0, 4.3, 1.9, 3.7, "curated stays")
arrow(11.4, 4.3, 5.2, 3.7, "events")
arrow(3.2, 2.3, 3.7, 2.3)
arrow(6.6, 2.3, 7.1, 2.3)
arrow(12.0, 4.3, 9.6, 3.7, "read-only")
arrow(10.3, 2.3, 10.8, 2.3)
ax.text(7, 7.05, "Hospital Operations Analytics: architecture and data flow (laptop, local mode)", ha="center",
        fontsize=13, fontweight="bold")
ax.text(7, 0.35, "Everything runs locally: Spark local[*], Python 3, no cloud, no paid APIs. On a cluster the same code runs "
        "on YARN with data in HDFS (syllabus_extras/hdfs).", ha="center", fontsize=8.5, style="italic")
plt.savefig("docs/img/architecture.png", bbox_inches="tight")
print("ok")
