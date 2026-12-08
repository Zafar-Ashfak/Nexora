import os
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import List

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Column,
    DateTime,
    Integer,
    Numeric,
    String,
    func,
    select,
    text,
)
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL not found")

# Normalize any Postgres URL to the asyncpg driver
url = make_url(DATABASE_URL)
if url.drivername in ("postgres", "postgresql", "postgresql+psycopg",
                      "postgresql+psycopg2"):
    url = url.set(drivername="postgresql+asyncpg")

# asyncpg doesn't understand libpq-style params like sslmode / channel_binding
query = dict(url.query)
sslmode = query.pop("sslmode", None)
query.pop("channel_binding", None)
if sslmode and sslmode != "disable":
    query["ssl"] = sslmode
url = url.set(query=query)

# Creating the engine does not connect, so this is safe at import time
engine = create_async_engine(url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class GadgetDB(Base):
    __tablename__ = "gadgets"

    __table_args__ = (
        CheckConstraint("price >= 0", name="check_gadget_price"),
        CheckConstraint("quantity >= 0", name="check_gadget_quantity"),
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
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


#  ******************** Startup / shutdown ********************

async def init_db() -> None:
    """Check connectivity and create tables. Call once at startup."""
    async with engine.begin() as conn:
        version = (await conn.execute(text("SELECT version()"))).scalar()
        print(f"Connected to {version.split(',')[0]}")
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    await engine.dispose()


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    yield
    await close_db()


async def get_db():
    async with SessionLocal() as db:
        yield db


# ******************** Schemas ********************

class GadgetCreate(BaseModel):
    id: str = Field(description="Unique ID of the gadget, e.g. G001")
    name: str = Field(
        min_length=2, max_length=100, title="Gadget Name",
        description="Name of the gadget",
    )
    brand: str = Field(
        max_length=20, title="Gadget Brand", description="Brand of the gadget"
    )
    category: str = Field(max_length=50)
    model_number: str = Field(max_length=20)
    price: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    quantity: int = Field(ge=0)
    color: List[str]
    description: str = Field(max_length=500)


class GadgetUpdate(BaseModel):
    name: str | None = Field(
        default=None, min_length=2, max_length=100, title="Gadget Name",
        description="Name of the gadget",
    )
    brand: str | None = Field(
        default=None, max_length=20, title="Gadget Brand",
        description="Brand of the gadget",
    )
    category: str | None = Field(default=None, max_length=50)
    model_number: str | None = Field(default=None, max_length=20)
    price: Decimal | None = Field(
        default=None, gt=0, max_digits=10, decimal_places=2
    )
    quantity: int | None = Field(default=None, ge=0)
    color: List[str] | None = None
    description: str | None = Field(default=None, max_length=500)


class GadgetResponse(GadgetCreate):
    model_config = ConfigDict(from_attributes=True)


# ******************** App and routes ********************

app = FastAPI(title="Nexora Gadgets API", lifespan=lifespan)

router = APIRouter(prefix="/nexora")


# NOTE: /gadgets/search must be declared before /gadgets/{gadget_id},
# otherwise "search" would be captured as a gadget_id.
@router.get(
    "/gadgets/search",
    response_model=List[GadgetResponse],
    operation_id="search_gadgets",
    tags=["GET ROUTE"],
)
async def search_gadgets(
        gadget_name: str = Query(
            title="Gadget Name",
            description="Full or partial name of the gadget (case-insensitive)",
            examples=["iPhone 18 Pro"],
        ),
        db: AsyncSession = Depends(get_db),
):
    """Search gadgets by full or partial name, case-insensitive."""
    result = await db.execute(
        select(GadgetDB).where(GadgetDB.name.ilike(f"%{gadget_name}%"))
    )
    return result.scalars().all()


@router.get(
    "/gadgets/{gadget_id}",
    response_model=GadgetResponse,
    operation_id="get_gadget",
    tags=["GET ROUTE"],
)
async def get_gadget(
        gadget_id: str = Path(
            title="Gadget ID",
            description="Unique ID of the gadget",
            examples=["G001"],
        ),
        db: AsyncSession = Depends(get_db),
):
    """Get a single gadget by its unique ID."""
    gadget = await db.get(GadgetDB, gadget_id)
    if gadget is None:
        raise HTTPException(status_code=404, detail="Gadget not found")
    return gadget


@router.get(
    "/gadgets",
    response_model=List[GadgetResponse],
    operation_id="list_gadgets",
    tags=["GET ROUTE"],
)
async def list_gadgets(db: AsyncSession = Depends(get_db)):
    """List all gadgets."""
    result = await db.execute(select(GadgetDB))
    return result.scalars().all()


@router.post(
    "/create",
    status_code=201,
    response_model=GadgetResponse,
    operation_id="create_gadget",
    tags=["POST ROUTE"],
)
async def create_gadget(
        gadget: GadgetCreate, db: AsyncSession = Depends(get_db)
):
    """Create a new gadget. The ID and model number must be unique."""
    if await db.get(GadgetDB, gadget.id):
        raise HTTPException(
            status_code=409,
            detail=f"Gadget with ID {gadget.id} already exists",
        )

    new_gadget = GadgetDB(**gadget.model_dump())

    try:
        db.add(new_gadget)
        await db.commit()
        await db.refresh(new_gadget)
        return new_gadget

    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Gadget already exists or violates a database constraint",
        )

    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(
            status_code=500, detail="Database error while creating gadget"
        )


@router.put(
    "/update/{gadget_id}",
    response_model=GadgetResponse,
    operation_id="update_gadget",
    tags=["PUT ROUTE"],
)
async def update_gadget(
        new_gadget: GadgetUpdate,
        gadget_id: str = Path(
            title="Gadget ID",
            description="Unique ID of the gadget",
            examples=["G001"],
        ),
        db: AsyncSession = Depends(get_db),
):
    """Update any subset of a gadget's fields. At least one field is required."""
    existing_gadget = await db.get(GadgetDB, gadget_id)

    if existing_gadget is None:
        raise HTTPException(status_code=404, detail="Gadget not found")

    changes = new_gadget.model_dump(exclude_unset=True, exclude_none=True)

    if not changes:
        raise HTTPException(
            status_code=400, detail="Please provide at least one field"
        )

    for key, value in changes.items():
        setattr(existing_gadget, key, value)

    try:
        await db.commit()
        await db.refresh(existing_gadget)
        return existing_gadget

    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Update violates a database constraint",
        )

    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(
            status_code=500, detail="Database error while updating gadget"
        )


@router.delete(
    "/gadgets/{gadget_id}",
    operation_id="delete_gadget",
    tags=["DELETE ROUTE"],
)
async def delete_gadget(
        gadget_id: str = Path(
            title="Gadget ID",
            description="Unique ID of the gadget",
            examples=["G001"],
        ),
        db: AsyncSession = Depends(get_db),
):
    """Delete a gadget by its unique ID."""
    existing_gadget = await db.get(GadgetDB, gadget_id)

    if existing_gadget is None:
        raise HTTPException(status_code=404, detail="Gadget not found")

    try:
        await db.delete(existing_gadget)
        await db.commit()
        return {
            "message": "Gadget deleted successfully",
            "gadget_id": gadget_id,
        }

    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(
            status_code=500, detail="Database error while deleting gadget"
        )


app.include_router(router)
