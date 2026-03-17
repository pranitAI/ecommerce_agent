from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from database import init_db, get_db, Lead, Conversation, User
from chatbot import load_catalog, get_response
import hashlib
import secrets
from jose import JWTError, jwt
from datetime import datetime, timedelta
from dotenv import load_dotenv
import tempfile
import os

load_dotenv()

# Security settings
SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-change-this")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 24 hours


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

# Initialize FastAPI
app = FastAPI(title="AI Customer Support Agent")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize database
init_db()

# Business name
BUSINESS_NAME = "Our Store"

# Helper functions
def hash_password(password: str):
    return hashlib.sha256(password.encode()).hexdigest()

def verify_password(plain_password: str, hashed_password: str):
    return hashlib.sha256(plain_password.encode()).hexdigest() == hashed_password

def create_token(data: dict):
    expire = datetime.now() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    data.update({"exp": expire})
    return jwt.encode(data, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("sub")
        user = db.query(User).filter(User.email == email).first()
        if not user:
            raise HTTPException(status_code=401, detail="Invalid token")
        return user
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

# Routes

# Home
@app.get("/")
def home():
    return {"message": "AI Customer Support Agent is running!"}

# Register
@app.post("/register")
def register(data: dict, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == data.get("email")).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered!")

    user = User(
        email=data.get("email"),
        password=hash_password(data.get("password")),
        business_name=data.get("business_name", "My Business")
    )
    db.add(user)
    db.commit()
    return {"message": "Account created successfully!"}

# Login
@app.post("/login")
def login(data: dict, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.get("email")).first()
    if not user or not verify_password(data.get("password"), user.password):
        raise HTTPException(status_code=401, detail="Wrong email or password!")

    token = create_token({"sub": user.email})
    return {
        "token": token,
        "business_name": user.business_name,
        "email": user.email
    }

# Upload catalog (protected)
@app.post("/upload-catalog")
async def upload_catalog(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user)
):
    global BUSINESS_NAME
    BUSINESS_NAME = current_user.business_name

    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    chunks = load_catalog(tmp_path)
    os.unlink(tmp_path)

    return {"message": f"Catalog uploaded! {chunks} chunks processed for {BUSINESS_NAME}"}

# Chat (public)
@app.post("/chat")
async def chat(data: dict, db: Session = Depends(get_db)):
    question = data.get("question", "")
    customer_name = data.get("name", "Customer")

    answer = get_response(question, BUSINESS_NAME)

    conversation = Conversation(
        customer_name=customer_name,
        question=question,
        answer=answer
    )
    db.add(conversation)
    db.commit()

    return {"answer": answer}

# Capture lead (public)
@app.post("/capture-lead")
async def capture_lead(data: dict, db: Session = Depends(get_db)):
    lead = Lead(
        name=data.get("name", ""),
        email=data.get("email", ""),
        phone=data.get("phone", ""),
        message=data.get("message", "")
    )
    db.add(lead)
    db.commit()
    return {"message": "Lead captured successfully!"}

# Get leads (protected)
@app.get("/leads")
async def get_leads(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    leads = db.query(Lead).all()
    return {"leads": [
        {
            "id": l.id,
            "name": l.name,
            "email": l.email,
            "phone": l.phone,
            "message": l.message,
            "created_at": str(l.created_at)
        } for l in leads
    ]}

# Get conversations (protected)
@app.get("/conversations")
async def get_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    conversations = db.query(Conversation).all()
    return {"conversations": [
        {
            "id": c.id,
            "customer_name": c.customer_name,
            "question": c.question,
            "answer": c.answer,
            "created_at": str(c.created_at)
        } for c in conversations
    ]}

# Export leads as CSV
@app.get("/export-leads")
async def export_leads(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    leads = db.query(Lead).all()
    csv_content = "ID,Name,Email,Phone,Message,Date\n"
    for l in leads:
        csv_content += f"{l.id},{l.name},{l.email},{l.phone},{l.message},{l.created_at}\n"

    return JSONResponse(
        content={"csv": csv_content},
        headers={"Content-Disposition": "attachment; filename=leads.csv"}
    )

# Customer chat page
@app.get("/chatbot")
def chat_page():
    return FileResponse("customer.html")

# Admin dashboard page
@app.get("/dashboard")
def admin_page():
    return FileResponse("index.html")