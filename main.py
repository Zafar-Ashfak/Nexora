import os
from decimal import Decimal
from typing import Annotated, List

from fastapi import Depends, FastAPI, HTTPException, APIRouter
from fastapi.params import Path, Query
from sqlalchemy import create_engine, text, Column, String, Integer, Numeric, DateTime, func, CheckConstraint, ARRAY
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session
from pydantic import BaseModel, Field, ConfigDict

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL not found")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)

with engine.connect() as conn:
    version = conn.execute(text("SELECT version()")).scalar()
    print(f"Connect to {version.split(',')[0]}")


class Base(DeclarativeBase):
    pass


class GadgetDB(Base):
    __tablename__ = "gadgets"

    __table_args__ = (
        CheckConstraint(
            "price >= 0",
            name="check_gadget_price"
        ),
        CheckConstraint(
            "quantity >= 0",
            name="check_gadget_quantity"
        ),
    )

    id = Column(String, primary_key=True)

    name = Column(String(100), nullable=False, index=True)

    brand = Column(String(20), nullable=False)

    category = Column(String(50), nullable=False)

    model_number = Column(String(20), unique=True, nullable=False)

    price = Column(Numeric(10, 2), nullable=False)

    quantity = Column(Integer, nullable=False)

    color = Column(ARRAY(String), nullable=False)

    description = Column(String(500), nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )


Base.metadata.create_all(bind=engine)

SessionLocal = sessionmaker(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
