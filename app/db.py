"""Synthetic hospital database. Every chart read is separately authorized here."""
from contextlib import contextmanager
from datetime import datetime, timezone, date
from functools import lru_cache
from pathlib import Path
import sqlite3, secrets, time, json, hashlib
from pwdlib import PasswordHash
from .seed import PATIENTS, RECORDS

PASSWORD = PasswordHash.recommended()
DEMO_PASSWORD = "MedVoiceDemo!26"
ACCOUNTS = [
    ("DR-01","dr.sen","Dr. Sen","doctor"),
    ("DR-02","dr.priya","Dr. Priya","doctor"),
    ("REC-01","reception","Anjali","receptionist"),
    ("AUD-01","auditor","Audit reviewer","auditor"),
]
ASSIGNMENTS=[("DR-01","P-1001"),("DR-01","P-1002"),("DR-02","P-1003"),("DR-02","P-9001"),("DR-02","P-1004"),("DR-01","P-1005")]
EXTRA_PATIENTS=[("P-1004","Neha Kumar","1988-03-09","General practice","DR-02"),("P-1005","Arjun Shah","1969-08-23","Internal medicine","DR-01")]
EXTRA_RECORDS=[
    ("R-108","P-1001","labs","2026-09-18","HbA1c","7.8% — recorded laboratory result."),
    ("R-109","P-1001","labs","2026-09-18","Creatinine","0.91 mg/dL — recorded laboratory result."),
    ("R-307","P-1003","labs","2026-09-04","TSH","4.2 mIU/L — recorded laboratory result."),
    ("R-401","P-1004","allergies","2026-12-01","Allergy review","No known drug allergies documented at this encounter."),
    ("R-402","P-1004","visits","2026-12-01","Routine visit","Annual review recorded."),
    ("R-501","P-1005","allergies","2026-11-20","Allergy review","Allergy status not documented."),
    ("R-502","P-1005","notes","2026-11-20","Clinician note","Patient requested access to previous records."),
]
CATEGORIES=("allergies","medications","conditions","labs","visits","notes")
LABELS={"allergies":"Allergies","medications":"Medications","conditions":"Problem list","labs":"Laboratory records","visits":"Encounters","notes":"Clinical notes","demographics":"Patient identity","appointments":"Appointments","availability":"Doctor availability","registration":"Registration"}

@lru_cache(maxsize=8)
def seed_hash(username):
    # Separate salted hashes, cached only to avoid repeating expensive fixture setup.
    return PASSWORD.hash(DEMO_PASSWORD)

def utcnow(): return datetime.now(timezone.utc).isoformat()

class AccessDenied(Exception): pass
class BadRequest(Exception): pass

class DB:
    def __init__(self,path):
        self.path=Path(path).resolve()
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.conn() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,username TEXT UNIQUE,name TEXT,role TEXT,password_hash TEXT,active INTEGER DEFAULT 1);
            CREATE TABLE IF NOT EXISTS patients(id TEXT PRIMARY KEY,name TEXT,dob TEXT,department TEXT,UNIQUE(name,dob));
            CREATE TABLE IF NOT EXISTS assignments(doctor_id TEXT REFERENCES users(id),patient_id TEXT REFERENCES patients(id),PRIMARY KEY(doctor_id,patient_id));
            CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY,patient_id TEXT REFERENCES patients(id),category TEXT,date TEXT,title TEXT,value TEXT);
            CREATE TABLE IF NOT EXISTS slots(id TEXT PRIMARY KEY,doctor_id TEXT REFERENCES users(id),day TEXT,time TEXT,UNIQUE(doctor_id,day,time));
            CREATE TABLE IF NOT EXISTS appointments(id TEXT PRIMARY KEY,patient_id TEXT REFERENCES patients(id),slot_id TEXT REFERENCES slots(id),status TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS slot_booked ON appointments(slot_id) WHERE status='booked';
            CREATE TABLE IF NOT EXISTS sessions(jti TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),expires INTEGER,revoked INTEGER DEFAULT 0,patient_id TEXT,thread_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS audit(id TEXT PRIMARY KEY,ts TEXT,epoch REAL,actor TEXT,role TEXT,patient_id TEXT,request_id TEXT,operation TEXT,status TEXT,reason TEXT,tool TEXT,record_count INTEGER,latency_ms INTEGER,rate_key TEXT);
            CREATE INDEX IF NOT EXISTS audit_actor ON audit(actor,epoch DESC);
            CREATE INDEX IF NOT EXISTS audit_rate ON audit(rate_key,epoch DESC);
            CREATE TABLE IF NOT EXISTS idempotency(key TEXT PRIMARY KEY,actor TEXT,result TEXT);
            """)
            if not db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                db.executemany("INSERT INTO users(id,username,name,role,password_hash) VALUES(?,?,?,?,?)",[(uid,user,name,role,seed_hash(user)) for uid,user,name,role in ACCOUNTS])
                db.executemany("INSERT INTO patients(id,name,dob,department) VALUES(?,?,?,?)",[r[:4] for r in PATIENTS+EXTRA_PATIENTS])
                db.executemany("INSERT INTO assignments VALUES(?,?)",ASSIGNMENTS)
                db.executemany("INSERT INTO records VALUES(?,?,?,?,?,?)",RECORDS+EXTRA_RECORDS)
                slots=[(f"S-{num:03}",doctor,"2026-12-28",clock) for num,(doctor,clock) in enumerate([(d,t) for d in ("DR-01","DR-02") for t in ("09:00","09:30","10:00","10:30","11:00")],1)]
                db.executemany("INSERT INTO slots VALUES(?,?,?,?)",slots)
                db.execute("INSERT INTO appointments VALUES(?,?,?,?)",("AP-001","P-1001","S-001","booked"))
                db.commit()

    @contextmanager
    def conn(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try: yield db
        finally: db.close()

    def rows(self,sql,args=()):
        db=sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True,timeout=10)
        db.row_factory=sqlite3.Row
        try:return [dict(r) for r in db.execute(sql,args)]
        finally:db.close()
    def one(self,sql,args=()):
        rows=self.rows(sql,args)
        return rows[0] if rows else None

    def audit(self,actor=None,role=None,patient_id=None,request_id=None,operation="",status="",reason="",tool=None,record_count=0,latency_ms=0,rate_key=None,db=None):
        event=(secrets.token_hex(12),utcnow(),time.time(),actor,role,patient_id,request_id,operation,status,reason,tool,record_count,latency_ms,rate_key)
        sql="INSERT INTO audit VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
        if db is not None: db.execute(sql,event)
        else:
            with self.conn() as conn: conn.execute(sql,event);conn.commit()

    def login(self,username,password):
        username=username.casefold().strip()
        rk=hashlib.sha256(username.encode()).hexdigest()
        failures=self.one("SELECT COUNT(*) n FROM audit WHERE rate_key=? AND operation='login' AND status='denied' AND epoch>?",(rk,time.time()-300))["n"]
        if failures>=5:
            self.audit(operation="login",status="denied",reason="rate_limited",rate_key=rk)
            raise AccessDenied("Too many login attempts; wait five minutes.")
        user=self.one("SELECT * FROM users WHERE username=? AND active=1",(username,))
        # Verify against a real hash for unknown users too; no user-existence error.
        valid=PASSWORD.verify(password,user["password_hash"] if user else seed_hash("dummy"))
        if not user or not valid:
            self.audit(actor=user["id"] if user else None,role=user["role"] if user else None,operation="login",status="denied",reason="invalid_credentials",rate_key=rk)
            return None
        self.audit(actor=user["id"],role=user["role"],operation="login",status="allowed")
        return {k:user[k] for k in ("id","name","role","username")}

    def create_session(self,user_id,jti,expires):
        with self.conn() as d:
            d.execute("INSERT INTO sessions(jti,user_id,expires,thread_id) VALUES(?,?,?,?)",(jti,user_id,expires,secrets.token_hex(16)));d.commit()
        return self.session(jti)
    def session(self,jti):
        return self.one("""SELECT s.jti,s.user_id,s.expires,s.patient_id,s.thread_id,u.role,u.name,u.username
            FROM sessions s JOIN users u ON s.user_id=u.id WHERE s.jti=? AND s.revoked=0 AND s.expires>? AND u.active=1""",(jti,int(time.time())))
    def require_session(self,jti,user_id):
        s=self.session(jti)
        if not s or s["user_id"]!=user_id: raise AccessDenied("Session is no longer authorized.")
        return s
    def logout(self,s):
        with self.conn() as d:
            d.execute("UPDATE sessions SET revoked=1 WHERE jti=?",(s["jti"],))
            self.audit(s["user_id"],s["role"],operation="logout",status="allowed",db=d);d.commit()

    def scoped_patient(self,s,pid):
        if not pid or s["role"] not in ("doctor","receptionist"): return None
        if s["role"]=="doctor":
            return self.one("""SELECT p.* FROM patients p JOIN assignments a ON p.id=a.patient_id WHERE p.id=? AND a.doctor_id=?""",(pid,s["user_id"]))
        return self.one("SELECT * FROM patients WHERE id=?",(pid,))

    def roster(self,s,query=""):
        search="%"+query.strip()+"%"
        if s["role"]=="doctor":
            return self.rows("""SELECT p.* FROM patients p JOIN assignments a ON p.id=a.patient_id
                WHERE a.doctor_id=? AND (p.name LIKE ? OR p.id LIKE ?) ORDER BY p.name LIMIT 30""",(s["user_id"],search,search))
        if s["role"]=="receptionist":
            return self.rows("SELECT * FROM patients WHERE name LIKE ? OR id LIKE ? ORDER BY name LIMIT 30",(search,search))
        return []

    def select(self,s,pid,rotate=True):
        s=self.require_session(s["jti"],s["user_id"])
        p=self.scoped_patient(s,pid)
        if not p: raise AccessDenied("Patient is outside your access scope.")
        with self.conn() as d:
            d.execute("UPDATE sessions SET patient_id=?,thread_id=? WHERE jti=?",(pid,secrets.token_hex(16) if rotate else s["thread_id"],s["jti"]))
            self.audit(s["user_id"],s["role"],pid,operation="chart_confirmed",status="allowed",db=d);d.commit()
        return p
    def reset(self,s,clear=False):
        with self.conn() as d:
            d.execute("UPDATE sessions SET thread_id=?,patient_id=? WHERE jti=?",(secrets.token_hex(16),None if clear else s["patient_id"],s["jti"]));d.commit()

    def clinical(self,s,cats,test=None,scope="latest"):
        # Independent check at the tool/database boundary, not merely a model prompt.
        s=self.require_session(s["jti"],s["user_id"])
        pid=s["patient_id"]
        if s["role"]!="doctor" or not self.scoped_patient(s,pid): raise AccessDenied("Clinical tool requires an assigned, confirmed patient.")
        if not cats or any(c not in CATEGORIES for c in cats): raise BadRequest("Unsupported record category.")
        marks=",".join("?" for _ in cats)
        rows=self.rows(f"""SELECT r.id,r.category,r.date,r.title,r.value FROM records r JOIN assignments a
                 ON r.patient_id=a.patient_id WHERE a.doctor_id=? AND r.patient_id=? AND r.category IN ({marks})
                 ORDER BY r.date DESC,r.id""",(s["user_id"],pid,*cats))
        if cats==["labs"]:
            if test and test!="all":
                rows=[r for r in rows if test.casefold() in r["title"].casefold()]
            if scope!="all":
                by={}
                for r in rows: by.setdefault(r["title"],[]).append(r)
                idx=1 if scope=="previous" else 0
                rows=[items[idx] for items in by.values() if len(items)>idx]
        return rows

    def appointments(self,s):
        s=self.require_session(s["jti"],s["user_id"])
        if not self.scoped_patient(s,s["patient_id"]): raise AccessDenied("Confirm an authorized patient first.")
        sql="""SELECT a.id,a.status,t.day,t.time,u.name AS doctor FROM appointments a JOIN slots t ON a.slot_id=t.id
               JOIN users u ON t.doctor_id=u.id WHERE a.patient_id=?"""
        args=[s["patient_id"]]
        if s["role"]=="doctor":sql+=" AND t.doctor_id=?";args.append(s["user_id"])
        return self.rows(sql+" ORDER BY t.day,t.time",args)
    def availability(self,s,doctor=None):
        s=self.require_session(s["jti"],s["user_id"])
        if s["role"] not in ("doctor","receptionist"):raise AccessDenied("Availability is not permitted.")
        return self.rows("""SELECT t.id,t.day,t.time,u.name AS doctor FROM slots t JOIN users u ON t.doctor_id=u.id
            WHERE NOT EXISTS(SELECT 1 FROM appointments a WHERE a.slot_id=t.id AND a.status='booked')
            AND (? IS NULL OR u.name LIKE ? OR u.id=?) ORDER BY t.day,t.time,u.name LIMIT 30""",(doctor,"%"+(doctor or "")+"%",doctor))

    def write(self,s,action,args,key,request_id):
        s=self.require_session(s["jti"],s["user_id"])
        if s["role"]!="receptionist":raise AccessDenied("Only receptionists may perform administrative writes.")
        with self.conn() as d:
            d.execute("BEGIN IMMEDIATE")
            prior=d.execute("SELECT result FROM idempotency WHERE key=? AND actor=?",(key,s["user_id"])).fetchone()
            if prior:return json.loads(prior["result"])
            pid=s["patient_id"]
            if action=="register_patient":
                name=args["name"].strip();dob=args["dob"];dept=args["department"]
                if len(name)<2:raise BadRequest("Enter a valid synthetic patient name.")
                try:date.fromisoformat(dob)
                except ValueError:raise BadRequest("Date of birth must be YYYY-MM-DD.")
                if date.fromisoformat(dob)>date.today():raise BadRequest("Date of birth cannot be in the future.")
                duplicate=d.execute("SELECT id FROM patients WHERE lower(name)=lower(?) AND dob=?",(name,dob)).fetchone()
                if duplicate:raise BadRequest("A patient with those identifiers already exists.")
                pid="P-"+secrets.token_hex(4).upper()
                d.execute("INSERT INTO patients VALUES(?,?,?,?)",(pid,name,dob,dept))
                result={"id":pid,"status":"registered","name":name,"dob":dob,"department":dept}
            else:
                if not self.scoped_patient(s,pid):raise AccessDenied("Confirm an authorized patient before changing appointments.")
                if action in ("book_appointment","reschedule_appointment"):
                    slot=d.execute("SELECT * FROM slots WHERE id=?",(args["slot_id"],)).fetchone()
                    if not slot: raise BadRequest("Slot not found.")
                    booked=d.execute("SELECT 1 FROM appointments WHERE slot_id=? AND status='booked'",(args["slot_id"],)).fetchone()
                    if booked:raise BadRequest("This time slot is no longer available.")
                if action=="book_appointment":
                    aid="AP-"+secrets.token_hex(4).upper();d.execute("INSERT INTO appointments VALUES(?,?,?,'booked')",(aid,pid,args["slot_id"]))
                    result={"id":aid,"status":"booked","slot_id":args["slot_id"]}
                elif action in ("reschedule_appointment","cancel_appointment"):
                    aid=args["appointment_id"]
                    old=d.execute("SELECT * FROM appointments WHERE id=? AND patient_id=? AND status='booked'",(aid,pid)).fetchone()
                    if not old:raise BadRequest("No matching booked appointment for this patient.")
                    if action=="reschedule_appointment":
                        d.execute("UPDATE appointments SET slot_id=? WHERE id=?",(args["slot_id"],aid))
                        result={"id":aid,"status":"rescheduled","slot_id":args["slot_id"]}
                    else:
                        d.execute("UPDATE appointments SET status='cancelled' WHERE id=?",(aid,));result={"id":aid,"status":"cancelled"}
                else:raise BadRequest("Unsupported operation.")
            d.execute("INSERT INTO idempotency VALUES(?,?,?)",(key,s["user_id"],json.dumps(result)))
            self.audit(s["user_id"],s["role"],pid,request_id,"administrative_write","allowed","confirmed",action,db=d)
            d.commit()
            return result

    def audit_rows(self,s):
        s=self.require_session(s["jti"],s["user_id"])
        fields="id,ts,actor,role,patient_id,request_id,operation,status,reason,tool,record_count,latency_ms"
        if s["role"]=="auditor":return self.rows(f"SELECT {fields} FROM audit ORDER BY epoch DESC LIMIT 200")
        return self.rows(f"SELECT {fields} FROM audit WHERE actor=? ORDER BY epoch DESC LIMIT 100",(s["user_id"],))
