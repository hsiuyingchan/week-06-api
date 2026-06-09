from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional, List
from pydantic import BaseModel
import anthropic

from database import get_db, engine
from models import Book, Base
from schemas import BookCreate, BookUpdate, BookResponse
from agent import run_agent

# Create tables in the database (if they don't exist yet)
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Book Tracker API", version="2.0.0")
ai_client = anthropic.Anthropic()

class ChatRequest(BaseModel):
    message: str
    conversation_history: list[dict] = []

# Add CORS middleware to allow requests from Next.js frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def read_root():
    return {"message": "Welcome to Book Tracker API"}

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/books", response_model=List[BookResponse])
def get_books(status: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(Book)
    if status:
        query = query.filter(Book.status == status)
    return query.all()

@app.get("/books/stats")
def get_stats(db: Session = Depends(get_db)):
    total = db.query(func.count(Book.id)).scalar()
    reading_count = db.query(func.count(Book.id)).filter(Book.status == "reading").scalar()
    read_count = db.query(func.count(Book.id)).filter(Book.status == "read").scalar()
    want_to_read_count = db.query(func.count(Book.id)).filter(Book.status == "want_to_read").scalar()

    read_books = db.query(Book).filter(Book.status == "read").all()
    avg_rating = sum(b.rating for b in read_books if b.rating) / len(read_books) if read_books else 0

    return {
        "total_books": total,
        "reading": reading_count,
        "read": read_count,
        "want_to_read": want_to_read_count,
        "average_rating": avg_rating
    }

@app.get("/books/{book_id}", response_model=BookResponse)
def get_book(book_id: int, db: Session = Depends(get_db)):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    return book

@app.post("/books", response_model=BookResponse, status_code=201)
def create_book(data: BookCreate, db: Session = Depends(get_db)):
    book = Book(**data.model_dump())
    db.add(book)
    db.commit()
    db.refresh(book)
    return book

@app.put("/books/{book_id}", response_model=BookResponse)
def update_book(book_id: int, updates: BookUpdate, db: Session = Depends(get_db)):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    if updates.status is not None:
        book.status = updates.status
    if updates.rating is not None:
        book.rating = updates.rating
    db.commit()
    db.refresh(book)
    return book

@app.delete("/books/{book_id}")
def delete_book(book_id: int, db: Session = Depends(get_db)):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    db.delete(book)
    db.commit()
    return {"message": "Book deleted", "book": book}

@app.post("/ai/chat")
def chat_with_assistant(request: ChatRequest):
    messages = request.conversation_history + [
        {"role": "user", "content": request.message}
    ]

    response = ai_client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1024,
        system="""You are a helpful book assistant for a personal book tracking app.
        Help users discover books, discuss what they've read, and get personalized recommendations.
        Be conversational, enthusiastic about books, and concise in your responses.""",
        messages=messages
    )

    reply = response.content[0].text

    return {
        "reply": reply,
        "updated_history": messages + [{"role": "assistant", "content": reply}]
    }

@app.post("/ai/recommend")
def get_recommendations(request: ChatRequest, db: Session = Depends(get_db)):
    books = db.query(Book).all()

    read_books = [b for b in books if b.status == "read"]
    reading_books = [b for b in books if b.status == "reading"]

    book_context = "Here is the user's book library:\n"

    if read_books:
        book_context += "\nBooks they've read:\n"
        for b in read_books:
            rating_str = f" (rated {b.rating}/5)" if b.rating else ""
            book_context += f"- {b.title} by {b.author}{rating_str}\n"

    if reading_books:
        book_context += "\nCurrently reading:\n"
        for b in reading_books:
            book_context += f"- {b.title} by {b.author}\n"

    if not read_books and not reading_books:
        book_context += "No books tracked yet.\n"

    system_prompt = f"""You are a personalized book recommendation assistant.

{book_context}

Based on this reading history, provide thoughtful, personalized recommendations.
Be specific about why each recommendation matches their taste.
Keep responses concise — 2-3 recommendations at most unless asked for more."""

    messages = request.conversation_history + [
        {"role": "user", "content": request.message}
    ]

    response = ai_client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1024,
        system=system_prompt,
        messages=messages
    )

    reply = response.content[0].text
    return {
        "reply": reply,
        "updated_history": messages + [{"role": "assistant", "content": reply}]
    }


class AgentRequest(BaseModel):
    message: str


@app.post("/ai/agent")
def book_agent(request: AgentRequest):
    """
    AI agent endpoint that uses tool use to manage the book collection.
    The agent can get, add, update, and delete books based on natural language requests.
    """
    response, agent_steps = run_agent(request.message)
    return {
        "response": response,
        "agent_steps": agent_steps
    }
