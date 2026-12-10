import asyncio, base64, json, os, secrets, sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

from .agents import AGENTS

DB = os.getenv("DATABASE_PATH", "/data/ia_factory.sqlite3")
ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
MAX_CALLS = max(1, min(int(os.getenv("MAX_CYCLE_CALLS", "12")), 30))
MAX_TOKENS = max(100, min(int(os.getenv("MAX_OUTPUT_TOKENS", "700")), 1500))
security = HTTPBasic()
app = FastAPI(title="IA Factory API", version="0.1.0")
state = {"status": "stopped", "cycle": 0, "task": None}
clients: set[WebSocket] = set()

def now():
    return datetime.now(timezone.utc).isoformat()

def db():
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS agents(id TEXT PRIMARY KEY, name TEXT, role TEXT, mission TEXT, status TEXT DEFAULT 'idle', last_output TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, agent_id TEXT, category TEXT, message TEXT, severity TEXT DEFAULT 'info');
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS meetings(id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, ended_at TEXT, subject TEXT, summary TEXT, audit TEXT, status TEXT);
        CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, description TEXT, status TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, title TEXT, owner TEXT, status TEXT DEFAULT 'todo');
        CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT, content TEXT, created_at TEXT);
        """)
        for a in AGENTS:
            c.execute("INSERT OR IGNORE INTO agents(id,name,role,mission) VALUES(?,?,?,?)",(a["id"],a["name"],a["role"],a["mission"]))

def auth(credentials: HTTPBasicCredentials = Depends(security)):
    user_ok = secrets.compare_digest(credentials.username, ADMIN_USER)
    pass_ok = bool(ADMIN_PASSWORD) and secrets.compare_digest(credentials.password, ADMIN_PASSWORD)
    if not (user_ok and pass_ok):
        raise HTTPException(status_code=401, detail="Identifiants invalides", headers={"WWW-Authenticate":"Basic"})
    return credentials.username

def emit(message, agent_id="system", category="system", severity="info"):
    with db() as c:
        c.execute("INSERT INTO events(created_at,agent_id,category,message,severity) VALUES(?,?,?,?,?)",(now(),agent_id,category,message,severity))
    payload = {"created_at":now(),"agent_id":agent_id,"category":category,"message":message,"severity":severity}
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(broadcast(payload))
    except RuntimeError:
        pass

async def broadcast(payload):
    dead=[]
    for ws in list(clients):
        try: await ws.send_json(payload)
        except Exception: dead.append(ws)
    for ws in dead: clients.discard(ws)

def fernet():
    key=os.getenv("APP_ENCRYPTION_KEY","")
    try: return Fernet(key.encode())
    except Exception: raise HTTPException(500, "APP_ENCRYPTION_KEY invalide; génère une clé Fernet.")

def get_api_key():
    with db() as c:
        row=c.execute("SELECT value FROM settings WHERE key='openrouter_key'").fetchone()
    if not row: return ""
    try: return fernet().decrypt(row["value"].encode()).decode()
    except (InvalidToken, Exception): return ""

class KeyInput(BaseModel):
    api_key: str = Field(min_length=10, max_length=300)

class GoalInput(BaseModel):
    amount: float = Field(ge=0, le=100000)
    period_days: int = Field(default=14, ge=1, le=365)

async def ask_model(system_prompt: str, user_prompt: str):
    key=get_api_key()
    if not key: raise RuntimeError("Clé OpenRouter non configurée.")
    async with httpx.AsyncClient(timeout=75) as client:
        response=await client.post("https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization":f"Bearer {key}","Content-Type":"application/json","HTTP-Referer":"http://localhost:8080","X-Title":"IA Factory"},
            json={"model":MODEL,"temperature":0.4,"max_tokens":MAX_TOKENS,"messages":[{"role":"system","content":system_prompt},{"role":"user","content":user_prompt}]})
        response.raise_for_status()
        data=response.json()
        return data["choices"][0]["message"]["content"]

async def run_cycle():
    started=now()
    state["status"]="running"
    emit("Contrôles terminés. Démarrage du cycle stratégique.")
    meeting_id=None
    with db() as c:
        cur=c.execute("INSERT INTO meetings(started_at,subject,status) VALUES(?,?,?)",(started,"Recherche d'opportunités et plan stratégique","running"))
        meeting_id=cur.lastrowid
    try:
        key=get_api_key()
        if not key:
            emit("Cycle suspendu : configure d'abord la clé OpenRouter dans Paramètres.","system","warning","warning")
            with db() as c: c.execute("UPDATE meetings SET ended_at=?,status=? WHERE id=?",(now(),"blocked",meeting_id))
            state["status"]="stopped"; return
        context=[]
        for agent in AGENTS[:MAX_CALLS]:
            if state["status"] in ("paused","stopping"): break
            with db() as c: c.execute("UPDATE agents SET status='working' WHERE id=?",(agent["id"],))
            emit(f"{agent['name']} commence son analyse : {agent['role']}.",agent["id"],"agent")
            try:
                output=await ask_model(
                    f"Tu es {agent['name']}, {agent['role']} de IA Factory. Mission: {agent['mission']} Réponds en français, de façon concise, factuelle et utile. Signale les hypothèses et n'invente aucune source ni donnée. Ne réalise aucune action externe.",
                    "Objectif: identifier une opportunité de produit numérique réalisable à faible coût et proposer la prochaine étape. Contexte des collègues:\n"+"\n".join(context[-5:])+"\nFournis: constat, proposition, preuves nécessaires, risques, action concrète.")
                context.append(f"{agent['role']}: {output}")
                with db() as c:
                    c.execute("UPDATE agents SET status='idle',last_output=? WHERE id=?",(output,agent["id"]))
                    c.execute("INSERT INTO memories(agent_id,content,created_at) VALUES(?,?,?)",(agent["id"],output,now()))
                emit(output[:700],agent["id"],"analysis")
            except Exception as e:
                with db() as c: c.execute("UPDATE agents SET status='error' WHERE id=?",(agent["id"],))
                emit(f"Erreur agent: {str(e)[:220]}",agent["id"],"error","error")
        if state["status"] not in ("paused","stopping"):
            try:
                summary=await ask_model("Tu es le CEO de IA Factory. Synthétise les analyses en français. Ne présente jamais un revenu hypothétique comme réel. N'invente pas de sources. Liste les incertitudes et propose un seul projet prioritaire ainsi que 3 prochaines tâches.",
                    "Analyses de l'équipe:\n"+"\n\n".join(context))
                audit=await ask_model("Tu es le responsable QA indépendant. Audite objectivement cette réunion. Note sur 10 justifiée. Signale preuves manquantes, contradictions, risques et actions sans responsable.",
                    "Compte rendu CEO:\n"+summary+"\n\nAnalyses:\n"+"\n".join(context))
            except Exception as e:
                summary="Synthèse indisponible: "+str(e)[:200]; audit="Audit non réalisé: service IA indisponible."
        else:
            summary="Cycle mis en pause par le propriétaire."; audit="Audit partiel : réunion interrompue."
        with db() as c:
            c.execute("UPDATE meetings SET ended_at=?,summary=?,audit=?,status=? WHERE id=?",(now(),summary,audit,"completed" if state["status"]!="paused" else "paused",meeting_id))
        emit("Réunion terminée. Compte rendu et audit enregistrés.","qa","meeting")
        emit(summary[:900],"ceo","report")
    finally:
        with db() as c: c.execute("UPDATE agents SET status='idle' WHERE status='working'")
        state["status"]="stopped" if state["status"]!="paused" else "paused"
        state["task"]=None

@app.on_event("startup")
def startup():
    init_db()
    if not ADMIN_PASSWORD:
        print("WARNING: configure ADMIN_PASSWORD dans .env avant toute exposition réseau.")

@app.get("/health")
def health():
    return {"ok":True,"status":state["status"]}

@app.get("/", dependencies=[Depends(auth)])
def home():
    return FileResponse("app/static/index.html")

@app.get("/api/status", dependencies=[Depends(auth)])
def status():
    with db() as c:
        agents=[dict(x) for x in c.execute("SELECT * FROM agents ORDER BY rowid")]
        counts={r["status"]:r["n"] for r in c.execute("SELECT status,count(*) n FROM agents GROUP BY status")}
        events=[dict(x) for x in c.execute("SELECT * FROM events ORDER BY id DESC LIMIT 25")]
        meetings=[dict(x) for x in c.execute("SELECT * FROM meetings ORDER BY id DESC LIMIT 10")]
    return {"status":state["status"],"cycle":state["cycle"],"agents":agents,"agent_counts":counts,"events":events,"meetings":meetings,"model":MODEL,"configured":bool(get_api_key())}

@app.post("/api/start", dependencies=[Depends(auth)])
async def start():
    if state["status"]=="running": return {"status":"running","message":"Déjà en cours."}
    if state["task"] and not state["task"].done(): return {"status":state["status"],"message":"Un cycle existe déjà."}
    state["cycle"]+=1; state["status"]="running"
    state["task"]=asyncio.create_task(run_cycle())
    return {"status":"running","message":"Cycle lancé."}

@app.post("/api/pause", dependencies=[Depends(auth)])
def pause():
    if state["status"]=="running": state["status"]="paused"; emit("Pause demandée par le propriétaire.")
    return {"status":state["status"]}

@app.post("/api/stop", dependencies=[Depends(auth)])
def stop():
    if state["status"]=="running": state["status"]="stopping"; emit("Arrêt propre demandé.")
    elif state["status"]=="paused": state["status"]="stopped"
    return {"status":state["status"]}

@app.post("/api/settings/openrouter", dependencies=[Depends(auth)])
def save_key(data:KeyInput):
    encrypted=fernet().encrypt(data.api_key.encode()).decode()
    with db() as c: c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('openrouter_key',?)",(encrypted,))
    emit("Clé OpenRouter enregistrée et chiffrée côté serveur.")
    return {"saved":True}

@app.get("/api/events", dependencies=[Depends(auth)])
def events(limit:int=Field(default=100,ge=1,le=500)):
    with db() as c: return [dict(x) for x in c.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?",(limit,))]

@app.get("/api/meetings", dependencies=[Depends(auth)])
def meetings():
    with db() as c: return [dict(x) for x in c.execute("SELECT * FROM meetings ORDER BY id DESC LIMIT 50")]

@app.get("/api/memories/{agent_id}", dependencies=[Depends(auth)])
def memories(agent_id:str):
    with db() as c: return [dict(x) for x in c.execute("SELECT * FROM memories WHERE agent_id=? ORDER BY id DESC LIMIT 50",(agent_id,))]

@app.websocket("/ws")
async def websocket_endpoint(ws:WebSocket):
    await ws.accept()
    try:
        # Browser Basic Auth is required for the dashboard; websocket events carry no privileged actions.
        clients.add(ws)
        await ws.send_json({"category":"connected","message":"Flux temps réel connecté","created_at":now()})
        while True: await ws.receive_text()
    except WebSocketDisconnect: clients.discard(ws)
