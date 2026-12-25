"""Local synthetic demo. JWTs authenticate; each operation authorizes independently."""
import os, sqlite3, time, threading
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4
from typing import Annotated
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Depends, Header, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from .db import DB, AccessDenied, BadRequest
from .auth import Auth
from .agent import make_graph
from .cloud import configured, groq_model, transcribe

ROOT=Path(__file__).resolve().parent
STATIC=ROOT/"static"
load_dotenv(ROOT.parent/".env",override=False)

class Login(BaseModel):
    username:str=Field(min_length=1,max_length=64)
    password:str=Field(min_length=1,max_length=128)

class Selection(BaseModel):
    patient_id:str=Field(min_length=1,max_length=25)
    confirmed:bool

class Ask(BaseModel):
    query:str=Field(min_length=1,max_length=500)
    use_llm:bool=True

class Resume(BaseModel):
    approved:bool
    patient_id:str|None=None

def create_app(db_path=None,model_fn=None,secret=None):
    db=DB(db_path or ROOT.parent/"data"/"hospital.sqlite")
    auth=Auth(db,secret)
    checkpoints=sqlite3.connect(db.path.with_name(db.path.stem+"_checkpoints.sqlite"),check_same_thread=False,timeout=10)
    saver=SqliteSaver(checkpoints)
    graph=make_graph(db,saver,model_fn)
    # Single-process demo: serialize graph state/selection changes; no cross-session races.
    lock=threading.RLock()
    @asynccontextmanager
    async def lifespan(_app):
        yield
        checkpoints.close()
    api=FastAPI(lifespan=lifespan,title="MedVoice V2 | Role-aware hospital voice agent",version="2.0.0",description="Synthetic records only; localhost demonstration.")
    api.state.db=db
    api.state.graph=graph
    api.state.auth=auth
    api.mount("/static",StaticFiles(directory=STATIC),name="static")

    @api.middleware("http")
    async def headers(request,call_next):
        r=await call_next(request);r.headers["Cache-Control"]="no-store";r.headers["X-Content-Type-Options"]="nosniff";r.headers["X-Frame-Options"]="DENY";r.headers["Referrer-Policy"]="no-referrer";return r
    def get_session(authorization:Annotated[str|None,Header()]=None):
        try:
            if not authorization or not authorization.startswith("Bearer "):raise AccessDenied("Login required.")
            return auth.verify(authorization[7:])
        except AccessDenied as e:
            db.audit(operation="api_auth",status="denied",reason="invalid_or_missing_token")
            raise HTTPException(401,str(e))
    def public(s):
        return {"id":s["user_id"],"name":s["name"],"role":s["role"],"username":s["username"],"patient":db.scoped_patient(s,s["patient_id"])}
    def current(s):
        try:return db.require_session(s["jti"],s["user_id"])
        except AccessDenied as e:raise HTTPException(401,str(e))
    def cfg(s):return {"configurable":{"thread_id":s["thread_id"]},"recursion_limit":32}
    def ensure_staff(s):
        if s["role"]=="auditor":
            db.audit(s["user_id"],s["role"],operation="agent_access",status="denied",reason="audit_only_role")
            raise HTTPException(403,"Auditor has metadata access only.")
    def pending(s):
        snap=graph.get_state(cfg(s))
        return bool(snap.interrupts)
    def reply(result,s,start):
        a=current(s);patient=db.scoped_patient(a,a["patient_id"])
        interrupts=result.get("__interrupt__",())
        pause=interrupts[0].value if interrupts else None
        if pause:
            db.audit(a["user_id"],a["role"],a["patient_id"],result.get("request_id"),"human_confirmation","pending",pause.get("kind","unknown"))
        return {k:result.get(k,default) for k,default in [("request_id",""),("answer",""),("sections",[]),("sources",[]),("trace",[]),("engine","not invoked"),("tool_names",[])]}|{"status":"pending" if pause else result.get("status","ok"),"pending":pause,"patient":patient,"latency_ms":round((time.perf_counter()-start)*1000)}

    @api.get("/",include_in_schema=False)
    def index():return FileResponse(STATIC/"index.html")
    @api.get("/api/health")
    def health():return {"status":"ok","cloud_configured":configured(),"model":groq_model(),"version":"2.0.0"}
    @api.post("/api/login")
    def login(body:Login):
        try:u=db.login(body.username,body.password)
        except AccessDenied as e:raise HTTPException(429,str(e))
        if not u:raise HTTPException(401,"Invalid username or password.")
        return {"token":auth.issue(u["id"]),"user":u}
    @api.get("/api/me")
    def me(s=Depends(get_session)):return public(s)
    @api.post("/api/logout")
    def logout(s=Depends(get_session)):
        with lock:db.logout(current(s))
        return {"ok":True}
    @api.get("/api/patients")
    def patients(s=Depends(get_session)):return db.roster(current(s))
    @api.post("/api/patient")
    def select(body:Selection,s=Depends(get_session)):
        with lock:
            s=current(s);ensure_staff(s)
            if not body.confirmed:raise HTTPException(400,"Explicit confirmation is required.")
            try:return db.select(s,body.patient_id)
            except AccessDenied as e:
                db.audit(s["user_id"],s["role"],body.patient_id,operation="chart_confirmed",status="denied",reason="assignment_denied")
                raise HTTPException(403,str(e))
    @api.delete("/api/patient")
    def clear(s=Depends(get_session)):
        with lock:db.reset(current(s),clear=True)
        return {"ok":True}
    @api.post("/api/conversation/reset")
    def reset(s=Depends(get_session)):
        with lock:db.reset(current(s))
        return {"ok":True}
    @api.post("/api/ask")
    def ask(body:Ask,s=Depends(get_session)):
        with lock:
            s=current(s);ensure_staff(s)
            if pending(s):raise HTTPException(409,"Resolve the pending confirmation or clear the conversation first.")
            if not body.query.strip():raise HTTPException(400,"Ask a non-empty question.")
            recent=db.one("SELECT COUNT(*) n FROM audit WHERE actor=? AND operation='request_started' AND epoch>?",(s["user_id"],time.time()-60))["n"]
            if recent>=12:raise HTTPException(429,"Too many requests; wait a minute.")
            db.audit(s["user_id"],s["role"],s["patient_id"],operation="request_started",status="allowed")
            request_id=uuid4().hex
            start=time.perf_counter()
            try:
                r=graph.invoke({"query":body.query.strip(),"user_id":s["user_id"],"jti":s["jti"],"request_id":request_id,"use_llm":body.use_llm,
                   "messages":[{"role":"user","content":body.query.strip()}],"turn_count":0,"trace":[],"status":"ok","answer":"","sections":[],"sources":[],"tool_names":[],"engine":"groq" if body.use_llm else "rules"},cfg(s))
                return reply(r,s,start)
            except AccessDenied as e:raise HTTPException(403,str(e))
            except Exception:
                db.audit(s["user_id"],s["role"],s["patient_id"],request_id,"agent_request","error","internal_error")
                raise HTTPException(503,"The agent could not complete the request. Clear conversation and retry.")
    @api.post("/api/resume")
    def resume(body:Resume,s=Depends(get_session)):
        with lock:
            s=current(s);ensure_staff(s)
            if not pending(s):raise HTTPException(409,"No pending confirmation in this session.")
            start=time.perf_counter()
            db.audit(s["user_id"],s["role"],s["patient_id"],operation="human_confirmation",status="approved" if body.approved else "cancelled")
            try:
                r=graph.invoke(Command(resume=body.model_dump()),cfg(s))
                return reply(r,s,start)
            except Exception:
                db.audit(s["user_id"],s["role"],s["patient_id"],operation="agent_resume",status="error",reason="internal_error")
                raise HTTPException(503,"Resume failed. Clear conversation and retry.")
    @api.get("/api/audit")
    def audit(s=Depends(get_session)):return db.audit_rows(current(s))
    @api.post("/api/transcribe")
    def speech(audio:UploadFile=File(...),s=Depends(get_session)):
        s=current(s);ensure_staff(s)
        mimes={"audio/webm":".webm","audio/ogg":".ogg","audio/wav":".wav","audio/x-wav":".wav","audio/mp4":".m4a","audio/mpeg":".mp3"}
        suffix=mimes.get((audio.content_type or "").split(";")[0])
        if not suffix:raise HTTPException(415,"Unsupported audio type.")
        data=audio.file.read(12*1024*1024+1)
        if not data or len(data)>12*1024*1024:raise HTTPException(413,"Empty audio or over 12 MB.")
        try:text=transcribe(data,suffix)
        except httpx.HTTPStatusError as e:
            db.audit(s["user_id"],s["role"],operation="transcription",status="error",reason="provider_error")
            raise HTTPException(429 if e.response.status_code==429 else 503,"Groq transcription unavailable or quota reached. Type your question.")
        except Exception:raise HTTPException(503,"Check Groq key and internet connection, or type your question.")
        if not text:raise HTTPException(422,"No clear speech detected.")
        db.audit(s["user_id"],s["role"],operation="transcription",status="allowed")
        return {"transcript":text}
    return api

app=create_app()
