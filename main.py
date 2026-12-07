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


class GadgetCreate(BaseModel):
    id: Annotated[str, Field(...)]
    name: Annotated[
        str, Field(..., min_length=2, max_length=100, title="Gadget Name", description="Name of the gadget")]
    brand: Annotated[str, Field(..., max_length=20, title="Gadget Brand", description="Brand of the gadget")]
    category: Annotated[str, Field(..., max_length=50)]
    model_number: Annotated[str, Field(..., max_length=20)]
    price: Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
    quantity: Annotated[int, Field(..., ge=0)]
    color: Annotated[List[str], Field(..., )]
    description: Annotated[str, Field(..., max_length=500)]


class GadgetUpdate(BaseModel):
    name: Annotated[
        str | None, Field(None, min_length=2, max_length=100, title="Gadget Name", description="Name of the gadget")]
    brand: Annotated[str | None, Field(None, max_length=20, title="Gadget Brand", description="Brand of the gadget")]
    category: Annotated[str | None, Field(None, max_length=50)]
    model_number: Annotated[str | None, Field(None, max_length=20)]
    price: Annotated[Decimal | None, Field(None, gt=0, max_digits=10, decimal_places=2)
    ]
    quantity: Annotated[int | None, Field(None, ge=0)]
    color: Annotated[List[str] | None, Field(None)]
    description: Annotated[str | None, Field(None, max_length=500)]


class GadgetResponse(GadgetCreate):
    model_config = ConfigDict(from_attributes=True)


app = FastAPI()

router = APIRouter(prefix="/nexora")

app.include_router(router)


@router.get(
    "/gadgets/search",
    response_model=List[GadgetResponse],
    tags=["GET ROUTE"]
)
def get_gadget_by_name(
        gadget_name: Annotated[
            str,
            Query(
                ...,
                title="Gadget Name",
                description="Name of the gadget",
                examples=["iPhone 18 Pro"]
            )
        ],

        db: Session = Depends(get_db)
):
    gadgets = db.query(GadgetDB).filter(
        GadgetDB.name.ilike(f"%{gadget_name}%")
    ).all()

    if not gadgets:
        return []

    return gadgets


@router.get("/gadgets/{gadget_id}", response_model=GadgetResponse, tags=["GET ROUTE"])
def get_gadget(
        gadget_id: Annotated[
            str,
            Path(
                ...,
                title="Gadget ID",
                description="Unique ID of the gadget",
                examples=["G001"]
            )
        ],

        db: Session = Depends(get_db)
):
    gadget = db.get(GadgetDB, gadget_id)
    if gadget is None:
        raise HTTPException(
            status_code=404,
            detail="Gadget not found"
        )

    return gadget


@router.get("/gadgets", response_model=List[GadgetResponse], tags=["GET ROUTE"])
def get_all_gadgets(db: Session = Depends(get_db)):
    gadgets = db.query(GadgetDB).all()

    if not gadgets:
        return []

    return gadgets


@router.post("/create", status_code=201, response_model=GadgetResponse, tags=["POST ROUTE"])
def create_gadget(
        gadget: GadgetCreate,
        db: Session = Depends(get_db)
):
    if db.get(GadgetDB, gadget.id):
        raise HTTPException(
            status_code=409,
            detail=f"Gadget with ID {gadget.id} already exists"
        )

    new_gadget = GadgetDB(**gadget.model_dump())

    try:
        db.add(new_gadget)
        db.commit()
        db.refresh(new_gadget)

        return new_gadget

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Gadget already exists or violates a database constraint"
        )

    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Database error while creating gadget"
        )


@router.put("/update/{gadget_id}", response_model=GadgetResponse, tags=["PUT ROUTE"])
def update_gadget(
        new_gadget: GadgetUpdate,
        gadget_id: Annotated[
            str,
            Path(
                ...,
                title="Gadget ID",
                description="Unique ID of the gadget",
                examples=["G001"]
            )
        ],

        db: Session = Depends(get_db)
):
    existing_gadget = db.get(GadgetDB, gadget_id)

    if existing_gadget is None:
        raise HTTPException(
            status_code=404,
            detail=f"Gadget not found"
        )

    changes = new_gadget.model_dump(exclude_unset=True, exclude_none=True)

    if not changes:
        raise HTTPException(
            status_code=400,
            detail="Please provide at least one field"
        )

    for key, value in changes.items():
        setattr(existing_gadget, key, value)

    try:
        db.add(existing_gadget)
        db.commit()
        db.refresh(existing_gadget)

        return existing_gadget

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Gadget already exists or violates a database constraint"
        )

    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Database error while creating gadget"
        )


@router.delete("/gadgets/{gadget_id}", tags=["DELETE ROUTE"])
def delete_gadget(
        gadget_id: str,
        db: Session = Depends(get_db)
):
    existing_gadget = db.get(GadgetDB, gadget_id)

    if existing_gadget is None:
        raise HTTPException(
            status_code=404,
            detail="Gadget not found"
        )

    try:
        db.delete(existing_gadget)
        db.commit()

        return {
            "message": "Gadget deleted successfully",
            "gadget_id": gadget_id
        }

    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Database error while deleting gadget"
        )
