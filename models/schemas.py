from pydantic import BaseModel, Field
from typing import Optional


# ─── COLLECTION ─────────────────────────────────────────────────────

class StickerPatch(BaseModel):
    count: int = Field(..., ge=0, le=200)


# count=0 means "delete this sticker from collection"
CollectionDict = dict[int, int]  # { sticker_num: count }


# ─── PROFILE ────────────────────────────────────────────────────────

class ProfileCreate(BaseModel):
    username:   str = Field(..., min_length=3, max_length=30)
    avatar_url: Optional[str] = None
