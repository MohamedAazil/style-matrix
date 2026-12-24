from sqlalchemy import Boolean, Column, Date, ForeignKey, Integer, String, Float, DateTime, JSON, Text, UniqueConstraint, func
from .database import Base
from pgvector.sqlalchemy import Vector
from datetime import datetime, timezone
from sqlalchemy.orm import relationship


def utcnow():
    return datetime.now(timezone.utc)


def owned(name, **kwargs):
    """A User relationship to rows that go when the user is deleted."""
    return relationship(name, back_populates="user", cascade="all, delete-orphan", **kwargs)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, nullable=False, unique=True)  # external ID

    clothing_items = relationship(
        "ClothingItem",
        back_populates="user",
        cascade="all, delete-orphan"
    )

    feedbacks = relationship(
        "Feedback",
        back_populates="user",
        cascade="all, delete-orphan"
    )

    wear_events = relationship(
        "WearEvent",
        back_populates="user",
        cascade="all, delete-orphan"
    )

    saved_outfits = relationship(
        "SavedOutfit",
        back_populates="user",
        cascade="all, delete-orphan"
    )

    # --- Daily habit ---
    settings = owned("UserSettings", uselist=False)
    push_subscriptions = owned("PushSubscription")
    notifications = owned("Notification")
    calendar_connections = owned("CalendarConnection")
    calendar_events = owned("CalendarEvent")
    trips = owned("Trip")

    # --- Chat stylist and import ---
    chat_conversations = owned("ChatConversation")
    import_batches = owned("ImportBatch")

    # --- Vision ---
    body_photos = owned("BodyPhoto")
    tryon_jobs = owned("TryOnJob")
    selfie_logs = owned("SelfieLog")

    # --- Money ---
    subscription = owned("Subscription", uselist=False)
    checkout_sessions = owned("CheckoutSession")
    usage_counters = owned("UsageCounter")
    style_profiles = owned("StyleProfile")
    resale_listings = owned("ResaleListing")
    affiliate_clicks = owned("AffiliateClick")

    # --- Social ---
    polls = owned("Poll")
    public_profile = owned("PublicProfile", uselist=False)
    lookbook_entries = owned("LookbookEntry")
    stylist_profile = owned("Stylist", uselist=False)
    stylist_requests = relationship(
        "StylistRequest",
        back_populates="client",
        cascade="all, delete-orphan",
        foreign_keys="StylistRequest.client_user_id",
    )

    # --- Data moat ---
    taste_profile = owned("TasteProfile", uselist=False)
    organization = owned("Organization", uselist=False)
    api_keys = owned("ApiKey")


class ClothingItem(Base):
    __tablename__ = "clothing_items"

    last_worn_date = Column(DateTime(timezone=True), nullable=True)
    score = Column(Float, default=1.0)
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    image_url = Column(String)
    category = Column(String)
    price = Column(Float, nullable=True)

    user_id = Column(Integer, ForeignKey("users.id"))   # INTEGER FK
    user = relationship("User", back_populates="clothing_items")

    embedding = Column(Vector(512))

    # Optional details, filled by order import or by editing an item
    color = Column(String, nullable=True)
    brand = Column(String, nullable=True)
    # "upload", "import" or "selfie"
    source = Column(String, nullable=True)
    purchased_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=True)
    # None, "listed" or "sold". Sold items leave the wardrobe and suggestions.
    resale_status = Column(String, nullable=True)
    sold_at = Column(DateTime(timezone=True), nullable=True)


class Feedback(Base):
    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True)

    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)  # INTEGER FK
    user = relationship("User", back_populates="feedbacks")

    items = Column(JSON, nullable=True)
    interaction_type = Column(String, nullable=False)
    reward = Column(Float, nullable=False)
    weather = Column(String, nullable=True)
    occasion = Column(String, nullable=True)
    time_of_day = Column(String, nullable=True)
    predicted_score = Column(Float, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class WearEvent(Base):
    """One item worn at one time. Items worn together share an outfit_key."""
    __tablename__ = "wear_events"

    id = Column(Integer, primary_key=True)

    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    user = relationship("User", back_populates="wear_events")

    item_id = Column(Integer, ForeignKey("clothing_items.id", ondelete="CASCADE"), nullable=False, index=True)
    outfit_key = Column(String, nullable=False, index=True)
    worn_at = Column(DateTime(timezone=True), nullable=False)
    # Lets a mistaken "wear today" be undone without losing the earlier date
    previous_last_worn = Column(DateTime(timezone=True), nullable=True)


class SavedOutfit(Base):
    __tablename__ = "saved_outfits"

    id = Column(Integer, primary_key=True)

    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    user = relationship("User", back_populates="saved_outfits")

    name = Column(String, nullable=False)
    item_ids = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


# ---------------------------------------------------------------------------
# Daily habit: settings, notifications, calendar and trips
# ---------------------------------------------------------------------------

class UserSettings(Base):
    """One row per user for preferences that live on the server."""
    __tablename__ = "user_settings"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    user = relationship("User", back_populates="settings")

    # Morning outfit notification. notify_time is local "HH:MM" in `timezone` (IANA name)
    notify_enabled = Column(Boolean, nullable=False, default=False)
    notify_time = Column(String, nullable=False, default="07:30")
    timezone = Column(String, nullable=False, default="UTC")
    # The local date the morning notification was last sent, so it goes once a day
    last_notified_on = Column(Date, nullable=True)
    # Rough location for the forecast, about 1 km precision
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    location_name = Column(String, nullable=True)

    # Server-side copy of the "use my profile for suggestions" toggle
    personalization_enabled = Column(Boolean, nullable=False, default=True)
    # Unguessable part of the demo order-forwarding email address
    import_email_token = Column(String, nullable=True, unique=True)
    # Unguessable token for the public sustainability card
    impact_share_token = Column(String, nullable=True, unique=True)

    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PushSubscription(Base):
    """A browser's Web Push subscription (endpoint and keys from PushManager)."""
    __tablename__ = "push_subscriptions"
    __table_args__ = (UniqueConstraint("user_id", "endpoint", name="uq_push_subscriptions_user_endpoint"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="push_subscriptions")

    endpoint = Column(String, nullable=False)
    p256dh = Column(String, nullable=True)
    auth = Column(String, nullable=True)
    user_agent = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Notification(Base):
    """The in-app inbox. Every push that is sent is also stored here."""
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="notifications")

    # e.g. "morning_outfit", "event_reminder", "poll_result", "stylist_reply"
    kind = Column(String, nullable=False)
    title = Column(String, nullable=False)
    body = Column(Text, nullable=True)
    # Free-form payload, e.g. {"item_ids": [...], "url": "/notifications"}
    data = Column(JSON, nullable=True)
    # "push" when a push was attempted, "in_app" otherwise
    channel = Column(String, nullable=False, default="in_app")
    # Which push provider sent it and what it reported
    push_provider = Column(String, nullable=True)
    push_status = Column(String, nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    read_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class CalendarConnection(Base):
    __tablename__ = "calendar_connections"
    __table_args__ = (UniqueConstraint("user_id", "provider", name="uq_calendar_connections_user_provider"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="calendar_connections")

    # "google" or "outlook"
    provider = Column(String, nullable=False)
    account_email = Column(String, nullable=True)
    # "connected" or "error"
    status = Column(String, nullable=False, default="connected")
    # Real providers keep tokens here (encrypt them before production use). Mocks leave them empty.
    access_token = Column(Text, nullable=True)
    refresh_token = Column(Text, nullable=True)
    token_expires_at = Column(DateTime(timezone=True), nullable=True)
    connected_at = Column(DateTime(timezone=True), default=utcnow)
    last_synced_at = Column(DateTime(timezone=True), nullable=True)

    events = relationship("CalendarEvent", back_populates="connection", passive_deletes=True)


class CalendarEvent(Base):
    __tablename__ = "calendar_events"
    __table_args__ = (UniqueConstraint("user_id", "source", "external_id", name="uq_calendar_events_user_source_external"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="calendar_events")
    connection_id = Column(Integer, ForeignKey("calendar_connections.id", ondelete="CASCADE"), nullable=True)
    connection = relationship("CalendarConnection", back_populates="events")

    # "manual", "google" or "outlook"
    source = Column(String, nullable=False, default="manual")
    # The provider's event id; None for manual events
    external_id = Column(String, nullable=True)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    location = Column(String, nullable=True)
    starts_at = Column(DateTime(timezone=True), nullable=False, index=True)
    ends_at = Column(DateTime(timezone=True), nullable=True)
    all_day = Column(Boolean, nullable=False, default=False)

    # Classification, e.g. occasion "work" and dress_code "business casual"
    occasion = Column(String, nullable=True)
    dress_code = Column(String, nullable=True)
    # "llm" or "rules"
    classified_by = Column(String, nullable=True)

    # The outfit planned for the event
    planned_item_ids = Column(JSON, nullable=True)
    # "none", "suggested" or "accepted"
    plan_status = Column(String, nullable=False, default="none")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Trip(Base):
    __tablename__ = "trips"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="trips")

    destination = Column(String, nullable=False)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    # e.g. ["beach", "dinner", "hiking"]
    activities = Column(JSON, nullable=True)
    # Daily forecast: [{"date", "temp_max", "temp_min", "condition"}]
    forecast = Column(JSON, nullable=True)
    # The capsule: item ids chosen to mix and match
    capsule_item_ids = Column(JSON, nullable=True)
    # Day-by-day plan: [{"date", "activity", "item_ids"}]
    day_plans = Column(JSON, nullable=True)
    # Unguessable token for the read-only share link; None when not shared
    share_token = Column(String, nullable=True, unique=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    packing_items = relationship(
        "TripPackingItem",
        back_populates="trip",
        cascade="all, delete-orphan",
        order_by="TripPackingItem.position",
    )


class TripPackingItem(Base):
    """One line of a trip checklist: a wardrobe item or a free-text extra like "charger"."""
    __tablename__ = "trip_packing_items"

    id = Column(Integer, primary_key=True)
    trip_id = Column(Integer, ForeignKey("trips.id", ondelete="CASCADE"), nullable=False, index=True)
    trip = relationship("Trip", back_populates="packing_items")

    item_id = Column(Integer, ForeignKey("clothing_items.id", ondelete="CASCADE"), nullable=True)
    label = Column(String, nullable=False)
    packed = Column(Boolean, nullable=False, default=False)
    position = Column(Integer, nullable=False, default=0)


# ---------------------------------------------------------------------------
# Chat stylist and order import
# ---------------------------------------------------------------------------

class ChatConversation(Base):
    __tablename__ = "chat_conversations"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="chat_conversations")

    title = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    messages = relationship(
        "ChatMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatMessage.id",
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True)
    conversation_id = Column(Integer, ForeignKey("chat_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation = relationship("ChatConversation", back_populates="messages")

    # "user", "assistant" or "tool"
    role = Column(String, nullable=False)
    content = Column(Text, nullable=True)
    # Assistant tool calls: [{"id", "name", "arguments"}]
    tool_calls = Column(JSON, nullable=True)
    # For role "tool": the call this answers
    tool_call_id = Column(String, nullable=True)
    tool_name = Column(String, nullable=True)
    # Wardrobe items the message refers to, shown as thumbnails
    item_ids = Column(JSON, nullable=True)
    # Outfits the message suggests: [{"item_ids": [...], "score": ...}]
    outfits = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ImportBatch(Base):
    """One pasted email, uploaded screenshot or forwarded message, and what was found in it."""
    __tablename__ = "import_batches"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="import_batches")

    # "email_text", "screenshot" or "forward"
    source = Column(String, nullable=False)
    raw_text = Column(Text, nullable=True)
    image_url = Column(String, nullable=True)
    store = Column(String, nullable=True)
    # "review", "confirmed" or "discarded"
    status = Column(String, nullable=False, default="review")
    # "llm" or "rules"
    extracted_by = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    candidates = relationship(
        "ImportCandidate",
        back_populates="batch",
        cascade="all, delete-orphan",
        order_by="ImportCandidate.id",
    )


class ImportCandidate(Base):
    __tablename__ = "import_candidates"

    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    batch = relationship("ImportBatch", back_populates="candidates")

    name = Column(String, nullable=False)
    # Classifier category index as in outfit_rules; None until chosen
    category = Column(Integer, nullable=True)
    color = Column(String, nullable=True)
    brand = Column(String, nullable=True)
    price = Column(Float, nullable=True)
    currency = Column(String, nullable=True)
    store = Column(String, nullable=True)
    image_url = Column(String, nullable=True)
    selected = Column(Boolean, nullable=False, default=True)
    created_item_id = Column(Integer, ForeignKey("clothing_items.id", ondelete="SET NULL"), nullable=True)


# ---------------------------------------------------------------------------
# Vision: try-on and selfie logging
# ---------------------------------------------------------------------------

class BodyPhoto(Base):
    __tablename__ = "body_photos"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="body_photos")

    image_url = Column(String, nullable=False)
    is_default = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class TryOnJob(Base):
    __tablename__ = "tryon_jobs"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="tryon_jobs")

    body_photo_id = Column(Integer, ForeignKey("body_photos.id", ondelete="SET NULL"), nullable=True)
    saved_outfit_id = Column(Integer, ForeignKey("saved_outfits.id", ondelete="SET NULL"), nullable=True)
    person_image_url = Column(String, nullable=False)
    item_ids = Column(JSON, nullable=False)
    provider = Column(String, nullable=True)
    external_id = Column(String, nullable=True)
    # "queued", "processing", "succeeded", "failed" or "not_configured"
    status = Column(String, nullable=False, default="queued")
    result_url = Column(String, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SelfieLog(Base):
    """An outfit photo matched against the wardrobe, then confirmed as worn."""
    __tablename__ = "selfie_logs"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="selfie_logs")

    image_url = Column(String, nullable=True)
    # Candidates per region: {"upper": [{"item_id", "confidence"}], ...}
    matches = Column(JSON, nullable=True)
    confirmed_item_ids = Column(JSON, nullable=True)
    # The wear_events outfit_key once confirmed
    outfit_key = Column(String, nullable=True)
    # "pending", "confirmed" or "discarded"
    status = Column(String, nullable=False, default="pending")
    created_at = Column(DateTime(timezone=True), default=utcnow)


# ---------------------------------------------------------------------------
# Money: plans, usage, style profiles, resale and affiliate clicks
# ---------------------------------------------------------------------------

class Subscription(Base):
    """A user's plan. No row means the free plan."""
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    user = relationship("User", back_populates="subscription")

    # "free" or "pro"
    plan = Column(String, nullable=False, default="free")
    # "active", "canceled" or "past_due"
    status = Column(String, nullable=False, default="active")
    provider = Column(String, nullable=True)
    provider_customer_id = Column(String, nullable=True)
    provider_subscription_id = Column(String, nullable=True)
    current_period_end = Column(DateTime(timezone=True), nullable=True)
    cancel_at_period_end = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class CheckoutSession(Base):
    __tablename__ = "checkout_sessions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="checkout_sessions")

    # The payment provider's session id
    session_id = Column(String, nullable=False, unique=True)
    plan = Column(String, nullable=False)
    # "open", "completed" or "expired"
    status = Column(String, nullable=False, default="open")
    url = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class BillingEvent(Base):
    """Webhook events already handled, so a retried delivery is not applied twice."""
    __tablename__ = "billing_events"

    id = Column(Integer, primary_key=True)
    provider = Column(String, nullable=False)
    event_id = Column(String, nullable=False, unique=True)
    event_type = Column(String, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    payload = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class UsageCounter(Base):
    __tablename__ = "usage_counters"
    __table_args__ = (UniqueConstraint("user_id", "metric", "period", name="uq_usage_counters_user_metric_period"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="usage_counters")

    # e.g. "tryons", "chat_messages"
    metric = Column(String, nullable=False)
    # "2026-12" for monthly limits, "2026-12-24" for daily ones
    period = Column(String, nullable=False)
    count = Column(Integer, nullable=False, default=0)


class StyleProfile(Base):
    """A named style context like "Work" or "Weekend" that biases suggestions."""
    __tablename__ = "style_profiles"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="style_profiles")

    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ResaleListing(Base):
    __tablename__ = "resale_listings"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="resale_listings")
    item_id = Column(Integer, ForeignKey("clothing_items.id", ondelete="CASCADE"), nullable=False, index=True)

    # "ebay", "vinted" or "depop"
    platform = Column(String, nullable=False)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    suggested_price = Column(Float, nullable=True)
    price = Column(Float, nullable=True)
    currency = Column(String, nullable=False, default="USD")
    # "draft", "listed", "sold" or "withdrawn"
    status = Column(String, nullable=False, default="draft")
    external_id = Column(String, nullable=True)
    external_url = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    sold_at = Column(DateTime(timezone=True), nullable=True)


class AffiliateClick(Base):
    __tablename__ = "affiliate_clicks"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    user = relationship("User", back_populates="affiliate_clicks")

    product_id = Column(String, nullable=False)
    merchant = Column(String, nullable=True)
    price = Column(Float, nullable=True)
    # Where the link was shown, e.g. "gap_analysis"
    placement = Column(String, nullable=True)
    url = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# Social: polls, public profiles, lookbook and stylists
# ---------------------------------------------------------------------------

class Poll(Base):
    __tablename__ = "polls"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="polls")

    # Unguessable token in the public link
    token = Column(String, nullable=False, unique=True)
    question = Column(String, nullable=False)
    # "open" or "closed"
    status = Column(String, nullable=False, default="open")
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    options = relationship("PollOption", back_populates="poll", cascade="all, delete-orphan", order_by="PollOption.position")
    votes = relationship("PollVote", back_populates="poll", cascade="all, delete-orphan")


class PollOption(Base):
    __tablename__ = "poll_options"

    id = Column(Integer, primary_key=True)
    poll_id = Column(Integer, ForeignKey("polls.id", ondelete="CASCADE"), nullable=False, index=True)
    poll = relationship("Poll", back_populates="options")

    position = Column(Integer, nullable=False, default=0)
    label = Column(String, nullable=True)
    # Owner-only: the wardrobe items in this option
    item_ids = Column(JSON, nullable=False)
    # Public snapshot: [{"url", "category"}] and nothing else
    items_snapshot = Column(JSON, nullable=False)


class PollVote(Base):
    __tablename__ = "poll_votes"
    __table_args__ = (UniqueConstraint("poll_id", "voter_hash", name="uq_poll_votes_poll_voter"),)

    id = Column(Integer, primary_key=True)
    poll_id = Column(Integer, ForeignKey("polls.id", ondelete="CASCADE"), nullable=False, index=True)
    poll = relationship("Poll", back_populates="votes")
    option_id = Column(Integer, ForeignKey("poll_options.id", ondelete="CASCADE"), nullable=False)

    # Hash of the voter's browser token, never the token itself
    voter_hash = Column(String, nullable=False)
    comment = Column(String(280), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class PublicProfile(Base):
    """Opt-in public presence. Everything here is off until the user turns it on."""
    __tablename__ = "public_profiles"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    user = relationship("User", back_populates="public_profile")

    handle = Column(String, nullable=False, unique=True)
    display_name = Column(String, nullable=True)
    bio = Column(String(500), nullable=True)
    avatar_url = Column(String, nullable=True)
    is_public = Column(Boolean, nullable=False, default=False)
    # Whether others can find this profile as a style twin
    show_in_twins = Column(Boolean, nullable=False, default=False)
    # Average wardrobe embedding, refreshed when the wardrobe changes
    style_embedding = Column(Vector(512), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class LookbookEntry(Base):
    __tablename__ = "lookbook_entries"
    __table_args__ = (UniqueConstraint("user_id", "saved_outfit_id", name="uq_lookbook_entries_user_outfit"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="lookbook_entries")
    saved_outfit_id = Column(Integer, ForeignKey("saved_outfits.id", ondelete="CASCADE"), nullable=False)

    caption = Column(String(280), nullable=True)
    position = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Stylist(Base):
    """A stylist on the marketplace. Demo stylists have no user; real ones link to theirs."""
    __tablename__ = "stylists"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, unique=True)
    user = relationship("User", back_populates="stylist_profile")

    name = Column(String, nullable=False)
    headline = Column(String, nullable=True)
    bio = Column(Text, nullable=True)
    avatar_url = Column(String, nullable=True)
    specialties = Column(JSON, nullable=True)
    price_cents = Column(Integer, nullable=False)
    currency = Column(String, nullable=False, default="USD")
    rating = Column(Float, nullable=True)
    review_count = Column(Integer, nullable=False, default=0)
    is_demo = Column(Boolean, nullable=False, default=False)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    requests = relationship("StylistRequest", back_populates="stylist", passive_deletes=True)


class StylistRequest(Base):
    __tablename__ = "stylist_requests"

    id = Column(Integer, primary_key=True)
    client_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    client = relationship("User", back_populates="stylist_requests", foreign_keys=[client_user_id])
    stylist_id = Column(Integer, ForeignKey("stylists.id", ondelete="CASCADE"), nullable=False, index=True)
    stylist = relationship("Stylist", back_populates="requests")

    # The client's items the stylist may see
    item_ids = Column(JSON, nullable=False)
    goals = Column(Text, nullable=True)
    # "pending_payment", "paid", "in_review", "completed" or "canceled"
    status = Column(String, nullable=False, default="pending_payment")
    price_cents = Column(Integer, nullable=False)
    platform_fee_cents = Column(Integer, nullable=False, default=0)
    currency = Column(String, nullable=False, default="USD")
    payment_reference = Column(String, nullable=True)
    # The stylist's reply
    notes = Column(Text, nullable=True)
    # [{"name", "item_ids"}], built only from item_ids above
    recommended_outfits = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# Data moat: taste model and the B2B API
# ---------------------------------------------------------------------------

class TasteProfile(Base):
    __tablename__ = "taste_profiles"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    user = relationship("User", back_populates="taste_profile")

    # Preference direction in FashionCLIP space (liked centroid minus disliked)
    vector = Column(Vector(512), nullable=True)
    # {"17": 0.4, "25": -0.1, ...} keyed by category
    category_affinity = Column(JSON, nullable=True)
    color_affinity = Column(JSON, nullable=True)
    positive_count = Column(Integer, nullable=False, default=0)
    negative_count = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Organization(Base):
    """A user's developer organization for the B2B API. One per user."""
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    user = relationship("User", back_populates="organization")

    name = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ApiKey(Base):
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = relationship("User", back_populates="api_keys")
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True)

    name = Column(String, nullable=False)
    # The first characters of the key, safe to show, e.g. "sm_live_ab12"
    prefix = Column(String, nullable=False)
    # SHA-256 of the full key. The key itself is shown once and never stored.
    key_hash = Column(String, nullable=False, unique=True)
    rate_limit_per_minute = Column(Integer, nullable=False, default=60)
    monthly_quota = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    usage = relationship("ApiUsage", back_populates="api_key", cascade="all, delete-orphan", passive_deletes=True)


class ApiUsage(Base):
    __tablename__ = "api_usage"

    id = Column(Integer, primary_key=True)
    api_key_id = Column(Integer, ForeignKey("api_keys.id", ondelete="CASCADE"), nullable=False, index=True)
    api_key = relationship("ApiKey", back_populates="usage")

    endpoint = Column(String, nullable=False)
    status_code = Column(Integer, nullable=False)
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
