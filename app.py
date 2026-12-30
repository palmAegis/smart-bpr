import csv, os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for

app = Flask(__name__)
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ncr_logs.csv")
MATERIALS = ["Mono-Material Laminate", "PIR/PCR Recycled Resin", "Stretch Film (4.5-9 um)"]
FIELDS = ["id", "time", "batch", "machine", "material", "defect_score", "thickness_dev",
          "melt_temp", "mass_kg", "status", "action", "disposition"]
SET_TEMP = 250  # assumed setting in the report

def classify(score, thick, temp):
    """Rules from Section 6.2 of the report."""
    if score >= 0.70 or abs(thick) > 8:
        return "AUTO-FLAGGED", "NCR created, roll held, maintenance requested (simulated)"
    if score >= 0.40 or abs(thick) > 5 or abs(temp - SET_TEMP) > 10:
        return "WARNING", "Drift alert, adjust process settings"
    return "PASSED", "Logged as accepted"

def read_log():
    if not os.path.exists(LOG):
        return []
    with open(LOG, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames == FIELDS:
            return list(reader)
    # A log from another version has different columns: keep it as a backup.
    os.replace(LOG, LOG.replace(".csv", f"_old_{datetime.now():%Y%m%d%H%M%S%f}.csv"))
    return []

def write_log(rows):
    with open(LOG, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

def clean(text):
    """Stop spreadsheet formulas from being written into the CSV."""
    return text.strip().lstrip("=+-@")

def page(view="home", error=None, result=None, code=200):
    rows = read_log()
    counts = {s: sum(r["status"] == s for r in rows) for s in ("PASSED", "WARNING", "AUTO-FLAGGED")}
    held = sum(float(r["mass_kg"]) for r in rows if r["disposition"] in ("Pending", "Recovery", "Disposal"))
    return render_template("index.html", view=view, rows=rows[::-1], counts=counts, held=held,
                           materials=MATERIALS, error=error, result=result), code

@app.get("/")
def index():
    wanted = request.args.get("id")
    return page(result=next((r for r in read_log() if r["id"] == wanted), None))

@app.get("/log")
def log():
    return page(view="log")

@app.post("/inspect")
def inspect():
    f = request.form
    try:
        score, thick = float(f["defect_score"]), float(f["thickness_dev"])
        temp, mass = float(f["melt_temp"]), float(f["mass_kg"])
        batch, machine, material = clean(f["batch"]), clean(f["machine"]), f["material"]
        if not (0 <= score <= 1 and -100 <= thick <= 100 and 0 < temp < 500 and 0 < mass < 100000
                and batch and machine and material in MATERIALS):
            raise ValueError
    except (KeyError, ValueError):
        return page(error="Check the values. Defect score must be 0 to 1 and mass above 0.", code=400)
    rows = read_log()
    status, action = classify(score, thick, temp)
    rec = dict(id=f"QC-{len(rows) + 1:04d}", time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
               batch=batch, machine=machine, material=material, defect_score=score,
               thickness_dev=thick, melt_temp=temp, mass_kg=mass, status=status, action=action,
               disposition="Pending" if status == "AUTO-FLAGGED" else "-")
    write_log(rows + [rec])
    return redirect(url_for("index", id=rec["id"]))

@app.post("/dispose/<rec_id>")
def dispose(rec_id):
    """Knowledge Worker decision on a flagged roll."""
    choice = request.form.get("choice")
    rows = read_log()
    if choice in ("Recovery", "Disposal", "False alarm"):
        for r in rows:
            if r["id"] == rec_id and r["disposition"] == "Pending":
                r["disposition"] = choice
        write_log(rows)
    return redirect(url_for("log"))

if __name__ == "__main__":
    app.run(debug=False)
