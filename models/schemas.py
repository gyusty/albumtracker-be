from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


# ─── COLLECTION ─────────────────────────────────────────────────────

class StickerPatch(BaseModel):
    count: int = Field(..., ge=0, le=200)


# count=0 means "delete this sticker from collection"
CollectionDict = dict[int, int]  # { sticker_num: count }


# ─── TRADES ─────────────────────────────────────────────────────────

class TradeStatus(str, Enum):
    pending   = "pending"
    accepted  = "accepted"
    rejected  = "rejected"
    cancelled = "cancelled"


class TradeCreate(BaseModel):
    owner_id:        str
    wanted_sticker:  int = Field(..., ge=1, le=980)
    offered_sticker: int = Field(..., ge=1, le=980)
    message:         Optional[str] = None


class TradeStatusUpdate(BaseModel):
    status: TradeStatus


# ─── PROFILE ────────────────────────────────────────────────────────

class ProfileCreate(BaseModel):
    username:   str = Field(..., min_length=3, max_length=30)
    avatar_url: Optional[str] = None
