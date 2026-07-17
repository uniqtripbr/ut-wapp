import asyncio
import os
import json
from datetime import datetime, timedelta
from collections import defaultdict

import httpx
from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Boolean, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import NullPool

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://evolution:evolution123@postgres:5432/evolution"
)

engine = create_engine(DATABASE_URL, poolclass=NullPool)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Client(Base):
    __tablename__ = "uniqtrip_clients"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    phone = Column(String(50), nullable=False, unique=True)
    email = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)
    language = Column(String(10), default="pt")  # pt, es, en


class MessageLog(Base):
    __tablename__ = "uniqtrip_message_log"

    id = Column(Integer, primary_key=True, index=True)
    phone = Column(String(50), nullable=False)
    message = Column(Text, nullable=False)
    sent_at = Column(DateTime, default=datetime.utcnow)
    status = Column(String(20), default="sent")  # sent, failed


Base.metadata.create_all(bind=engine)

app = FastAPI(title="UniqTrip API")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class ClientCreate(BaseModel):
    name: str
    phone: str
    email: str | None = None
    language: str = "pt"


class BulkClientCreate(BaseModel):
    clients: list[ClientCreate]


EVOLUTION_API_URL = os.getenv("EVOLUTION_API_URL", "http://evolution_api:8080")
API_KEY = os.getenv("AUTHENTICATION_API_KEY", "minha_senha_segura")

daily_limits = defaultdict(lambda: {"count": 0, "date": datetime.now().date()})
max_messages_per_day = 250


async def check_daily_limit():
    today = datetime.now().date()
    if daily_limits["global"]["date"] != today:
        daily_limits["global"] = {"count": 0, "date": today}
    if daily_limits["global"]["count"] >= max_messages_per_day:
        raise HTTPException(status_code=429, detail="Daily message limit reached")
    daily_limits["global"]["count"] += 1


async def send_whatsapp_message(
    phone: str, message: str, instance_name: str = "uniqtrip"
):
    headers = {"apikey": API_KEY, "Content-Type": "application/json"}
    payload = {"number": phone, "text": message}
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                f"{EVOLUTION_API_URL}/message/sendText/{instance_name}",
                headers=headers,
                json=payload,
                timeout=30.0,
            )
            return response.status_code == 200
        except Exception as e:
            print(f"Error sending message: {e}")
            return False


async def get_ai_response(user_message: str, language: str = "pt") -> str:
    openai_key = os.getenv("OPENAI_API_KEY", "")
    if not openai_key:
        return get_fallback_response(user_message, language)

    system_prompt = {
        "pt": "Você é um assistente de viagens da UniqTrip. Responda de forma amigável e profissional. Seja conciso.",
        "es": "Eres un asistente de viajes de UniqTrip. Responde de manera amigable y profesional. Sé conciso.",
        "en": "You are a travel assistant at UniqTrip. Respond in a friendly and professional manner. Be concise.",
    }.get(language, system_prompt["pt"])

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {openai_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "gpt-4o-mini",
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message},
                    ],
                    "max_tokens": 500,
                },
                timeout=30.0,
            )
            if response.status_code == 200:
                return response.json()["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"AI Error: {e}")

    return get_fallback_response(user_message, language)


def get_fallback_response(user_message: str, language: str) -> str:
    responses = {
        "pt": {
            "ola": "Olá! Bem-vindo à UniqTrip! Como posso ajudar você hoje?",
            "obrigado": "De nada! Estamos à disposição. Mais alguma dúvida?",
            "default": "Obrigado pela mensagem! Em breve nossa equipe entrará em contato com você. 🚀",
        },
        "es": {
            "ola": "¡Hola! ¡Bienvenido a UniqTrip! ¿Cómo puedo ayudarte hoy?",
            "obrigado": "¡De nada! Estamos a tu disposición. ¿Tienes alguna otra duda?",
            "default": "¡Gracias por tu mensaje! Nuestro equipo te contactará pronto. 🚀",
        },
        "en": {
            "ola": "Hello! Welcome to UniqTrip! How can I help you today?",
            "obrigado": "You're welcome! We're at your disposal. Any other questions?",
            "default": "Thanks for your message! Our team will contact you soon. 🚀",
        },
    }
    msg_lower = user_message.lower()
    lang_responses = responses.get(language, responses["pt"])

    if any(
        word in msg_lower for word in ["ola", "hola", "hello", "buenos", "bom", "buen"]
    ):
        return lang_responses["ola"]
    if any(word in msg_lower for word in ["gracias", "thanks", "obrigado", "thank"]):
        return lang_responses["obrigado"]
    return lang_responses["default"]


@app.post("/clients")
def create_client(client: ClientCreate, db: Session = Depends(get_db)):
    existing = db.query(Client).filter(Client.phone == client.phone).first()
    if existing:
        raise HTTPException(status_code=400, detail="Client already exists")

    db_client = Client(
        name=client.name,
        phone=client.phone,
        email=client.email,
        language=client.language,
    )
    db.add(db_client)
    db.commit()
    db.refresh(db_client)
    return {"id": db_client.id, "name": db_client.name, "phone": db_client.phone}


@app.post("/clients/bulk")
def create_bulk_clients(bulk: BulkClientCreate, db: Session = Depends(get_db)):
    created = []
    errors = []
    for client in bulk.clients:
        try:
            existing = db.query(Client).filter(Client.phone == client.phone).first()
            if existing:
                errors.append({"phone": client.phone, "error": "already exists"})
                continue
            db_client = Client(
                name=client.name,
                phone=client.phone,
                email=client.email,
                language=client.language,
            )
            db.add(db_client)
            created.append(client.phone)
        except Exception as e:
            errors.append({"phone": client.phone, "error": str(e)})

    db.commit()
    return {"created": len(created), "errors": errors}


@app.get("/clients")
def list_clients(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    clients = db.query(Client).offset(skip).limit(limit).all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "phone": c.phone,
            "language": c.language,
            "is_active": c.is_active,
        }
        for c in clients
    ]


@app.get("/clients/{phone}")
def get_client(phone: str, db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.phone == phone).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return {
        "id": client.id,
        "name": client.name,
        "phone": client.phone,
        "language": client.language,
    }


@app.post("/send-broadcast")
def send_broadcast(db: Session = Depends(get_db)):
    asyncio.run(check_daily_limit())

    clients = db.query(Client).filter(Client.is_active == True).all()
    message_template = {
        "pt": "Olá {name}! 👋 Bem-vindo à UniqTrip! Estamos muito felizes em ter você conosco. Como podemos ajudar?",
        "es": "¡Hola {name}! 👋 ¡Bienvenido a UniqTrip! Estamos muy felices de tenerte con nosotros. ¿Cómo podemos ayudar?",
        "en": "Hello {name}! 👋 Welcome to UniqTrip! We're so happy to have you with us. How can we help?",
    }

    sent_count = 0
    for client in clients:
        if daily_limits["global"]["count"] >= max_messages_per_day:
            break

        message = message_template.get(client.language, message_template["pt"]).format(
            name=client.name
        )
        success = asyncio.run(send_whatsapp_message(client.phone, message))

        log = MessageLog(
            phone=client.phone, message=message, status="sent" if success else "failed"
        )
        db.add(log)

        if success:
            sent_count += 1
            asyncio.run(check_daily_limit())

    db.commit()
    return {
        "sent": sent_count,
        "remaining": max_messages_per_day - daily_limits["global"]["count"],
    }


@app.post("/webhook/whatsapp")
async def whatsapp_webhook(data: dict, db: Session = Depends(get_db)):
    try:
        messages = data.get("messages", [])
        for msg in messages:
            if msg.get("type") != "text":
                continue

            phone = msg.get("key", {}).get("remoteJid", "").split("@")[0]
            user_message = msg.get("message", {}).get("conversation") or msg.get(
                "message", {}
            ).get("extendedTextMessage", {}).get("text", "")

            if not phone or not user_message:
                continue

            client = db.query(Client).filter(Client.phone == phone).first()
            language = client.language if client else "pt"

            ai_response = await get_ai_response(user_message, language)

            asyncio.run(send_whatsapp_message(phone, ai_response))

            log = MessageLog(
                phone=phone,
                message=f"Received: {user_message}\nResponse: {ai_response}",
            )
            db.add(log)
            db.commit()

        return {"status": "ok"}
    except Exception as e:
        print(f"Webhook error: {e}")
        return {"status": "error"}


@app.get("/stats")
def get_stats(db: Session = Depends(get_db)):
    today = datetime.now().date()
    today_start = datetime.combine(today, datetime.min.time())

    messages_today = (
        db.query(MessageLog).filter(MessageLog.sent_at >= today_start).count()
    )
    total_clients = db.query(Client).count()
    active_clients = db.query(Client).filter(Client.is_active == True).count()

    return {
        "messages_today": messages_today,
        "limit": max_messages_per_day,
        "remaining": max_messages_per_day - messages_today,
        "total_clients": total_clients,
        "active_clients": active_clients,
    }


@app.get("/health")
def health():
    return {"status": "ok"}
