from fastapi import APIRouter, Depends, HTTPException, status
from middleware.auth import get_current_user
from models.schemas import StickerPatch, CollectionDict
from db.supabase_client import get_supabase

router = APIRouter()


def _rows_to_dict(rows: list[dict]) -> dict[int, int]:
    """Convert DB rows to { sticker_num: count } shape (same as frontend col state)."""
    return {r["sticker_num"]: r["count"] for r in rows}


@router.get("", response_model=dict)
def get_collection(user_id: str = Depends(get_current_user)):
    """Returns the user's collection as { sticker_num: count }."""
    sb = get_supabase()
    res = sb.table("collections").select("sticker_num, count").eq("user_id", user_id).execute()
    return _rows_to_dict(res.data)


@router.put("", response_model=dict)
def replace_collection(body: CollectionDict, user_id: str = Depends(get_current_user)):
    """
    Full replace — used for bulk import / localStorage migration.
    Deletes all existing rows for the user, inserts the new ones.
    """
    sb = get_supabase()
    # Delete existing
    sb.table("collections").delete().eq("user_id", user_id).execute()
    # Insert new (skip count=0 entries)
    rows = [
        {"user_id": user_id, "sticker_num": num, "count": count}
        for num, count in body.items()
        if count > 0 and 1 <= num <= 980
    ]
    if rows:
        sb.table("collections").insert(rows).execute()
    return body


@router.patch("/{sticker_num}", response_model=dict)
def patch_sticker(
    sticker_num: int,
    body: StickerPatch,
    user_id: str = Depends(get_current_user),
):
    """
    Update a single sticker count.
    count=0 removes the sticker from the collection.
    """
    if not 1 <= sticker_num <= 980:
        raise HTTPException(status_code=400, detail="sticker_num out of range")

    sb = get_supabase()
    if body.count == 0:
        sb.table("collections").delete().eq("user_id", user_id).eq("sticker_num", sticker_num).execute()
        return {"sticker_num": sticker_num, "count": 0}

    sb.table("collections").upsert(
        {"user_id": user_id, "sticker_num": sticker_num, "count": body.count},
        on_conflict="user_id,sticker_num",
    ).execute()
    return {"sticker_num": sticker_num, "count": body.count}


@router.get("/duplicates", response_model=dict)
def get_duplicates(user_id: str = Depends(get_current_user)):
    """Returns stickers where count > 1 for the current user."""
    sb = get_supabase()
    res = (
        sb.table("collections")
        .select("sticker_num, count")
        .eq("user_id", user_id)
        .gt("count", 1)
        .execute()
    )
    return _rows_to_dict(res.data)


@router.get("/users/{target_user_id}/duplicates", response_model=dict)
def get_user_duplicates(
    target_user_id: str,
    _: str = Depends(get_current_user),  # must be authenticated
):
    """Returns another user's duplicate stickers (publicly readable for trading)."""
    sb = get_supabase()
    res = (
        sb.table("collections")
        .select("sticker_num, count")
        .eq("user_id", target_user_id)
        .gt("count", 1)
        .execute()
    )
    return _rows_to_dict(res.data)
