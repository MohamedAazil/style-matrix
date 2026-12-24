"""Ask friends: outfit polls with a public, login-free voting page.

The public side sees only each option's image URLs and categories (items_snapshot),
never item ids, names, prices or anything else from the owner's wardrobe.
"""
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_db_user, require_feature
from app.models import ClothingItem, Poll, PollOption, PollVote, SavedOutfit, User
from app.ratelimit import client_ip, enforce
from app.social.common import aware, notify, now, public_url
from app.tokens import hash_token, new_token
from app.wardrobe_ops import get_owned_items, outfit_item

MIN_OPTIONS = 2
MAX_OPTIONS = 4
MAX_ITEMS_PER_OPTION = 8
DEFAULT_HOURS = 48
MAX_HOURS = 24 * 7
MAX_OPEN_POLLS = 20

router = APIRouter(dependencies=[Depends(require_feature("polls"))])
public_router = APIRouter(dependencies=[Depends(require_feature("polls"))])


class PollOptionIn(BaseModel):
    label: str | None = Field(default=None, max_length=60)
    item_ids: list[int] | None = None
    saved_outfit_id: int | None = None

    @model_validator(mode="after")
    def one_source(self):
        if bool(self.item_ids) == (self.saved_outfit_id is not None):
            raise ValueError("Give either item_ids or saved_outfit_id for each option")
        if self.item_ids and len(self.item_ids) > MAX_ITEMS_PER_OPTION:
            raise ValueError(f"An option can have at most {MAX_ITEMS_PER_OPTION} items")
        return self


class PollCreate(BaseModel):
    question: str = Field(default="Which outfit should I wear?", min_length=1, max_length=140)
    options: list[PollOptionIn] = Field(min_length=MIN_OPTIONS, max_length=MAX_OPTIONS)
    expires_in_hours: int = Field(default=DEFAULT_HOURS, ge=1, le=MAX_HOURS)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Question can't be empty")
        return value


class VoteIn(BaseModel):
    option: int = Field(ge=0, le=MAX_OPTIONS - 1, description="Option position, as the public poll lists it")
    comment: str | None = Field(default=None, max_length=280)


def poll_state(poll: Poll) -> str:
    """'open', 'closed' (by the owner) or 'expired'."""
    if poll.status == "closed":
        return "closed"
    if aware(poll.expires_at) <= now():
        return "expired"
    return "open"


def vote_counts(db: Session, poll: Poll) -> dict[int, int]:
    rows = db.query(PollVote.option_id, func.count(PollVote.id)).filter(PollVote.poll_id == poll.id).group_by(PollVote.option_id)
    return dict(rows.all())


def results(poll: Poll, counts: dict[int, int]) -> tuple[list[dict], int]:
    total = sum(counts.values())
    rows = []
    for option in poll.options:
        votes = counts.get(option.id, 0)
        rows.append({"position": option.position, "votes": votes,
                     "percent": round(100 * votes / total) if total else 0})
    return rows, total


def leader(rows: list[dict]) -> int | None:
    """Position of the single most-voted option, or None for no votes or a tie."""
    if not rows:
        return None
    best = max(row["votes"] for row in rows)
    if best == 0:
        return None
    winners = [row["position"] for row in rows if row["votes"] == best]
    return winners[0] if len(winners) == 1 else None


def get_own_poll(db: Session, user: User, poll_id: int) -> Poll:
    poll = db.query(Poll).filter(Poll.id == poll_id, Poll.user_id == user.id).first()
    if poll is None:
        raise HTTPException(status_code=404, detail="Poll not found")
    return poll


def owner_view(db: Session, poll: Poll, include_comments: bool = True) -> dict:
    counts = vote_counts(db, poll)
    rows, total = results(poll, counts)
    by_position = {row["position"]: row for row in rows}
    wanted = {item_id for option in poll.options for item_id in option.item_ids}
    items = {item.id: item for item in db.query(ClothingItem).filter(ClothingItem.id.in_(wanted), ClothingItem.user_id == poll.user_id)} if wanted else {}

    options = []
    for option in poll.options:
        live = [outfit_item(items[item_id]) for item_id in option.item_ids if item_id in items]
        options.append({
            "position": option.position,
            "label": option.label,
            "item_ids": option.item_ids,
            # Deleted clothes fall back to the snapshot so old polls still render
            "items": live or [{"id": None, **snap} for snap in option.items_snapshot],
            **{key: by_position[option.position][key] for key in ("votes", "percent")},
        })

    view = {
        "id": poll.id,
        "question": poll.question,
        "status": poll_state(poll),
        "expires_at": poll.expires_at,
        "created_at": poll.created_at,
        "share_url": public_url(f"/p/poll/{poll.token}"),
        "total_votes": total,
        "leader": leader(rows),
        "options": options,
    }
    if include_comments:
        label_for = {option.id: option.position for option in poll.options}
        votes = (db.query(PollVote).filter(PollVote.poll_id == poll.id, PollVote.comment.isnot(None))
                 .order_by(PollVote.created_at.desc()).limit(100).all())
        view["comments"] = [{"position": label_for.get(vote.option_id), "comment": vote.comment, "created_at": vote.created_at}
                            for vote in votes]
    return view


@router.post("/polls", status_code=201)
def create_poll(body: PollCreate, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    enforce(f"poll-create:{user.id}", 30, 3600)
    open_count = db.query(Poll).filter(Poll.user_id == user.id, Poll.status == "open", Poll.expires_at > now()).count()
    if open_count >= MAX_OPEN_POLLS:
        raise HTTPException(status_code=400, detail=f"You can have up to {MAX_OPEN_POLLS} open polls. Close one first.")

    option_rows = []
    for position, option in enumerate(body.options):
        label = (option.label or "").strip() or None
        if option.saved_outfit_id is not None:
            outfit = db.query(SavedOutfit).filter(SavedOutfit.id == option.saved_outfit_id, SavedOutfit.user_id == user.id).first()
            if outfit is None:
                raise HTTPException(status_code=404, detail="Outfit not found")
            present = {item.id for item in db.query(ClothingItem.id).filter(ClothingItem.id.in_(outfit.item_ids), ClothingItem.user_id == user.id)}
            item_ids = [item_id for item_id in outfit.item_ids if item_id in present]
            if not item_ids:
                raise HTTPException(status_code=400, detail="That outfit has no clothes left")
            label = label or outfit.name
        else:
            item_ids = option.item_ids
        items = get_owned_items(db, user.id, item_ids)
        option_rows.append(PollOption(
            position=position,
            label=label,
            item_ids=[item.id for item in items],
            items_snapshot=[{"url": item.image_url, "category": item.category} for item in items],
        ))

    signatures = [tuple(sorted(row.item_ids)) for row in option_rows]
    if len(set(signatures)) != len(signatures):
        raise HTTPException(status_code=400, detail="Each option needs a different outfit")

    poll = Poll(user_id=user.id, token=new_token(), question=body.question, status="open",
                expires_at=now() + timedelta(hours=body.expires_in_hours), options=option_rows)
    db.add(poll)
    db.commit()
    db.refresh(poll)
    return owner_view(db, poll)


@router.get("/polls")
def list_polls(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    polls = db.query(Poll).filter(Poll.user_id == user.id).order_by(Poll.id.desc()).limit(50).all()
    return {"results": [owner_view(db, poll, include_comments=False) for poll in polls]}


@router.get("/polls/{poll_id}")
def get_poll(poll_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return owner_view(db, get_own_poll(db, user, poll_id))


@router.post("/polls/{poll_id}/close")
def close_poll(poll_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    poll = get_own_poll(db, user, poll_id)
    poll.status = "closed"
    db.commit()
    return owner_view(db, poll)


@router.delete("/polls/{poll_id}")
def delete_poll(poll_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    poll = get_own_poll(db, user, poll_id)
    db.delete(poll)
    db.commit()
    return {"deleted": True}


# ---------------------------------------------------------------------------
# Public voting page
# ---------------------------------------------------------------------------

def voter_hash(poll: Poll, voter_token: str | None) -> str | None:
    """Salted with the poll so the same browser can't be linked across polls."""
    if not voter_token:
        return None
    voter_token = voter_token.strip()
    if not 8 <= len(voter_token) <= 128:
        raise HTTPException(status_code=400, detail="Invalid voter token")
    return hash_token(f"{poll.token}:{voter_token}")


def public_poll(db: Session, token: str) -> Poll:
    poll = db.query(Poll).filter(Poll.token == token).first() if 16 <= len(token) <= 64 else None
    if poll is None:
        raise HTTPException(status_code=404, detail="Poll not found")
    return poll


def public_view(db: Session, poll: Poll, hashed: str | None) -> dict:
    mine = db.query(PollVote).filter(PollVote.poll_id == poll.id, PollVote.voter_hash == hashed).first() if hashed else None
    state = poll_state(poll)
    position_for = {option.id: option.position for option in poll.options}
    view = {
        "question": poll.question,
        "status": state,
        "expires_at": poll.expires_at,
        "options": [{"position": option.position, "label": option.label,
                     "items": [{"url": snap.get("url"), "category": snap.get("category")} for snap in option.items_snapshot]}
                    for option in poll.options],
        "my_vote": position_for.get(mine.option_id) if mine else None,
        "results": None,
        "total_votes": None,
    }
    # Results only after voting or once voting has ended, so early votes don't sway later ones
    if mine or state != "open":
        rows, total = results(poll, vote_counts(db, poll))
        view["results"] = rows
        view["total_votes"] = total
    return view


@public_router.get("/polls/{token}")
def view_public_poll(token: str, request: Request, db: Session = Depends(get_db),
                     x_voter_token: str | None = Header(default=None)):
    enforce(f"poll-view:{client_ip(request)}", 120)
    poll = public_poll(db, token)
    return public_view(db, poll, voter_hash(poll, x_voter_token))


@public_router.post("/polls/{token}/vote")
def vote(token: str, body: VoteIn, request: Request, db: Session = Depends(get_db),
         x_voter_token: str | None = Header(default=None)):
    ip = client_ip(request)
    enforce(f"poll-vote-ip:{ip}", 30)
    poll = public_poll(db, token)
    enforce(f"poll-vote:{poll.id}:{ip}", 20, 3600)
    hashed = voter_hash(poll, x_voter_token)
    if hashed is None:
        raise HTTPException(status_code=400, detail="Missing voter token")
    if poll_state(poll) != "open":
        raise HTTPException(status_code=410, detail="This poll has ended")
    option = next((option for option in poll.options if option.position == body.option), None)
    if option is None:
        raise HTTPException(status_code=400, detail="Unknown option")

    comment = (body.comment or "").strip() or None
    first_vote = db.query(PollVote.id).filter(PollVote.poll_id == poll.id).first() is None
    db.add(PollVote(poll_id=poll.id, option_id=option.id, voter_hash=hashed, comment=comment))
    if first_vote:
        notify(db, poll.user_id, "poll_result", "Your first vote is in",
               f'Someone voted on "{poll.question}".', f"/polls?poll={poll.id}")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You've already voted on this poll")
    return public_view(db, poll, hashed)
