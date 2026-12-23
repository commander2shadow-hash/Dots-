import logging
from contextlib import asynccontextmanager
from threading import Thread
from datetime import datetime, timezone
from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from .config import settings
from .db import init_db, get_db
from .models import Message, Approval
from .agent import answer
from .security import make_session, require_auth
from .telegram_bot import run_bot

logging.basicConfig(level=logging.INFO)

@asynccontextmanager
async def lifespan(app):
    init_db()
    if settings.telegram_bot_token and settings.allowed_telegram_ids:
        Thread(target=run_bot, daemon=True, name="shadow-telegram").start()
    yield

app = FastAPI(title="Shadow", version="0.1.0", lifespan=lifespan)

class LoginBody(BaseModel):
    password: str
class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
class ApprovalBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=10000)

@app.get("/health")
def health():
    return {"ok": True, "app": settings.app_name}

@app.post("/api/login")
def login(body: LoginBody, response: Response):
    response.set_cookie("shadow_session", make_session(body.password), httponly=True,
        secure=settings.secure_cookies, samesite="lax", max_age=604800)
    return {"ok": True}

@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie("shadow_session")
    return {"ok": True}

@app.get("/", response_class=HTMLResponse)
def dashboard():
    return HTML

@app.get("/api/messages")
def messages(request: Request, db: Session = Depends(get_db)):
    require_auth(request)
    rows = db.scalars(select(Message).where(Message.channel == "web", Message.conversation_id == "main").order_by(Message.id.desc()).limit(50)).all()
    return [{"role": m.role, "content": m.content, "created_at": m.created_at.isoformat()} for m in reversed(rows)]

@app.post("/api/chat")
async def chat(body: ChatBody, request: Request, db: Session = Depends(get_db)):
    require_auth(request)
    rows = db.scalars(select(Message).where(Message.channel == "web", Message.conversation_id == "main").order_by(Message.id.desc()).limit(20)).all()
    history = [{"role": m.role, "content": m.content} for m in reversed(rows)]
    history.append({"role": "user", "content": body.message})
    db.add(Message(channel="web", conversation_id="main", role="user", content=body.message))
    db.commit()
    try:
        reply = await answer(history)
    except Exception as exc:
        logging.exception("Agent request failed")
        raise HTTPException(status_code=502, detail="Shadow could not reach its AI provider. Check server configuration.") from exc
    db.add(Message(channel="web", conversation_id="main", role="assistant", content=reply))
    db.commit()
    return {"reply": reply}

@app.get("/api/approvals")
def list_approvals(request: Request, db: Session = Depends(get_db)):
    require_auth(request)
    rows = db.scalars(select(Approval).order_by(Approval.id.desc()).limit(100)).all()
    return [{"id": a.id, "title": a.title, "description": a.description, "status": a.status, "created_at": a.created_at.isoformat()} for a in rows]

@app.post("/api/approvals")
def create_approval(body: ApprovalBody, request: Request, db: Session = Depends(get_db)):
    require_auth(request)
    item = Approval(title=body.title, description=body.description)
    db.add(item); db.commit(); db.refresh(item)
    return {"id": item.id, "status": item.status}

@app.post("/api/approvals/{approval_id}/{decision}")
def decide_approval(approval_id: int, decision: str, request: Request, db: Session = Depends(get_db)):
    require_auth(request)
    if decision not in {"approve", "reject"}:
        raise HTTPException(status_code=400, detail="Decision must be approve or reject")
    item = db.get(Approval, approval_id)
    if not item:
        raise HTTPException(status_code=404, detail="Approval not found")
    if item.status != "pending":
        raise HTTPException(status_code=409, detail="Already decided")
    item.status = "approved" if decision == "approve" else "rejected"
    item.decided_at = datetime.now(timezone.utc)
    db.commit()
    # This starter records approval only; it does not execute external actions.
    return {"id": item.id, "status": item.status}

HTML = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Shadow</title><style>
:root{color-scheme:dark;font-family:system-ui;background:#10131a;color:#edf0f7}
body{margin:0}.wrap{max-width:900px;margin:40px auto;padding:20px}.panel{background:#191f2b;border:1px solid #30394a;border-radius:16px;padding:20px;margin:14px 0}
input,textarea,button{font:inherit;border-radius:10px;padding:12px;border:1px solid #3b465b;background:#101722;color:#fff}
input,textarea{width:100%;box-sizing:border-box}button{background:#5268dc;border:0;cursor:pointer;margin-top:10px}
#chat{height:45vh;overflow:auto;display:flex;flex-direction:column;gap:10px}.msg{padding:12px;border-radius:12px;max-width:85%;white-space:pre-wrap;line-height:1.45}
.user{background:#344a9b;align-self:flex-end}.assistant{background:#252e3d;align-self:flex-start}.hidden{display:none}.muted{color:#aab4c5}
</style></head><body><main class="wrap"><h1>◈ Shadow</h1><p class="muted">Private personal AI workspace · v0.1</p>
<section id="login" class="panel"><h2>Sign in</h2><input id="password" type="password" placeholder="Workspace password"><button onclick="login()">Sign in</button><p id="loginerr"></p></section>
<section id="workspace" class="hidden"><div class="panel"><button onclick="logout()">Sign out</button><h2>Chat</h2><div id="chat"></div><textarea id="prompt" rows="3" placeholder="Ask Shadow..."></textarea><button onclick="send()">Send</button></div>
<div class="panel"><h2>Approval queue</h2><p class="muted">Decisions are recorded; no external action executor is connected yet.</p><div id="approvals"></div></div></section></main>
<script>
const $=id=>document.getElementById(id);
async function api(url,opts={}){let r=await fetch(url,{...opts,headers:{'Content-Type':'application/json',...(opts.headers||{})}});let d=await r.json().catch(()=>({}));if(!r.ok)throw Error(d.detail||'Request failed');return d}
function add(role,content){let e=document.createElement('div');e.className='msg '+role;e.textContent=content;$('chat').append(e);$('chat').scrollTop=$('chat').scrollHeight}
async function login(){try{await api('/api/login',{method:'POST',body:JSON.stringify({password:$('password').value})});$('login').classList.add('hidden');$('workspace').classList.remove('hidden');await load()}catch(e){$('loginerr').textContent=e.message}}
async function load(){try{let m=await api('/api/messages');$('chat').innerHTML='';m.forEach(x=>add(x.role,x.content));await loadApprovals()}catch(e){$('login').classList.remove('hidden');$('workspace').classList.add('hidden')}}
async function send(){let v=$('prompt').value.trim();if(!v)return;$('prompt').value='';add('user',v);try{let d=await api('/api/chat',{method:'POST',body:JSON.stringify({message:v})});add('assistant',d.reply)}catch(e){add('assistant','Error: '+e.message)}}
async function loadApprovals(){let items=await api('/api/approvals');$('approvals').innerHTML='';items.forEach(a=>{let d=document.createElement('div');let t=document.createElement('b');t.textContent=a.title;let p=document.createElement('p');p.textContent=a.description+' · '+a.status;d.append(t,p);if(a.status==='pending'){['approve','reject'].forEach(dec=>{let b=document.createElement('button');b.textContent=dec;b.onclick=async()=>{await api(`/api/approvals/${a.id}/${dec}`,{method:'POST'});loadApprovals()};d.append(b)})}$('approvals').append(d)})}
async function logout(){await api('/api/logout',{method:'POST'});location.reload()}
$('prompt').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send()}})
api('/api/messages').then(load).catch(()=>{});
</script></body></html>'''
