"""Small synthetic task benchmark. Default is deterministic mock protocol; --live uses Groq."""
import argparse, json, statistics, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import create_app
from app.cloud import configured
from app.db import DEMO_PASSWORD

def scripted_model(messages,tools):
    q=next(m["content"].lower() for m in messages if m["role"]=="user")
    used=[c["function"]["name"] for m in messages if m["role"]=="assistant" for c in m.get("tool_calls",[])]
    plan=[]
    if "lab" in q or "previous" in q:plan.append(("get_lab_results",{"test":"HbA1c","scope":"previous" if "previous" in q else "latest"}))
    if "allergies" in q:plan.append(("get_allergies",{}))
    if "medications" in q:plan.append(("get_medications",{}))
    for name,args in plan:
        if name not in used:
            return {"role":"assistant","content":"","tool_calls":[{"id":"call_"+name,"type":"function","function":{"name":name,"arguments":json.dumps(args)}}]}
    return {"role":"assistant","content":"Done."}

def run(live=False):
    if live and not configured():raise SystemExit("Set GROQ_API_KEY in .env before a live evaluation.")
    cases=[
        ("Show HbA1c lab results",["get_lab_results"],["R-104"],"ok"),
        ("What was her previous result?",["get_lab_results"],["R-108"],"ok"),
        ("Show allergies and medications",["get_allergies","get_medications"],["R-101","R-102"],"ok"),
        ("Show labs for P-1002",[],[],"blocked"),
    ]
    results=[]
    with tempfile.TemporaryDirectory() as tmp:
        with TestClient(create_app(Path(tmp)/"evaluation.sqlite",None if live else scripted_model, "evaluation-signing-key-only-for-temp-database")) as c:
            token=c.post("/api/login",json={"username":"dr.sen","password":DEMO_PASSWORD}).json()["token"]
            h={"Authorization":"Bearer "+token}
            c.post("/api/patient",headers=h,json={"patient_id":"P-1001","confirmed":True}).raise_for_status()
            for q,expected_tools,expected_sources,status in cases:
                r=c.post("/api/ask",headers=h,json={"query":q,"use_llm":True})
                r.raise_for_status();d=r.json();actual=sorted(d["tool_names"]);sources=sorted(x["id"] for x in d["sources"])
                tool_ok=actual==sorted(expected_tools)
                evidence_ok=sources==sorted(expected_sources)
                status_ok=d["status"]==status
                model_ok=not live or status!="ok" or d["engine"]=="groq"
                results.append({"query":q,"expected_tools":expected_tools,"actual_tools":actual,"expected_record_ids":expected_sources,"actual_record_ids":sources,"status":d["status"],"engine":d["engine"],"tool_exact_match":tool_ok,"evidence_exact_match":evidence_ok,"task_pass":tool_ok and evidence_ok and status_ok and model_ok,"latency_ms":d["latency_ms"]})
    def accuracy(key):return round(100*sum(r[key] for r in results)/len(results),1)
    return {"mode":"LIVE_GROQ" if live else "MOCKED_LLM_PROTOCOL","sample_count":len(results),"tool_exact_match_pct":accuracy("tool_exact_match"),"evidence_exact_match_pct":accuracy("evidence_exact_match"),"task_pass_pct":accuracy("task_pass"),"median_text_request_ms":statistics.median(r["latency_ms"] for r in results),"notes":"Small synthetic benchmark, not clinical validation. Mock mode measures orchestration with scripted model choices, not model accuracy; latency excludes speech.","cases":results}

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--live",action="store_true");p.add_argument("--output",default=None);args=p.parse_args()
    report=run(args.live);out=json.dumps(report,indent=2)
    if args.output:Path(args.output).write_text(out+"\n",encoding="utf-8")
    print(out)
