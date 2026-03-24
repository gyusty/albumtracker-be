from fastapi import APIRouter, Depends, HTTPException, status
from middleware.auth import get_current_user
from models.schemas import TradeCreate, TradeStatusUpdate, TradeStatus
from db.supabase_client import get_supabase

router = APIRouter()

TOTAL_STICKERS = 980


@router.get("")
def get_my_trades(
    trade_status: str | None = None,
    user_id: str = Depends(get_current_user),
):
    """All trades where the current user is requester or owner."""
    sb = get_supabase()
    # Supabase doesn't support OR in the Python client easily, so we fetch both sides
    q_req = sb.table("trades").select("*, requester:profiles!trades_requester_id_fkey(username,avatar_url), owner:profiles!trades_owner_id_fkey(username,avatar_url)").eq("requester_id", user_id)
    q_own = sb.table("trades").select("*, requester:profiles!trades_requester_id_fkey(username,avatar_url), owner:profiles!trades_owner_id_fkey(username,avatar_url)").eq("owner_id", user_id)
    if trade_status:
        q_req = q_req.eq("status", trade_status)
        q_own = q_own.eq("status", trade_status)

    as_requester = q_req.execute().data
    as_owner     = q_own.execute().data

    seen = set()
    result = []
    for t in as_requester + as_owner:
        if t["id"] not in seen:
            seen.add(t["id"])
            result.append(t)

    result.sort(key=lambda x: x["created_at"], reverse=True)
    return result


@router.post("", status_code=status.HTTP_201_CREATED)
def create_trade(body: TradeCreate, user_id: str = Depends(get_current_user)):
    """
    Create a trade request.
    Validates:
    - wanted_sticker is in owner's duplicates
    - offered_sticker is in requester's (my) duplicates
    """
    sb = get_supabase()

    # Check offered sticker is actually a duplicate of mine
    my_sticker = (
        sb.table("collections")
        .select("count")
        .eq("user_id", user_id)
        .eq("sticker_num", body.offered_sticker)
        .execute()
    )
    if not my_sticker.data or my_sticker.data[0]["count"] < 2:
        raise HTTPException(400, detail="You don't have a duplicate of the offered sticker")

    # Check wanted sticker is a duplicate of the owner
    their_sticker = (
        sb.table("collections")
        .select("count")
        .eq("user_id", body.owner_id)
        .eq("sticker_num", body.wanted_sticker)
        .execute()
    )
    if not their_sticker.data or their_sticker.data[0]["count"] < 2:
        raise HTTPException(400, detail="Owner doesn't have a duplicate of the wanted sticker")

    trade = {
        "requester_id":    user_id,
        "owner_id":        body.owner_id,
        "wanted_sticker":  body.wanted_sticker,
        "offered_sticker": body.offered_sticker,
        "message":         body.message,
        "status":          "pending",
    }
    res = sb.table("trades").insert(trade).execute()
    return res.data[0]


@router.patch("/{trade_id}")
def update_trade_status(
    trade_id: int,
    body: TradeStatusUpdate,
    user_id: str = Depends(get_current_user),
):
    sb = get_supabase()
    trade_res = sb.table("trades").select("*").eq("id", trade_id).execute()
    if not trade_res.data:
        raise HTTPException(404, detail="Trade not found")
    trade = trade_res.data[0]

    if trade["status"] != "pending":
        raise HTTPException(400, detail="Trade is already resolved")

    if body.status in (TradeStatus.accepted, TradeStatus.rejected):
        if trade["owner_id"] != user_id:
            raise HTTPException(403, detail="Only the owner can accept or reject")
    elif body.status == TradeStatus.cancelled:
        if trade["requester_id"] != user_id:
            raise HTTPException(403, detail="Only the requester can cancel")

    res = sb.table("trades").update({"status": body.status, "updated_at": "now()"}).eq("id", trade_id).execute()
    return res.data[0]


@router.get("/community")
def get_community(_: str = Depends(get_current_user)):
    """Users with duplicates available for trading, with their duplicate count."""
    sb = get_supabase()
    # Get all users that have at least one duplicate
    res = (
        sb.table("collections")
        .select("user_id, count")
        .gt("count", 1)
        .execute()
    )
    # Aggregate by user
    user_dups: dict[str, int] = {}
    for row in res.data:
        uid = row["user_id"]
        user_dups[uid] = user_dups.get(uid, 0) + (row["count"] - 1)

    if not user_dups:
        return []

    # Enrich with profile data
    profiles_res = (
        sb.table("profiles")
        .select("id, username, avatar_url")
        .in_("id", list(user_dups.keys()))
        .execute()
    )
    profile_map = {p["id"]: p for p in profiles_res.data}

    result = [
        {
            "user_id":    uid,
            "dup_count":  dups,
            "profile":    profile_map.get(uid, {"username": "Unknown"}),
        }
        for uid, dups in user_dups.items()
    ]
    result.sort(key=lambda x: x["dup_count"], reverse=True)
    return result


@router.get("/matches")
def get_trade_matches(user_id: str = Depends(get_current_user)):
    """
    Find mutual trade matches: users who have what I need AND need what I have.
    Returns list sorted by match score (descending).
    """
    sb = get_supabase()

    # My collection
    my_col_res = sb.table("collections").select("sticker_num, count").eq("user_id", user_id).execute()
    my_owned   = {r["sticker_num"] for r in my_col_res.data if r["count"] >= 1}
    my_missing = set(range(1, TOTAL_STICKERS + 1)) - my_owned
    my_dups    = {r["sticker_num"] for r in my_col_res.data if r["count"] > 1}

    if not my_missing and not my_dups:
        return []

    # Find users who have duplicates of my missing stickers
    if not my_missing:
        return []

    candidates_res = (
        sb.table("collections")
        .select("user_id, sticker_num, count")
        .in_("sticker_num", list(my_missing))
        .gt("count", 1)
        .neq("user_id", user_id)
        .execute()
    )

    # Group by user
    candidate_map: dict[str, list[int]] = {}
    for row in candidates_res.data:
        uid = row["user_id"]
        candidate_map.setdefault(uid, []).append(row["sticker_num"])

    if not candidate_map:
        return []

    # For each candidate check if they need any of my duplicates
    matches = []
    for other_id, they_can_give in candidate_map.items():
        other_col_res = sb.table("collections").select("sticker_num, count").eq("user_id", other_id).execute()
        other_owned   = {r["sticker_num"] for r in other_col_res.data}
        other_missing = set(range(1, TOTAL_STICKERS + 1)) - other_owned
        i_can_give    = list(my_dups & other_missing)

        if i_can_give:  # mutual match only
            matches.append({
                "user_id":      other_id,
                "they_can_give": they_can_give,
                "i_can_give":    i_can_give,
                "match_score":  len(they_can_give) + len(i_can_give),
            })

    matches.sort(key=lambda x: x["match_score"], reverse=True)

    # Enrich with profiles
    if matches:
        ids = [m["user_id"] for m in matches]
        profiles_res = (
            sb.table("profiles")
            .select("id, username, avatar_url")
            .in_("id", ids)
            .execute()
        )
        profile_map = {p["id"]: p for p in profiles_res.data}
        for m in matches:
            m["profile"] = profile_map.get(m["user_id"], {"username": "Unknown"})

    return matches
