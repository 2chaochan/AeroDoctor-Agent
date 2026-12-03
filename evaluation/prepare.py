"""Prepare honest demo traces and one anonymous real NGAFID flight."""
import csv
import json
import math
import pickle

CHANNELS = ["volt1","volt2","amp1","amp2","FQtyL","FQtyR","E1 FFlow","E1 OilT","E1 OilP","E1 RPM",
            "E1 CHT1","E1 CHT2","E1 CHT3","E1 CHT4","E1 EGT1","E1 EGT2","E1 EGT3","E1 EGT4",
            "OAT","IAS","VSpd","NormAc","AltMSL"]
ACTIVE_CHANNELS = ["E1 OilT","E1 OilP","E1 RPM","OAT","IAS"]

def prepare_demo(root):
    out = root / "data/processed/sensors"
    out.mkdir(parents=True,exist_ok=True)
    records = {}
    for key, rise in [("SIM-OIL-BEFORE",45), ("SIM-OIL-AFTER",2), ("SIM-OIL-PERSIST",43)]:
        name = key + ".csv"
        with (out/name).open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=["timestep",*ACTIVE_CHANNELS]);w.writeheader()
            for t in range(180):
                w.writerow({"timestep":t,"E1 OilT":180+rise*t/179+math.sin(t/7),
                    "E1 OilP":65+math.sin(t/9),"E1 RPM":2400+8*math.sin(t/8),"OAT":20,"IAS":100})
        records[key]={"path":"data/processed/sensors/"+name,"simulated":True,
            "units":"demo_F_psi_rpm_C_knots","comparison_group":"synthetic-oil-v1",
            "channel_units":{"E1 OilT":"degF","E1 OilP":"psi","E1 RPM":"rpm","OAT":"degC","IAS":"knots"},
            "provenance":"Generated synthetic trace; not an NGAFID flight or aircraft maintenance result."}
    registry={"cases":{"SIM-OIL":{"before_ref":"SIM-OIL-BEFORE","simulated":True}},"records":records}
    p=root/"data/processed/case_registry.json"
    if p.exists():
        old=json.loads(p.read_text(encoding="utf-8"))
        registry["cases"].update({k:v for k,v in old["cases"].items() if not k.startswith("SIM-")})
        registry["records"].update({k:v for k,v in old["records"].items() if not k.startswith("SIM-")})
    p.write_text(json.dumps(registry,ensure_ascii=False,indent=2),encoding="utf-8")
    return registry

class ArrayOnlyUnpickler(pickle.Unpickler):
    def find_class(self,module,name):
        if (module,name) in {("numpy.core.multiarray","_reconstruct"),("numpy._core.multiarray","_reconstruct"),
                             ("numpy","ndarray"),("numpy","dtype")}:
            return super().find_class(module,name)
        raise pickle.UnpicklingError("Non-array pickle global denied")

def prepare_real(root, master_index=15242):
    # Only the fixed, locally downloaded dataset is accepted; no user-supplied pickle path.
    import numpy as np
    header=root/"data/raw/ngafid/2days/flight_header.csv"
    with header.open(encoding="utf-8",newline="") as f:
        row=next((r for r in csv.DictReader(f) if int(r["Master Index"])==master_index),None)
    if row is None: raise ValueError("Unknown Master Index")
    with (root/"data/raw/ngafid/2days/flight_data.pkl").open("rb") as f:
        data=ArrayOnlyUnpickler(f).load()
    flight=np.asarray(data[master_index],dtype=float)
    if flight.ndim!=2 or flight.shape[1]!=len(CHANNELS):raise ValueError("Unexpected sensor shape")
    out=root/"data/processed/sensors";out.mkdir(parents=True,exist_ok=True)
    key=f"NGAFID-{master_index}"
    with (out/(key+".csv")).open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(["timestep",*ACTIVE_CHANNELS])
        for i,values in enumerate(flight):
            w.writerow([i,*[float(values[CHANNELS.index(c)]) for c in ACTIVE_CHANNELS]])
    registry=prepare_demo(root)
    registry["cases"][key]={"before_ref":key,"simulated":False}
    registry["records"][key]={"path":"data/processed/sensors/"+key+".csv","simulated":False,
        "units":"dataset_native_unverified","comparison_group":None,
        "provenance":f"NGAFID 2days Master Index {master_index}; source array row order retained; labels withheld."}
    (root/"data/processed/case_registry.json").write_text(json.dumps(registry,indent=2),encoding="utf-8")
    # Evaluation-only metadata is never provided to the model.
    (root/"data/processed/evaluation_labels.json").write_text(json.dumps({key:row},indent=2),encoding="utf-8")
    return {"case_id":key,"samples":len(flight),"shape":list(flight.shape),"pairing":"unavailable"}
