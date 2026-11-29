from flask_socketio import SocketIO, emit, join_room
from email.message import EmailMessage
import os
import hashlib
import shutil
import socket
import smtplib
import ssl
import uuid
import re
from datetime import date, datetime, timedelta, timezone

from flask import (
    Flask, render_template, request, redirect, session, flash, abort, url_for, jsonify, send_from_directory
)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func, inspect, or_, text, update
from sqlalchemy.exc import IntegrityError
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__, instance_path=os.environ.get("CHATTI_INSTANCE_PATH"))
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("CHATTI_DATABASE_URI", "sqlite:///chatti.db")
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev")
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)
app.config["MAIL_SERVER"] = os.environ.get("MAIL_SERVER")
app.config["MAIL_PORT"] = int(os.environ.get("MAIL_PORT", "587"))
app.config["MAIL_USERNAME"] = os.environ.get("MAIL_USERNAME")
app.config["MAIL_PASSWORD"] = os.environ.get("MAIL_PASSWORD")
app.config["MAIL_DEFAULT_SENDER"] = os.environ.get("MAIL_DEFAULT_SENDER")
app.config["MAIL_USE_TLS"] = os.environ.get("MAIL_USE_TLS", "true").lower() == "true"
app.config["MAIL_USE_SSL"] = os.environ.get("MAIL_USE_SSL", "false").lower() == "true"

db = SQLAlchemy(app)

socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

MAX_MESSAGE_LEN = 2000
MAX_PROFILE_IMAGE_BYTES = 3 * 1024 * 1024
MAX_STATUS_MEDIA_BYTES = 25 * 1024 * 1024
RESET_TOKEN_MAX_AGE = 60 * 60
CHAT_THEMES = {
    # Each theme has separate light and dark colors so the global appearance
    # preference does not flatten the user's per-conversation color choice.
    "forest": {"label": "Rose & Midnight Plum", "bg": "#FBF5F8", "sent": "#A33F70", "received": "#FFFFFF", "accent": "#A33F70", "dark_bg": "#1E1525", "dark_sent": "#98456F", "dark_received": "#35243C", "dark_accent": "#EEA4C3"},
    "mint": {"label": "Lavender Mist", "bg": "#F6F0FF", "sent": "#6D28D9", "received": "#E9D5FF", "accent": "#7C3AED", "dark_bg": "#211936", "dark_sent": "#8B5CF6", "dark_received": "#382751", "dark_accent": "#A78BFA"},
    "ocean": {"label": "Electric Violet", "bg": "#FFFFFF", "sent": "#7C3AED", "received": "#DDD6FE", "accent": "#6D28D9", "dark_bg": "#0F0B1A", "dark_sent": "#7C3AED", "dark_received": "#2D2143", "dark_accent": "#A78BFA"},
    "sky": {"label": "Soft Lavender", "bg": "#F5F3FF", "sent": "#8B5CF6", "received": "#DDD6FE", "accent": "#7C3AED", "dark_bg": "#211936", "dark_sent": "#8B5CF6", "dark_received": "#3A2C53", "dark_accent": "#A78BFA"},
    "lavender": {"label": "Lavender Light", "bg": "#FCFBFF", "sent": "#A855F7", "received": "#F3E8FF", "accent": "#9333EA", "dark_bg": "#211936", "dark_sent": "#A855F7", "dark_received": "#39264F", "dark_accent": "#C084FC"},
    "rose": {"label": "Dusty Mauve", "bg": "#FBF7FA", "sent": "#8B5E83", "received": "#EFE3EC", "accent": "#8B5E83", "dark_bg": "#211936", "dark_sent": "#A8799F", "dark_received": "#3B293A", "dark_accent": "#C4A0BD"},
    "peach": {"label": "Bright White", "bg": "#FFFFFF", "sent": "#7C3AED", "received": "#F1F5F9", "accent": "#7C3AED", "dark_bg": "#1A1428", "dark_sent": "#7C3AED", "dark_received": "#2B2340", "dark_accent": "#A78BFA"},
    "sunshine": {"label": "Midnight Violet", "bg": "#F1EDFF", "sent": "#5B21B6", "received": "#DDD6FE", "accent": "#6D28D9", "dark_bg": "#0F0B1A", "dark_sent": "#6D28D9", "dark_received": "#2B1E42", "dark_accent": "#A78BFA"},
    "plum": {"label": "Rose Lavender", "bg": "#FFF7FC", "sent": "#9333EA", "received": "#FCE7F3", "accent": "#7C3AED", "dark_bg": "#211936", "dark_sent": "#A855F7", "dark_received": "#40263F", "dark_accent": "#D8B4FE"},
    "midnight": {"label": "Deep Purple", "bg": "#F5F0FF", "sent": "#5B21B6", "received": "#EDE9FE", "accent": "#6D28D9", "dark_bg": "#0F0B1A", "dark_sent": "#6D28D9", "dark_received": "#2D2143", "dark_accent": "#A78BFA"},
    "rose_pink": {"label": "Rose Pink", "bg": "#FFF0F5", "sent": "#E85D91", "received": "#FFE0EB", "accent": "#C93672", "text": "#51203A", "dark_bg": "#291521", "dark_sent": "#E85D91", "dark_received": "#48283A", "dark_accent": "#F07CA8", "dark_text": "#F7E7EF"},
}
STICKER_SEEDS = [
    ("Big laugh", "happy funny laugh lol", "😂", "Reactions"),
    ("Tears of joy", "funny laugh happy", "🤣", "Reactions"),
    ("Love you", "love heart affection", "🥰", "Love"),
    ("Heart eyes", "love crush cute", "😍", "Love"),
    ("Kiss", "love kiss greeting", "😘", "Love"),
    ("Crying", "sad cry tears", "😭", "Feelings"),
    ("Sad", "sad disappointed", "😢", "Feelings"),
    ("Happy", "happy smile yay", "😊", "Feelings"),
    ("Cool", "cool sunglasses awesome", "😎", "Reactions"),
    ("Thinking", "think unsure hmm", "🤔", "Reactions"),
    ("Hello", "hello hi greeting wave", "👋", "Greetings"),
    ("Good morning", "morning hello greeting", "🌞", "Greetings"),
    ("Thank you", "thanks gratitude please", "🙏", "Greetings"),
    ("Celebrate", "party celebration congrats", "🎉", "Celebrations"),
    ("Clap", "clapping bravo well done", "👏", "Celebrations"),
    ("Fire", "fire amazing hot", "🔥", "Reactions"),
    ("Butterfly", "cute nature chatti", "🦋", "Everyday"),
    ("Sending hugs", "hug comfort care", "🫂", "Everyday"),
    ("Please", "please hope fingers crossed", "🤞", "Everyday"),
    ("Good night", "night sleep moon", "🌙", "Greetings"),
]

# ======================
# ONLINE USERS
# ======================
# Each user can have several browser tabs/devices connected at once.
online_sessions = {}
chat_room_viewers = {}
group_room_viewers = {}
expiry_cleanup_started = False


def online_user_ids():
    return {uid for uid, sids in online_sessions.items() if sids}


def visible_online_user_ids(viewer_id=None):
    online_ids = online_user_ids()
    users = User.query.filter(User.id.in_(online_ids)).all() if online_ids else []
    return {user.id for user in users
            if user.id == viewer_id or user.show_online_status is not False}


def utcnow():
    """Naive UTC timestamp, without datetime.utcnow()'s 3.12 deprecation."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def message_expiry(retention, sent_at):
    durations = {"12h": timedelta(hours=12), "24h": timedelta(hours=24), "30d": timedelta(days=30)}
    duration = durations.get(retention or "off")
    return sent_at + duration if duration else None


def activity_label(user, online=False):
    if online:
        return "Active now"
    if not user or not user.last_active_at:
        return "Offline"
    seconds = max(0, int((utcnow() - user.last_active_at).total_seconds()))
    if seconds < 60:
        return "Last active just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"Last active {minutes} minute{'s' if minutes != 1 else ''} ago"
    hours = seconds // 3600
    if hours < 24:
        return f"Last active {hours} hour{'s' if hours != 1 else ''} ago"
    days = seconds // 86400
    if days < 14:
        return f"Last active {days} day{'s' if days != 1 else ''} ago"
    weeks = days // 7
    return f"Last active {weeks} week{'s' if weeks != 1 else ''} ago"


# ======================
# MODELS
# ======================
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=True)
    discoverable_by_email = db.Column(db.Boolean, nullable=True, default=True)
    password = db.Column(db.String(200), nullable=False)

    avatar_url = db.Column(db.String(255), nullable=True)
    full_name = db.Column(db.String(100), nullable=True)
    bio = db.Column(db.String(120), nullable=True)
    birthday = db.Column(db.Date, nullable=True)
    show_birthday = db.Column(db.Boolean, nullable=True, default=False)
    gender = db.Column(db.String(40), nullable=True)
    location = db.Column(db.String(120), nullable=True)
    interests = db.Column(db.String(300), nullable=True)
    occupation = db.Column(db.String(100), nullable=True)
    message_retention = db.Column(db.String(20), nullable=True, default="off")
    last_active_at = db.Column(db.DateTime, nullable=True)
    show_online_status = db.Column(db.Boolean, nullable=True, default=True)
    show_last_seen = db.Column(db.Boolean, nullable=True, default=True)
    show_read_receipts = db.Column(db.Boolean, nullable=True, default=True)
    show_friends = db.Column(db.Boolean, nullable=True, default=True)
    allow_messages_from = db.Column(db.String(20), nullable=True, default="friends")
    avatar_visibility = db.Column(db.String(20), nullable=True, default="everyone")
    notifications_enabled = db.Column(db.Boolean, nullable=True, default=True)
    default_chat_theme = db.Column(db.String(20), nullable=True, default="forest")
    appearance_mode = db.Column(db.String(10), nullable=True, default="dark")
    created_at = db.Column(db.DateTime, default=utcnow)


class Friendship(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    friend_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    status = db.Column(db.String(20), nullable=True)
    pending_message_count = db.Column(db.Integer, nullable=True, default=0)


class FriendStreak(db.Model):
    __tablename__ = "friend_streak"
    id = db.Column(db.Integer, primary_key=True)
    user_a_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    user_b_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    current_count = db.Column(db.Integer, nullable=False, default=0)
    best_count = db.Column(db.Integer, nullable=False, default=0)
    last_completed_on = db.Column(db.Date, nullable=True)
    updated_at = db.Column(db.DateTime, nullable=True)
    __table_args__ = (db.UniqueConstraint("user_a_id", "user_b_id", name="uq_friend_streak_pair"),)


class FriendStreakDay(db.Model):
    __tablename__ = "friend_streak_day"
    id = db.Column(db.Integer, primary_key=True)
    streak_id = db.Column(db.Integer, db.ForeignKey("friend_streak.id"), nullable=False)
    day = db.Column(db.Date, nullable=False)
    user_a_sent = db.Column(db.Boolean, nullable=False, default=False)
    user_b_sent = db.Column(db.Boolean, nullable=False, default=False)
    completed = db.Column(db.Boolean, nullable=False, default=False)
    __table_args__ = (db.UniqueConstraint("streak_id", "day", name="uq_friend_streak_day"),)


class UserBlock(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    blocker_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    blocked_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class ChatPreference(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    friend_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    theme = db.Column(db.String(20), nullable=True, default="forest")


class ConversationSetting(db.Model):
    """One authoritative row per direct conversation; changes use a version check."""
    id = db.Column(db.Integer, primary_key=True)
    user_a_id = db.Column(db.Integer, nullable=False)
    user_b_id = db.Column(db.Integer, nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=False)
    seconds = db.Column(db.Integer, nullable=False, default=30)  # Legacy column retained for safe upgrades.
    mode = db.Column(db.String(10), nullable=True, default="off")
    version = db.Column(db.Integer, nullable=False, default=0)
    confirmed_by = db.Column(db.Integer, nullable=True)
    __table_args__ = (db.UniqueConstraint("user_a_id", "user_b_id", name="uq_conversation_setting_pair"),)


class ConversationArchive(db.Model):
    """A per-user archive marker; it never deletes the underlying messages."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    peer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    __table_args__ = (db.UniqueConstraint("user_id", "peer_id", name="uq_conversation_archive_user_peer"),)


class ChatGroup(db.Model):
    __tablename__ = "chat_group"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class ChatGroupMember(db.Model):
    __tablename__ = "chat_group_member"
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey("chat_group.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="member")
    joined_at = db.Column(db.DateTime, default=utcnow)
    __table_args__ = (db.UniqueConstraint("group_id", "user_id", name="uq_chat_group_member_group_user"),)


class GroupMessage(db.Model):
    __tablename__ = "group_message"
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey("chat_group.id"), nullable=False)
    sender_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    content = db.Column(db.String(MAX_MESSAGE_LEN), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    edited_at = db.Column(db.DateTime, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=True)


class GroupMessageRead(db.Model):
    __tablename__ = "group_message_read"
    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey("group_message.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    read_at = db.Column(db.DateTime, default=utcnow)
    __table_args__ = (db.UniqueConstraint("message_id", "user_id", name="uq_group_message_read_message_user"),)


class GroupArchive(db.Model):
    __tablename__ = "group_archive"
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey("chat_group.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    __table_args__ = (db.UniqueConstraint("group_id", "user_id", name="uq_group_archive_group_user"),)


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    content = db.Column(db.Text, nullable=False)
    message_type = db.Column(db.String(20), nullable=True, default="text")
    timestamp = db.Column(db.DateTime, default=utcnow)
    edited_at = db.Column(db.DateTime, nullable=True)
    delivered_at = db.Column(db.DateTime, nullable=True)
    read_at = db.Column(db.DateTime, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=True)
    delete_after_seen = db.Column(db.Boolean, nullable=True, default=False)
    read_receipt_hidden = db.Column(db.Boolean, nullable=True, default=False)


class ChatPoll(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey("message.id"), nullable=False, unique=True)
    question = db.Column(db.String(200), nullable=False)


class ChatPollOption(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("chat_poll.id"), nullable=False)
    label = db.Column(db.String(100), nullable=False)


class ChatPollVote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("chat_poll.id"), nullable=False)
    option_id = db.Column(db.Integer, db.ForeignKey("chat_poll_option.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    __table_args__ = (db.UniqueConstraint("poll_id", "user_id", name="uq_chat_poll_vote_user"),)


def delete_chat_poll_for_message(message):
    poll = ChatPoll.query.filter_by(message_id=message.id).first()
    if not poll:
        return
    ChatPollVote.query.filter_by(poll_id=poll.id).delete(synchronize_session=False)
    ChatPollOption.query.filter_by(poll_id=poll.id).delete(synchronize_session=False)
    db.session.delete(poll)


class Sticker(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    name = db.Column(db.String(80), nullable=False)
    keywords = db.Column(db.String(255), nullable=False, default="")
    value = db.Column(db.String(255), nullable=False)  # emoji glyph or static image path
    sticker_type = db.Column(db.String(10), nullable=False, default="emoji")
    pack = db.Column(db.String(60), nullable=False, default="CHATTI Classics")
    is_active = db.Column(db.Boolean, nullable=True, default=True)
    created_at = db.Column(db.DateTime, default=utcnow)


class UserSticker(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    sticker_id = db.Column(db.Integer, db.ForeignKey("sticker.id"), nullable=False)
    favorite = db.Column(db.Boolean, nullable=False, default=False)
    recent_at = db.Column(db.DateTime, nullable=True)


class StickerShare(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sticker_id = db.Column(db.Integer, db.ForeignKey("sticker.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


class StickerReport(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sticker_id = db.Column(db.Integer, db.ForeignKey("sticker.id"), nullable=False)
    reporter_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    reason = db.Column(db.String(255), nullable=False, default="Inappropriate sticker")
    created_at = db.Column(db.DateTime, default=utcnow)


class Status(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    content = db.Column(db.String(500), nullable=False)
    media_url = db.Column(db.String(255), nullable=True)
    media_type = db.Column(db.String(10), nullable=True)
    background = db.Column(db.String(20), nullable=True, default="forest")
    text_style = db.Column(db.String(20), nullable=True, default="classic")
    # Legacy NULL values remain friends-only, so the new audience feature does
    # not accidentally expose older updates.
    audience = db.Column(db.String(20), nullable=True, default="friends")
    timestamp = db.Column(db.DateTime, default=utcnow)


class StatusAudience(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    status_id = db.Column(db.Integer, db.ForeignKey("status.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    __table_args__ = (db.UniqueConstraint("status_id", "user_id", name="uq_status_audience_status_user"),)


class StatusView(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    status_id = db.Column(db.Integer, db.ForeignKey("status.id"), nullable=False)
    viewer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    viewed_at = db.Column(db.DateTime, default=utcnow)
    __table_args__ = (db.UniqueConstraint("status_id", "viewer_id", name="uq_status_view_status_viewer"),)


class StatusReaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    status_id = db.Column(db.Integer, db.ForeignKey("status.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    reaction = db.Column(db.String(16), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    __table_args__ = (db.UniqueConstraint("status_id", "user_id", name="uq_status_reaction_status_user"),)


class StatusPoll(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    status_id = db.Column(db.Integer, db.ForeignKey("status.id"), nullable=False, unique=True)
    question = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class StatusPollOption(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("status_poll.id"), nullable=False)
    label = db.Column(db.String(100), nullable=False)
    position = db.Column(db.Integer, nullable=False, default=0)
    __table_args__ = (db.UniqueConstraint("poll_id", "position", name="uq_status_poll_option_position"),)


class StatusPollVote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey("status_poll.id"), nullable=False)
    option_id = db.Column(db.Integer, db.ForeignKey("status_poll_option.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    __table_args__ = (db.UniqueConstraint("poll_id", "user_id", name="uq_status_poll_vote_user"),)


class FeedPost(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    content = db.Column(db.Text, nullable=False, default="")
    media_url = db.Column(db.String(255), nullable=True)
    media_type = db.Column(db.String(10), nullable=True)
    # NULL on older rows is treated as friends-only to avoid exposing old posts.
    audience = db.Column(db.String(20), nullable=True, default="friends")
    created_at = db.Column(db.DateTime, default=utcnow)


class FeedPostAudience(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("feed_post.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    __table_args__ = (db.UniqueConstraint("post_id", "user_id", name="uq_feed_post_audience_post_user"),)


class FeedPostGroup(db.Model):
    __tablename__ = "feed_post_group"
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("feed_post.id"), nullable=False)
    group_id = db.Column(db.Integer, db.ForeignKey("chat_group.id"), nullable=False)
    __table_args__ = (db.UniqueConstraint("post_id", "group_id", name="uq_feed_post_group_post_group"),)


class PostMedia(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("feed_post.id"), nullable=False)
    media_url = db.Column(db.String(255), nullable=False)
    media_type = db.Column(db.String(10), nullable=False, default="image")
    position = db.Column(db.Integer, nullable=False, default=0)


class FeedComment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("feed_post.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    content = db.Column(db.String(1000), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class FeedReaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("feed_post.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    reaction = db.Column(db.String(20), nullable=False, default="like")
    created_at = db.Column(db.DateTime, default=utcnow)
    __table_args__ = (db.UniqueConstraint("post_id", "user_id", name="uq_feed_reaction_post_user"),)


class ProfessionalProfile(db.Model):
    """Career details and private CV metadata kept separate from social profile fields."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, unique=True)
    title = db.Column(db.String(140), nullable=True)
    skills = db.Column(db.String(2000), nullable=True)
    education = db.Column(db.Text, nullable=True)
    experience = db.Column(db.Text, nullable=True)
    portfolio_url = db.Column(db.String(500), nullable=True)
    github_url = db.Column(db.String(500), nullable=True)
    opportunity_interest = db.Column(db.String(500), nullable=True)
    cv_filename = db.Column(db.String(80), nullable=True)
    cv_original_name = db.Column(db.String(255), nullable=True)
    cv_kind = db.Column(db.String(10), nullable=True)
    visibility = db.Column(db.String(20), nullable=False, default="members")
    updated_at = db.Column(db.DateTime, nullable=True, default=utcnow)


class Opportunity(db.Model):
    """A common searchable record for jobs, projects, investment and freelance listings."""
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False, index=True)
    title = db.Column(db.String(180), nullable=False)
    organization = db.Column(db.String(180), nullable=True)
    description = db.Column(db.Text, nullable=False)
    problem = db.Column(db.Text, nullable=True)
    solution = db.Column(db.Text, nullable=True)
    skills = db.Column(db.String(2000), nullable=True)
    technologies = db.Column(db.String(1000), nullable=True)
    employment_type = db.Column(db.String(30), nullable=True)
    location = db.Column(db.String(160), nullable=True)
    salary_range = db.Column(db.String(120), nullable=True)
    deadline = db.Column(db.Date, nullable=True)
    application_instructions = db.Column(db.String(1000), nullable=True)
    category = db.Column(db.String(100), nullable=True)
    github_url = db.Column(db.String(500), nullable=True)
    live_url = db.Column(db.String(500), nullable=True)
    collaboration_type = db.Column(db.String(100), nullable=True)
    industry = db.Column(db.String(100), nullable=True)
    development_stage = db.Column(db.String(60), nullable=True)
    founder_info = db.Column(db.String(1000), nullable=True)
    funding_amount = db.Column(db.String(120), nullable=True)
    use_of_funds = db.Column(db.Text, nullable=True)
    business_model = db.Column(db.Text, nullable=True)
    pitch_filename = db.Column(db.String(80), nullable=True)
    pitch_original_name = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="open")
    is_verified = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=True, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=True, default=utcnow)


class OpportunityApplication(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunity.id"), nullable=False, index=True)
    applicant_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    cv_filename = db.Column(db.String(80), nullable=False)
    cv_original_name = db.Column(db.String(255), nullable=True)
    cover_note = db.Column(db.String(3000), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="submitted")
    created_at = db.Column(db.DateTime, nullable=True, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=True, default=utcnow)
    __table_args__ = (db.UniqueConstraint("opportunity_id", "applicant_id", name="uq_opportunity_application_person"),)


class OpportunityMedia(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunity.id"), nullable=False, index=True)
    filename = db.Column(db.String(80), nullable=False)
    media_type = db.Column(db.String(10), nullable=False, default="image")
    position = db.Column(db.Integer, nullable=False, default=0)


class OpportunityInterest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunity.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    note = db.Column(db.String(1000), nullable=True)
    created_at = db.Column(db.DateTime, nullable=True, default=utcnow)
    __table_args__ = (db.UniqueConstraint("opportunity_id", "user_id", name="uq_opportunity_interest_person"),)


class SavedOpportunity(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunity.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=True, default=utcnow)
    __table_args__ = (db.UniqueConstraint("opportunity_id", "user_id", name="uq_saved_opportunity_person"),)


class OpportunityLike(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunity.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=True, default=utcnow)
    __table_args__ = (db.UniqueConstraint("opportunity_id", "user_id", name="uq_opportunity_like_person"),)


class OpportunityComment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunity.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    content = db.Column(db.String(1500), nullable=False)
    created_at = db.Column(db.DateTime, nullable=True, default=utcnow)


class AIUsage(db.Model):
    """Quota accounting without storing any prompt or conversation content."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    action = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)


# ======================
# HELPERS
# ======================
def ensure_schema():
    """Bring an existing database up to date with the models.

    `db.create_all()` only creates missing *tables* -- it never adds columns to
    a table that already exists. So an older chatti.db keeps its old shape and
    every query dies with "no such column: user.<field>". Fill in the missing
    columns here, then create any tables that were absent altogether.

    Returns the list of "<table>.<column>" names it had to add.
    """
    db.create_all()

    inspector = inspect(db.engine)
    dialect = db.engine.dialect
    added = []

    for model in db.Model.__subclasses__():
        table = model.__tablename__

        if table not in inspector.get_table_names():
            continue

        existing = {c["name"] for c in inspector.get_columns(table)}

        for column in model.__table__.columns:
            if column.name in existing:
                continue

            # SQLite can only ADD COLUMN if it is nullable or has a constant
            # default. Every column we add here is nullable, so this is safe.
            col_type = column.type.compile(dialect=dialect)

            db.session.execute(
                text(f'ALTER TABLE "{table}" ADD COLUMN "{column.name}" {col_type}')
            )
            added.append(f"{table}.{column.name}")

    # Additive migration: preserve the existing shared on/off choice.
    if "conversation_setting" in inspector.get_table_names():
        db.session.execute(text("UPDATE conversation_setting SET mode = CASE WHEN enabled = 1 THEN 'seen' ELSE 'off' END WHERE mode IS NULL"))

    # Older CHATTI databases predate the per-user reaction constraint. Keep
    # the most recently selected reaction for each pair before adding the
    # unique index, preserving the intended one-reaction-per-person behavior.
    if "feed_reaction" in inspector.get_table_names():
        duplicate_sets = db.session.query(
            FeedReaction.post_id, FeedReaction.user_id, func.count(FeedReaction.id)
        ).group_by(FeedReaction.post_id, FeedReaction.user_id).having(func.count(FeedReaction.id) > 1).all()
        for post_id, user_id, _count in duplicate_sets:
            rows = FeedReaction.query.filter_by(post_id=post_id, user_id=user_id).order_by(
                FeedReaction.created_at.desc(), FeedReaction.id.desc()
            ).all()
            for duplicate in rows[1:]:
                db.session.delete(duplicate)
        db.session.flush()
        db.session.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_feed_reaction_post_user "
            "ON feed_reaction (post_id, user_id)"
        ))

    # Enforce case-insensitive uniqueness for new identities without deleting
    # legacy accounts. If old data already contains conflicts, preserve it and
    # let authentication reject ambiguous addresses while signup checks remain
    # authoritative for new accounts.
    if "user" in inspector.get_table_names():
        duplicate_emails = db.session.execute(text(
            "SELECT lower(email) FROM user WHERE email IS NOT NULL AND trim(email) <> '' "
            "GROUP BY lower(email) HAVING COUNT(*) > 1 LIMIT 1"
        )).first()
        if not duplicate_emails:
            db.session.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_email_casefold "
                "ON user (lower(email)) WHERE email IS NOT NULL AND trim(email) <> ''"
            ))
        duplicate_usernames = db.session.execute(text(
            "SELECT lower(username) FROM user WHERE username IS NOT NULL AND trim(username) <> '' "
            "GROUP BY lower(username) HAVING COUNT(*) > 1 LIMIT 1"
        )).first()
        if not duplicate_usernames:
            db.session.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_username_casefold "
                "ON user (lower(username)) WHERE username IS NOT NULL AND trim(username) <> ''"
            ))

    if "friendship" in inspector.get_table_names():
        duplicate_pairs = db.session.execute(text(
            "SELECT min(user_id, friend_id), max(user_id, friend_id) FROM friendship "
            "GROUP BY min(user_id, friend_id), max(user_id, friend_id) HAVING COUNT(*) > 1 LIMIT 1"
        )).first()
        # Keep legacy duplicate rows intact. Clean databases receive a canonical
        # pair index so concurrent requests cannot create reverse duplicates.
        if not duplicate_pairs:
            db.session.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_friendship_canonical_pair "
                "ON friendship (min(user_id, friend_id), max(user_id, friend_id))"
            ))

    db.session.commit()
    return added


def get_friends(uid):
    accepted = Friendship.query.filter(
        ((Friendship.user_id == uid) | (Friendship.friend_id == uid)) &
        (Friendship.status.is_(None) | (Friendship.status == "accepted"))
    ).all()
    return list(dict.fromkeys(row.friend_id if row.user_id == uid else row.user_id for row in accepted))


def groups_for_user(uid):
    memberships = ChatGroupMember.query.filter_by(user_id=uid).order_by(ChatGroupMember.joined_at).all()
    groups = [db.session.get(ChatGroup, row.group_id) for row in memberships]
    return [group for group in groups if group is not None]


def are_friends(a, b):
    if a is None or b is None or a == b:
        return False

    return Friendship.query.filter(
        (((Friendship.user_id == a) & (Friendship.friend_id == b)) |
         ((Friendship.user_id == b) & (Friendship.friend_id == a))) &
        (Friendship.status.is_(None) | (Friendship.status == "accepted"))
    ).first() is not None


def streak_pair_ids(first_id, second_id):
    return (min(first_id, second_id), max(first_id, second_id))


def friend_streak_payload(user_id, peer_id, now=None):
    """Return the UTC-day streak state for one accepted friend pair.

    A completed day stays active through the next UTC day. After that, the
    displayed current streak expires; history remains, and a later completed
    exchange starts a new streak at one.
    """
    now = now or utcnow()
    today = now.date()
    a_id, b_id = streak_pair_ids(user_id, peer_id)
    streak = FriendStreak.query.filter_by(user_a_id=a_id, user_b_id=b_id).first()
    if not streak:
        return {"peer_id": peer_id, "count": 0, "best_count": 0, "at_risk": False,
                "pending_today": False, "you_sent_today": False, "friend_sent_today": False}
    last_day = streak.last_completed_on
    elapsed_days = (today - last_day).days if last_day else None
    count = streak.current_count if elapsed_days is not None and 0 <= elapsed_days <= 1 else 0
    day = FriendStreakDay.query.filter_by(streak_id=streak.id, day=today).first()
    you_is_a = user_id == streak.user_a_id
    your_sent = bool(day and (day.user_a_sent if you_is_a else day.user_b_sent))
    peer_sent = bool(day and (day.user_b_sent if you_is_a else day.user_a_sent))
    return {"peer_id": peer_id, "count": count, "best_count": streak.best_count,
            "last_completed_on": last_day.isoformat() if last_day else None,
            "at_risk": bool(count and last_day == today - timedelta(days=1) and not (day and day.completed)),
            "pending_today": bool(day and not day.completed and (day.user_a_sent or day.user_b_sent)),
            "you_sent_today": your_sent, "friend_sent_today": peer_sent}


def record_friend_streak_message(sender_id, receiver_id, now=None):
    """Record one user-authored direct message for a UTC streak day.

    Repeated sends by the same person that day only set the same boolean. A
    day is counted once, after both people have each sent a qualifying message.
    """
    if sender_id == receiver_id or not are_friends(sender_id, receiver_id):
        return None
    now = now or utcnow()
    today = now.date()
    a_id, b_id = streak_pair_ids(sender_id, receiver_id)
    streak = FriendStreak.query.filter_by(user_a_id=a_id, user_b_id=b_id).first()
    if streak is None:
        streak = FriendStreak(user_a_id=a_id, user_b_id=b_id, current_count=0, best_count=0)
        db.session.add(streak)
        db.session.flush()
    day = FriendStreakDay.query.filter_by(streak_id=streak.id, day=today).first()
    if day is None:
        day = FriendStreakDay(streak_id=streak.id, day=today)
        db.session.add(day)
    if sender_id == a_id:
        day.user_a_sent = True
    else:
        day.user_b_sent = True
    if day.user_a_sent and day.user_b_sent and not day.completed:
        streak.current_count = (streak.current_count + 1
                                if streak.last_completed_on == today - timedelta(days=1) else 1)
        streak.best_count = max(streak.best_count, streak.current_count)
        streak.last_completed_on = today
        day.completed = True
    streak.updated_at = now
    db.session.commit()
    for uid, peer in ((sender_id, receiver_id), (receiver_id, sender_id)):
        socketio.emit("friend_streak_update", friend_streak_payload(uid, peer, now), to=f"user_{uid}")
    return friend_streak_payload(sender_id, receiver_id, now)


def friend_streaks_for_user(user_id, peer_ids, now=None):
    now = now or utcnow()
    result = {}
    for peer_id in peer_ids:
        result[peer_id] = friend_streak_payload(user_id, peer_id, now)
    return result


def can_view_feed_post(viewer_id, post):
    """Enforce post audiences for every feed interaction and listing."""
    if not viewer_id or not post or is_blocked(viewer_id, post.user_id):
        return False
    if viewer_id == post.user_id:
        return True
    audience = post.audience or "friends"  # safe default for legacy records
    if audience == "public":
        return True
    if audience == "friends":
        return are_friends(viewer_id, post.user_id)
    if audience == "selected":
        return FeedPostAudience.query.filter_by(post_id=post.id, user_id=viewer_id).first() is not None
    if audience == "group":
        relation = FeedPostGroup.query.filter_by(post_id=post.id).first()
        return bool(relation and is_group_member(viewer_id, relation.group_id))
    return False


def can_view_status(viewer_id, status):
    """Apply a status audience consistently to feeds, media, and interactions."""
    if not viewer_id or not status or is_blocked(viewer_id, status.user_id):
        return False
    if viewer_id == status.user_id:
        return True
    audience = status.audience or "friends"  # safe default for legacy updates
    if audience == "everyone":
        return True
    if audience == "friends":
        return are_friends(viewer_id, status.user_id)
    if audience == "selected":
        return StatusAudience.query.filter_by(status_id=status.id, user_id=viewer_id).first() is not None
    return False


PENDING_REQUEST_MESSAGE_LIMIT = 3


def pending_friend_request(sender_id, receiver_id):
    """Return the unaccepted request that permits a limited DM from its sender."""
    return Friendship.query.filter_by(
        user_id=sender_id, friend_id=receiver_id, status="pending"
    ).first()


def pending_message_remaining(sender_id, receiver_id):
    request_row = pending_friend_request(sender_id, receiver_id)
    if request_row is None:
        return None
    return max(0, PENDING_REQUEST_MESSAGE_LIMIT - int(request_row.pending_message_count or 0))


def reserve_pending_message_slot(sender_id, receiver_id):
    """Atomically reserve a request-message slot in the same transaction as its message."""
    if not can_message(sender_id, receiver_id):
        return False, None

    request_row = pending_friend_request(sender_id, receiver_id)
    if request_row is None:
        return True, None

    request_id = request_row.id
    count = int(request_row.pending_message_count or 0)
    if count >= PENDING_REQUEST_MESSAGE_LIMIT:
        return False, 0

    result = db.session.execute(
        update(Friendship)
        .where(
            Friendship.id == request_id,
            Friendship.status == "pending",
            func.coalesce(Friendship.pending_message_count, 0) < PENDING_REQUEST_MESSAGE_LIMIT,
        )
        .values(pending_message_count=func.coalesce(Friendship.pending_message_count, 0) + 1)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 1:
        return True, PENDING_REQUEST_MESSAGE_LIMIT - count - 1

    # A concurrent accept removes the cap; a decline/cancel removes permission.
    db.session.expire_all()
    if can_message(sender_id, receiver_id) and pending_friend_request(sender_id, receiver_id) is None:
        return True, None
    return False, 0


def emit_pending_message_status(sender_id, receiver_id):
    db.session.expire_all()
    request_row = pending_friend_request(sender_id, receiver_id)
    if request_row:
        receiver = db.session.get(User, receiver_id)
        remaining = max(0, PENDING_REQUEST_MESSAGE_LIMIT - int(request_row.pending_message_count or 0))
        payload = {
            "friend_id": receiver_id, "recipient_name": receiver.username if receiver else "your friend",
            "remaining": remaining, "state": "pending",
        }
    elif are_friends(sender_id, receiver_id):
        payload = {"friend_id": receiver_id, "state": "accepted"}
    else:
        payload = {"friend_id": receiver_id, "state": "unavailable"}
    socketio.emit("pending_message_status", payload, to=f"user_{sender_id}")


def is_blocked(a, b):
    if a is None or b is None or a == b:
        return False
    return UserBlock.query.filter(
        ((UserBlock.blocker_id == a) & (UserBlock.blocked_id == b)) |
        ((UserBlock.blocker_id == b) & (UserBlock.blocked_id == a))
    ).first() is not None


def can_message(sender_id, receiver_id):
    if sender_id is None or receiver_id is None or sender_id == receiver_id or is_blocked(sender_id, receiver_id):
        return False
    receiver = db.session.get(User, receiver_id)
    if receiver is None or receiver.allow_messages_from == "nobody":
        return False
    return (receiver.allow_messages_from == "everyone" or are_friends(sender_id, receiver_id)
            or pending_friend_request(sender_id, receiver_id) is not None)


@app.template_global()
def can_view_profile_picture(user):
    if not user or not user.avatar_url:
        return False
    viewer_id = session.get("user_id")
    if viewer_id == user.id:
        return True
    if is_blocked(viewer_id, user.id):
        return False
    visibility = user.avatar_visibility or "everyone"
    if visibility == "everyone":
        return True
    if visibility == "friends":
        return are_friends(viewer_id, user.id)
    return False


@app.template_global()
def current_notifications_enabled():
    viewer_id = session.get("user_id")
    current = db.session.get(User, viewer_id) if viewer_id else None
    return bool(current and current.notifications_enabled is not False)


@app.template_global()
def current_appearance_mode():
    viewer_id = session.get("user_id")
    current = db.session.get(User, viewer_id) if viewer_id else None
    mode = current.appearance_mode if current else "dark"
    return mode if mode in {"light", "dark"} else "dark"


@app.template_global()
def static_asset_version(filename):
    """Return a content-change-sensitive URL version for local static assets."""
    safe_name = os.path.basename(filename or "")
    asset_path = os.path.join(app.static_folder, safe_name)
    try:
        return os.stat(asset_path).st_mtime_ns
    except OSError:
        return 0


@app.template_global()
def current_unread_count():
    uid = session.get("user_id")
    if uid is None:
        return 0
    now = utcnow()
    available = (Message.expires_at.is_(None) | (Message.expires_at > now))
    direct = Message.query.filter_by(receiver_id=uid, read_at=None).filter(available, or_(Message.message_type.is_(None), Message.message_type != "system")).count()
    group_memberships = ChatGroupMember.query.filter_by(user_id=uid).all()
    return direct + sum(group_unread_count(uid, row.group_id) for row in group_memberships)


def is_group_member(user_id, group_id):
    return bool(user_id is not None and group_id is not None and
                ChatGroupMember.query.filter_by(user_id=user_id, group_id=group_id).first())


def group_unread_count(user_id, group_id):
    if not is_group_member(user_id, group_id):
        return 0
    read_ids = db.session.query(GroupMessageRead.message_id).filter_by(user_id=user_id)
    return GroupMessage.query.filter(
        GroupMessage.group_id == group_id,
        GroupMessage.sender_id != user_id,
        GroupMessage.expires_at.is_(None) | (GroupMessage.expires_at > utcnow()),
        ~GroupMessage.id.in_(read_ids),
    ).count()


def group_unread_total(user_id):
    memberships = ChatGroupMember.query.filter_by(user_id=user_id).all()
    return sum(group_unread_count(user_id, item.group_id) for item in memberships)


def emit_group_unread_count(user_id, group_id):
    socketio.emit("unread_count_update", {
        "total": unread_count_for(user_id) + group_unread_total(user_id),
        "group_id": group_id,
        "conversation": group_unread_count(user_id, group_id),
    }, to=f"user_{user_id}")


def room(a, b):
    return f"chat_{min(a, b)}_{max(a, b)}"


def notify_inbox(recipient_id, payload):
    socketio.emit("inbox_message", payload, to=f"user_{recipient_id}")
    emit_unread_count(recipient_id, payload.get("sender_id"))


def unread_count_for(user_id, peer_id=None):
    available = Message.expires_at.is_(None) | (Message.expires_at > utcnow())
    query = Message.query.filter_by(receiver_id=user_id, read_at=None).filter(available, or_(Message.message_type.is_(None), Message.message_type != "system"))
    if peer_id is not None:
        query = query.filter_by(sender_id=peer_id)
    return query.count()


def emit_unread_count(user_id, peer_id=None):
    socketio.emit("unread_count_update", {
        "total": unread_count_for(user_id) + group_unread_total(user_id),
        "peer_id": peer_id,
        "conversation": unread_count_for(user_id, peer_id) if peer_id is not None else None,
    }, to=f"user_{user_id}")


def mark_message_delivery(message, recipient_id, recipient, room_name, now=None):
    # Delivery means a connected client, never proof that content was viewed.
    if online_sessions.get(recipient_id):
        message.delivered_at = message.delivered_at or now or utcnow()
    return False


def conversation_setting(uid, fid):
    a, b = sorted((uid, fid))
    row = ConversationSetting.query.filter_by(user_a_id=a, user_b_id=b).first()
    if row is None:
        row = ConversationSetting(user_a_id=a, user_b_id=b)
        db.session.add(row)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            row = ConversationSetting.query.filter_by(user_a_id=a, user_b_id=b).one()
    return row


TIMER_LABELS = {"seen": "Delete Immediately After Viewing", "24h": "Delete After 24 Hours",
                "30d": "Delete After 30 Days", "off": "Delete Off"}


def setting_payload(row):
    mode = row.mode or ("seen" if row.enabled else "off")
    return {"mode": mode, "label": TIMER_LABELS[mode], "enabled": mode != "off",
            "version": row.version, "confirmed_by": row.confirmed_by}


def conversation_retention(uid, fid):
    return setting_payload(conversation_setting(uid, fid))["mode"]


def message_available(message):
    return bool(message and (not message.expires_at or message.expires_at > utcnow()))


@app.route("/chat/<int:fid>/viewing", methods=["GET", "POST"])
def chat_viewing_setting(fid):
    uid = session.get("user_id")
    if not uid:
        return jsonify(ok=False), 401
    if not (can_message(uid, fid) or can_message(fid, uid)):
        return jsonify(ok=False), 403
    row = conversation_setting(uid, fid)
    if request.method == "GET":
        return jsonify(ok=True, setting=setting_payload(row))
    data = request.get_json(silent=True) or {}
    action = data.get("action", "set")
    current = setting_payload(row)["mode"]
    mode = data.get("mode", current if action == "keep" else "seen" if action == "enable" else "off" if action == "disable" else None)
    if action not in {"set", "enable", "disable", "keep"} or mode not in TIMER_LABELS:
        return jsonify(ok=False, error="Choose a valid disappearing-message timer"), 400
    if type(data.get("version")) is not int or data["version"] != row.version:
        return jsonify(ok=False, error="Timer changed. Review the current setting.", setting=setting_payload(row)), 409
    if action == "keep" and (current == "off" or mode != current):
        return jsonify(ok=False, error="Review and save the new timer instead.", setting=setting_payload(row)), 409
    changed = mode != current
    confirmed = action == "keep" and row.confirmed_by is None
    if not changed and not confirmed and action == "keep":
        return jsonify(ok=True, setting=setting_payload(row))
    count = ConversationSetting.query.filter_by(id=row.id, version=row.version).update({
        "mode": mode, "enabled": mode != "off", "version": row.version + 1,
        "confirmed_by": uid if action == "keep" else None if changed else row.confirmed_by}, synchronize_session=False)
    if not count:
        db.session.rollback()
        db.session.refresh(row)
        return jsonify(ok=False, error="Timer changed. Try again.", setting=setting_payload(row)), 409
    now = utcnow()
    updates = []
    expired_ids = []
    if action != "keep":
        messages = Message.query.filter(
            ((Message.sender_id == uid) & (Message.receiver_id == fid)) |
            ((Message.sender_id == fid) & (Message.receiver_id == uid)),
            or_(Message.message_type.is_(None), Message.message_type != "system")
        ).all()
        for message in messages:
            # Expired content must never be revived by Off or a longer timer.
            if message.expires_at and message.expires_at <= now:
                expired_ids.append(message.id)
                continue
            deadline = (now if message.read_at else None) if mode == "seen" else message_expiry(mode, message.timestamp or now)
            after_seen = mode == "seen"
            if message.expires_at != deadline or bool(message.delete_after_seen) != after_seen:
                message.expires_at = deadline
                message.delete_after_seen = after_seen
                updates.append({"id": message.id, "expires_at": deadline.isoformat() + "Z" if deadline else None,
                                "delete_after_seen": after_seen})
            if deadline and deadline <= now:
                expired_ids.append(message.id)
    name = db.session.get(User, uid).username
    descriptions = {
        "seen": "Messages disappear immediately after the intended recipient views them. Already viewed messages are removed when saved.",
        "24h": "Messages disappear 24 hours after their original sending time, including existing messages.",
        "30d": "Messages disappear 30 days after their original sending time, including existing messages.",
        "off": "Unexpired messages remain until manually deleted. Expired messages are not restored."
    }
    if action == "keep":
        content = f"{name} kept {TIMER_LABELS[mode]} enabled. {descriptions[mode]}"
    elif changed:
        content = f"{name} changed the disappearing-message timer to {TIMER_LABELS[mode]}. {descriptions[mode]} Either person can change this setting."
    elif updates:
        content = f"{name} applied {TIMER_LABELS[mode]} to existing messages. {descriptions[mode]}"
    else:
        content = None
    notice = Message(sender_id=uid, receiver_id=fid, content=content, message_type="system") if content else None
    if notice:
        db.session.add(notice)
    db.session.commit()
    db.session.refresh(row)
    payload = {"setting": setting_payload(row), "notice": {"id": notice.id, "content": content} if notice else None,
               "messages": updates, "expired_ids": expired_ids}
    for user_id, peer in ((uid, fid), (fid, uid)):
        socketio.emit("viewing_setting", dict(payload, friend_id=peer), to=f"user_{user_id}")
    return jsonify(ok=True, **payload)



def socket_user():
    """The logged-in user id for the current socket, or None."""
    return session.get("user_id")


def peer_id(data):
    """The `friend_id` from a client payload, as an int, or None if bogus."""
    try:
        return int(data.get("friend_id"))
    except (TypeError, ValueError, AttributeError):
        return None


def valid_peer(data):
    """(uid, fid) if this socket may message `friend_id`, else (None, None)."""
    uid = socket_user()
    fid = peer_id(data)

    if uid is None or not can_message(uid, fid):
        return None, None

    return uid, fid


def valid_email(value):
    return bool(value and len(value) <= 254 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value))


def valid_username(value):
    return bool(value and re.fullmatch(r"[A-Za-z0-9]{3,50}", value))


def username_suggestions(value, exclude_id=None):
    base = re.sub(r"[^A-Za-z0-9_.]", "", (value or "").strip()) or "friend"
    base = base[:42]
    suggestions = []
    for suffix in ("1", "2", "3", "_", ".", "_1", ".1", "2026"):
        candidate = (base + suffix)[:50]
        if candidate.lower() != (value or "").lower() and not username_taken(candidate, exclude_id) and candidate not in suggestions:
            suggestions.append(candidate)
        if len(suggestions) == 4:
            break
    return suggestions


def username_taken(value, exclude_id=None):
    query = User.query.filter(func.lower(User.username) == value.lower())
    if exclude_id is not None:
        query = query.filter(User.id != exclude_id)
    return query.first() is not None


@app.before_request
def require_username_setup():
    uid = session.get("user_id")
    if uid is None or request.endpoint in {"username_setup", "logout", "static"}:
        return None
    user = db.session.get(User, uid)
    if user and not (user.username or "").strip():
        return redirect(url_for("username_setup"))
    return None


PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
PASSWORD_REQUIREMENTS = "Use 8–128 characters. Spaces, symbols, and passphrases are welcome."


def valid_new_password(value):
    return PASSWORD_MIN_LENGTH <= len(value) <= PASSWORD_MAX_LENGTH


def reset_serializer():
    return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="chatti-password-reset")


def send_password_reset_email(user, token):
    mail_server = app.config["MAIL_SERVER"]
    sender = app.config["MAIL_DEFAULT_SENDER"] or app.config["MAIL_USERNAME"]
    if not mail_server or not sender:
        app.logger.warning("Password reset requested but SMTP is not configured")
        return False
    if not app.config["SECRET_KEY"] or app.config["SECRET_KEY"] == "dev":
        app.logger.error("Password reset email blocked because SECRET_KEY is not configured securely")
        return False

    public_base_url = os.environ.get("APP_BASE_URL")
    if not public_base_url:
        app.logger.warning("Password reset requested but APP_BASE_URL is not configured")
        return False
    base_url = public_base_url.rstrip("/")
    reset_url = f"{base_url}{url_for('reset_password', token=token)}"
    message = EmailMessage()
    message["Subject"] = "Reset your CHATTI password"
    message["From"] = sender
    message["To"] = user.email
    message.set_content(
        "We received a request to reset your CHATTI password.\n\n"
        f"Use this link within one hour: {reset_url}\n\n"
        "If you did not request a password reset, you can ignore this email."
    )

    try:
        if app.config["MAIL_USE_SSL"]:
            with smtplib.SMTP_SSL(
                mail_server, app.config["MAIL_PORT"], timeout=10,
                context=ssl.create_default_context()
            ) as server:
                if app.config["MAIL_USERNAME"]:
                    server.login(app.config["MAIL_USERNAME"], app.config["MAIL_PASSWORD"] or "")
                server.send_message(message)
        else:
            with smtplib.SMTP(mail_server, app.config["MAIL_PORT"], timeout=10) as server:
                if app.config["MAIL_USE_TLS"]:
                    server.starttls(context=ssl.create_default_context())
                if app.config["MAIL_USERNAME"]:
                    server.login(app.config["MAIL_USERNAME"], app.config["MAIL_PASSWORD"] or "")
                server.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError):
        app.logger.exception("Unable to send a CHATTI password reset email")
        return False
    return True


# ======================
# ROUTES
# ======================
@app.route("/")
def home():
    if "user_id" not in session:
        return redirect("/login")
    uid = session["user_id"]
    posts = [post for post in FeedPost.query.order_by(FeedPost.created_at.desc()).all()
             if can_view_feed_post(uid, post)]
    friend_ids = get_friends(uid)
    feed_friends = User.query.filter(User.id.in_(friend_ids)).order_by(User.username).all() if friend_ids else []
    feed_groups = groups_for_user(uid)
    feed_items = []
    feed_reaction_options = [
        ("love", "Love", "❤️"), ("like", "Like", "👍"), ("funny", "Funny", "😂"),
        ("wow", "Wow", "😮"), ("sad", "Sad", "😢"), ("angry", "Angry", "😡"),
        ("fire", "Fire", "🔥"), ("applause", "Applause", "👏"), ("adore", "Adore", "🥰"),
        ("purple_heart", "Purple Heart", "💜"), ("celebrate", "Celebrate", "🎉"),
        ("thinking", "Thinking", "🤔"),
    ]
    for post in posts:
        author = db.session.get(User, post.user_id)
        attachment_rows = PostMedia.query.filter_by(post_id=post.id).order_by(PostMedia.position, PostMedia.id).all()
        if attachment_rows:
            media_items = [{
                "id": media.id,
                "src": url_for("feed_post_attachment", post_id=post.id, media_id=media.id),
                "media_type": media.media_type,
                "alt": f"Photo shared by {author.username}" if media.media_type == "image" else f"Video shared by {author.username}",
            } for media in attachment_rows]
        elif post.media_url:
            media_items = [{
                "id": None, "src": url_for("feed_post_media", post_id=post.id),
                "media_type": post.media_type or "image",
                "alt": f"Photo shared by {author.username}" if post.media_type == "image" else f"Video shared by {author.username}",
            }]
        else:
            media_items = []
        comments = FeedComment.query.filter_by(post_id=post.id).order_by(FeedComment.created_at.asc()).all()
        comment_items = [(comment, db.session.get(User, comment.user_id)) for comment in comments]
        reactions = FeedReaction.query.filter_by(post_id=post.id).all()
        reaction_counts = {key: 0 for key, _label, _emoji in feed_reaction_options}
        reaction_people = {key: [] for key, _label, _emoji in feed_reaction_options}
        for reaction in reactions:
            key = "funny" if reaction.reaction == "laugh" else reaction.reaction
            if key in reaction_counts:
                reaction_counts[key] += 1
                reactor = db.session.get(User, reaction.user_id)
                if reactor:
                    reaction_people[key].append(reactor.username)
        mine = next((item.reaction for item in reactions if item.user_id == uid), None)
        group_relation = FeedPostGroup.query.filter_by(post_id=post.id).first() if post.audience == "group" else None
        post_group = db.session.get(ChatGroup, group_relation.group_id) if group_relation else None
        audience_labels = {"public": "Public", "friends": "Friends", "private": "Only me", "selected": "Selected people"}
        if post_group:
            audience_labels["group"] = f"Group: {post_group.name}"
        feed_items.append({
            "post": post, "author": author, "comments": comment_items,
            "media_items": media_items,
            "audience": post.audience or "friends",
            "selected_user_ids": [row.user_id for row in FeedPostAudience.query.filter_by(post_id=post.id).all()],
            "selected_group_id": group_relation.group_id if group_relation else None,
            "audience_label": audience_labels.get(post.audience or "friends", "Friends"),
            "reaction_counts": reaction_counts,
            "reaction_people": reaction_people,
            "reaction_total": sum(reaction_counts.values()),
            "my_reaction": "funny" if mine == "laugh" else mine,
        })
    current_user = db.session.get(User, uid)
    return render_template("home.html", feed_items=feed_items, current_user=current_user,
                           feed_reaction_options=feed_reaction_options, feed_friends=feed_friends,
                           feed_groups=feed_groups)


@app.route("/conversations/search")
def search_conversation_messages():
    if "user_id" not in session:
        return jsonify({"peer_ids": []}), 401
    uid = session["user_id"]
    query = (request.args.get("q") or "").strip()[:100]
    if not query:
        return jsonify({"peer_ids": [], "group_ids": []})
    # Escape SQL LIKE metacharacters so searches are literal.
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    matches = Message.query.filter(
        (Message.sender_id == uid) | (Message.receiver_id == uid),
        Message.content.ilike(f"%{escaped}%", escape="\\"),
        (Message.expires_at.is_(None) | (Message.expires_at > utcnow())),
    ).order_by(Message.timestamp.desc()).limit(250).all()
    peer_ids = set()
    for message in matches:
        peer_id = message.receiver_id if message.sender_id == uid else message.sender_id
        if can_message(uid, peer_id) or can_message(peer_id, uid):
            peer_ids.add(peer_id)
    group_matches = GroupMessage.query.filter(
        GroupMessage.content.ilike(f"%{escaped}%", escape="\\"),
        GroupMessage.expires_at.is_(None) | (GroupMessage.expires_at > utcnow()),
        GroupMessage.group_id.in_(db.session.query(ChatGroupMember.group_id).filter_by(user_id=uid)),
    ).order_by(GroupMessage.created_at.desc()).limit(250).all()
    group_ids = {message.group_id for message in group_matches}
    return jsonify({"peer_ids": list(peer_ids), "group_ids": list(group_ids)})


@app.route("/chat/<int:fid>/archive", methods=["POST"])
def archive_conversation(fid):
    if "user_id" not in session:
        return redirect("/login")
    uid = session["user_id"]
    if fid == uid or db.session.get(User, fid) is None:
        abort(404)
    if not (can_message(uid, fid) or can_message(fid, uid)):
        abort(404)
    action = request.form.get("action", "archive")
    if action == "unarchive":
        row = ConversationArchive.query.filter_by(user_id=uid, peer_id=fid).first()
        if row:
            db.session.delete(row)
    elif action == "archive":
        if not ConversationArchive.query.filter_by(user_id=uid, peer_id=fid).first():
            db.session.add(ConversationArchive(user_id=uid, peer_id=fid))
    else:
        abort(400)
    db.session.commit()
    return redirect("/friends?filter=tucked-away" if action == "archive" else "/friends")


def save_social_media(file, folder):
    """Validate and save a supported photo or video upload; return (URL, kind)."""
    if not file or not file.filename:
        return None, None
    mime = (file.mimetype or "").lower()
    signatures = {
        "image/png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
        "image/gif": lambda data: data.startswith((b"GIF87a", b"GIF89a")),
        "image/webp": lambda data: data.startswith(b"RIFF") and data[8:12] == b"WEBP",
        "video/mp4": lambda data: len(data) >= 12 and data[4:8] == b"ftyp",
        "video/webm": lambda data: data.startswith(b"\x1a\x45\xdf\xa3"),
    }
    data = file.read(MAX_STATUS_MEDIA_BYTES + 1)
    if len(data) > MAX_STATUS_MEDIA_BYTES:
        raise ValueError("Choose a photo or video smaller than 25 MB")
    if mime not in signatures or not signatures[mime](data):
        raise ValueError("Choose a JPG, PNG, GIF, WebP, MP4, or WebM file")
    private_post_upload = folder == "posts"
    upload_dir = (os.path.join(app.instance_path, "uploads", "posts") if private_post_upload
                  else os.path.join(app.static_folder, "uploads", folder))
    os.makedirs(upload_dir, exist_ok=True)
    extension = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif",
                 "image/webp": "webp", "video/mp4": "mp4", "video/webm": "webm"}[mime]
    filename = f"{uuid.uuid4().hex}.{extension}"
    with open(os.path.join(upload_dir, filename), "wb") as uploaded_file:
        uploaded_file.write(data)
    stored_path = f"/private-uploads/posts/{filename}" if private_post_upload else f"/static/uploads/{folder}/{filename}"
    return stored_path, mime.split("/", 1)[0]


@app.route("/posts", methods=["POST"])
def create_feed_post():
    if "user_id" not in session:
        return redirect("/login")
    content = (request.form.get("content") or "").strip()
    if len(content) > 3000:
        flash("Posts must be 3,000 characters or fewer", "error")
        return redirect("/")
    uid = session["user_id"]
    audience = request.form.get("audience", "friends")
    if audience not in {"public", "friends", "private", "selected", "group"}:
        flash("Choose a valid audience for your post", "error")
        return redirect("/")
    selected_ids, selection_error = selected_feed_audience_ids(uid, request.form.getlist("selected_user_ids"))
    selected_group_id = request.form.get("group_id", type=int)
    selected_group = db.session.get(ChatGroup, selected_group_id) if selected_group_id else None
    if audience == "group" and (not selected_group or not is_group_member(uid, selected_group.id)):
        flash("Choose one of your groups for this post", "error")
        return redirect("/")
    if selection_error or (audience == "selected" and not selected_ids):
        flash(selection_error or "Choose at least one friend for this post", "error")
        return redirect("/")
    media_files = [item for item in request.files.getlist("media_file") if item and item.filename]
    if len(media_files) > 9:
        flash("Choose up to 9 photos or videos per post", "error")
        return redirect("/")
    saved_media = []
    try:
        for media_file in media_files:
            saved_media.append(save_social_media(media_file, "posts"))
    except ValueError as error:
        for media_url, _kind in saved_media:
            remove_post_upload(media_url)
        flash(str(error), "error")
        return redirect("/")
    if not content and not saved_media:
        for media_url, _kind in saved_media:
            remove_post_upload(media_url)
        flash("Write something or add a photo or video", "error")
        return redirect("/")
    # Keep single-file posts in the legacy columns for compatibility. New
    # multi-attachment posts use PostMedia rows, retaining original file bytes.
    legacy_url, legacy_type = saved_media[0] if len(saved_media) == 1 else (None, None)
    post = FeedPost(user_id=uid, content=content, media_url=legacy_url, media_type=legacy_type, audience=audience)
    db.session.add(post)
    db.session.flush()
    db.session.add_all(FeedPostAudience(post_id=post.id, user_id=person_id) for person_id in selected_ids)
    if audience == "group" and selected_group:
        db.session.add(FeedPostGroup(post_id=post.id, group_id=selected_group.id))
    if len(saved_media) > 1:
        db.session.add_all(
            PostMedia(post_id=post.id, media_url=media_url, media_type=media_type, position=position)
            for position, (media_url, media_type) in enumerate(saved_media)
        )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        for media_url, _kind in saved_media:
            remove_post_upload(media_url)
        raise
    flash("Your post is on the feed", "success")
    return redirect("/")


def post_upload_location(media_url):
    """Resolve a stored post path only beneath CHATTI's approved upload roots."""
    prefixes = {
        "/private-uploads/posts/": os.path.join(app.instance_path, "uploads", "posts"),
        "/static/uploads/posts/": os.path.join(app.static_folder, "uploads", "posts"),
    }
    prefix = next((value for value in prefixes if media_url and media_url.startswith(value)), None)
    if not prefix:
        return None
    tail = media_url[len(prefix):]
    filename = os.path.basename(tail)
    if not filename or filename != tail:
        return None
    upload_dir = os.path.realpath(prefixes[prefix])
    full_path = os.path.realpath(os.path.join(upload_dir, filename))
    if os.path.commonpath((upload_dir, full_path)) != upload_dir:
        return None
    return upload_dir, filename


def remove_post_upload(media_url):
    location = post_upload_location(media_url)
    if not location:
        return
    try:
        os.remove(os.path.join(*location))
    except FileNotFoundError:
        pass
    except OSError:
        app.logger.warning("Could not remove post upload: %s", media_url)


@app.route("/posts/<int:post_id>/media")
def feed_post_media(post_id):
    """Serve feed uploads only after checking the post's current audience."""
    uid = session.get("user_id")
    post = db.session.get(FeedPost, post_id)
    if not can_view_feed_post(uid, post) or not post.media_url:
        abort(404)
    location = post_upload_location(post.media_url)
    if not location:
        abort(404)
    return send_from_directory(*location)


@app.route("/posts/<int:post_id>/media/<int:media_id>")
def feed_post_attachment(post_id, media_id):
    uid = session.get("user_id")
    post = db.session.get(FeedPost, post_id)
    media = PostMedia.query.filter_by(id=media_id, post_id=post_id).first()
    location = post_upload_location(media.media_url) if media else None
    if not can_view_feed_post(uid, post) or not location:
        abort(404)
    return send_from_directory(*location)


def selected_feed_audience_ids(owner_id, raw_ids):
    friend_ids = set(get_friends(owner_id))
    selected = set()
    for raw_id in raw_ids:
        try:
            person_id = int(raw_id)
        except (TypeError, ValueError):
            return [], "Choose valid friends for the selected audience"
        if person_id not in friend_ids:
            return [], "Only accepted friends can be selected for a post"
        selected.add(person_id)
    return sorted(selected), None


def selected_feed_group_id(owner_id, raw_group_id):
    try:
        group_id = int(raw_group_id)
    except (TypeError, ValueError):
        return None
    return group_id if is_group_member(owner_id, group_id) else None


@app.route("/posts/<int:post_id>/audience", methods=["POST"])
def update_feed_post_audience(post_id):
    if "user_id" not in session:
        return redirect("/login")
    uid = session["user_id"]
    post = db.session.get(FeedPost, post_id)
    if post is None or post.user_id != uid:
        abort(404)
    audience = request.form.get("audience", "friends")
    if audience not in {"public", "friends", "private", "selected", "group"}:
        abort(400)
    selected_ids, error = selected_feed_audience_ids(uid, request.form.getlist("selected_user_ids"))
    group_id = selected_feed_group_id(uid, request.form.get("group_id")) if audience == "group" else None
    if audience == "group" and group_id is None:
        flash("Choose one of your groups for this post", "error")
        return redirect("/#post-" + str(post_id))
    if error or (audience == "selected" and not selected_ids):
        flash(error or "Choose at least one friend for this post", "error")
        return redirect("/#post-" + str(post_id))
    FeedPostAudience.query.filter_by(post_id=post_id).delete(synchronize_session=False)
    FeedPostGroup.query.filter_by(post_id=post_id).delete(synchronize_session=False)
    db.session.add_all(FeedPostAudience(post_id=post.id, user_id=person_id) for person_id in selected_ids)
    if audience == "group":
        db.session.add(FeedPostGroup(post_id=post.id, group_id=group_id))
    post.audience = audience
    db.session.commit()
    flash("Post audience updated", "success")
    return redirect("/#post-" + str(post_id))


@app.route("/posts/<int:post_id>/react", methods=["POST"])
def react_to_post(post_id):
    if "user_id" not in session:
        return (jsonify(ok=False, error="Please sign in to react"), 401) if request.is_json else redirect("/login")
    uid = session["user_id"]
    post = db.session.get(FeedPost, post_id)
    if not can_view_feed_post(uid, post):
        if request.is_json:
            return jsonify(ok=False, error="You cannot react to this post"), 404
        abort(404)
    options = {"like", "love", "funny", "wow", "sad", "angry", "fire", "applause", "adore", "purple_heart", "celebrate", "thinking"}
    payload = request.get_json(silent=True) if request.is_json else None
    reaction = (payload.get("reaction") if isinstance(payload, dict) else None) if request.is_json else request.form.get("reaction", "like")
    reaction = "funny" if reaction == "laugh" else reaction
    if reaction not in options:
        if request.is_json:
            return jsonify(ok=False, error="Choose one of the available reactions"), 400
        abort(400)
    existing = FeedReaction.query.filter_by(post_id=post_id, user_id=uid).first()
    if existing and existing.reaction == reaction:
        db.session.delete(existing)
    elif existing:
        existing.reaction = reaction
    else:
        db.session.add(FeedReaction(post_id=post_id, user_id=uid, reaction=reaction))
    try:
        db.session.commit()
    except IntegrityError:
        # A simultaneous first reaction may race between the lookup and insert.
        # The unique key remains authoritative; reload and apply the user's choice.
        db.session.rollback()
        existing = FeedReaction.query.filter_by(post_id=post_id, user_id=uid).first()
        if existing and existing.reaction == reaction:
            db.session.delete(existing)
        elif existing:
            existing.reaction = reaction
        else:
            db.session.add(FeedReaction(post_id=post_id, user_id=uid, reaction=reaction))
        db.session.commit()
    if request.is_json:
        rows = FeedReaction.query.filter_by(post_id=post_id).all()
        reaction_counts = {key: 0 for key in options}
        reaction_people = {key: [] for key in options}
        mine = None
        for row in rows:
            key = "funny" if row.reaction == "laugh" else row.reaction
            if key in reaction_counts:
                reaction_counts[key] += 1
                reactor = db.session.get(User, row.user_id)
                if reactor:
                    reaction_people[key].append(reactor.username)
            if row.user_id == uid:
                mine = key
        return jsonify(ok=True, my_reaction=mine, reaction_counts=reaction_counts,
                       reaction_people=reaction_people, reaction_total=sum(reaction_counts.values()))
    return redirect("/")


@app.route("/posts/<int:post_id>/comment", methods=["POST"])
def comment_on_post(post_id):
    if "user_id" not in session:
        return redirect("/login")
    uid = session["user_id"]
    post = db.session.get(FeedPost, post_id)
    if not can_view_feed_post(uid, post):
        abort(404)
    content = (request.form.get("content") or "").strip()
    if content and len(content) <= 1000:
        db.session.add(FeedComment(post_id=post_id, user_id=uid, content=content))
        db.session.commit()
    return redirect("/#post-" + str(post_id))


@app.route("/posts/<int:post_id>/delete", methods=["POST"])
def delete_feed_post(post_id):
    if "user_id" not in session:
        return redirect("/login")
    post = db.session.get(FeedPost, post_id)
    if post and post.user_id == session["user_id"]:
        attachment_urls = [row.media_url for row in PostMedia.query.filter_by(post_id=post_id).all()]
        if post.media_url:
            attachment_urls.append(post.media_url)
        PostMedia.query.filter_by(post_id=post_id).delete(synchronize_session=False)
        FeedPostAudience.query.filter_by(post_id=post_id).delete(synchronize_session=False)
        FeedPostGroup.query.filter_by(post_id=post_id).delete(synchronize_session=False)
        FeedComment.query.filter_by(post_id=post_id).delete()
        FeedReaction.query.filter_by(post_id=post_id).delete()
        db.session.delete(post)
        db.session.commit()
        for media_url in attachment_urls:
            remove_post_upload(media_url)
    return redirect("/")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    values = {"username": "", "email": ""}
    errors = {}
    suggestions = []
    wants_json = request.accept_mimetypes.best == "application/json"

    def failure():
        if wants_json:
            return jsonify(ok=False, errors=errors, username_suggestions=suggestions), 422
        # Never put a password in HTML, URLs, flashes, or the session.
        return render_template("signup.html", values=values, errors=errors,
                               username_suggestions=suggestions), 422

    if request.method == "POST":
        values = {field: request.form.get(field, "") for field in ("username", "email")}
        username = values["username"].strip()
        email = values["email"].strip().lower()
        password = request.form.get("password") or ""
        if not valid_username(username):
            errors["username"] = "Use 3–50 letters and numbers, without spaces."
        elif username_taken(username):
            errors["username"] = "That username is taken. Choose another or try a suggestion below."
            suggestions = username_suggestions(username)
        if not valid_email(email):
            errors["email"] = "Enter a valid email address, such as you@example.com."
        elif db.session.query(User.id).filter(func.lower(User.email) == email).first():
            errors["email"] = "An account already uses this email address. Log in or use another email."
        if len(password) < PASSWORD_MIN_LENGTH:
            errors["password"] = "Use at least 8 characters for your password."
        elif len(password) > PASSWORD_MAX_LENGTH:
            errors["password"] = "Use no more than 128 characters. Your password has not been shortened."
        if errors:
            return failure()
        db.session.add(User(username=username, email=email,
                            password=generate_password_hash(password), avatar_url=None, bio=""))
        try:
            db.session.commit()
        except IntegrityError:
            # A concurrent signup may claim a name after the availability checks.
            db.session.rollback()
            if username_taken(username):
                errors["username"] = "That username was just taken. Choose another."
                suggestions = username_suggestions(username)
            if db.session.query(User.id).filter(func.lower(User.email) == email).first():
                errors["email"] = "An account already uses this email address."
            if not errors:
                errors["form"] = "We could not create your account. Please try again."
            return failure()
        flash("Your account is ready. Log in with your email address.", "success")
        if wants_json:
            return jsonify(ok=True, redirect=url_for("login")), 201
        return redirect(url_for("login"))
    return render_template("signup.html", values=values, errors=errors, username_suggestions=suggestions)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        if not valid_email(email):
            flash("Enter a valid email address to log in.", "error")
            return redirect("/login")
        matches = User.query.filter(func.lower(User.email) == email).limit(2).all()
        if len(matches) > 1:
            flash("This email is linked to more than one legacy account. Use the account recovery form to give each account a unique email.", "error")
            return redirect("/login")
        user = matches[0] if matches else None
        if not user:
            flash("No account uses that email address. Older accounts without email can use the account setup link below.", "error")
            return redirect("/login")
        if check_password_hash(user.password, password):
            session["user_id"] = user.id
            session.permanent = request.form.get("remember_me") == "on"
            if not (user.username or "").strip():
                return redirect(url_for("username_setup"))
            return redirect("/friends")

        flash("Incorrect password for this email address.", "error")
        return redirect("/login")

    return render_template("login.html")


@app.route("/complete-account", methods=["GET", "POST"])
def complete_legacy_account():
    """Let a legacy user attach a unique email without losing their account."""
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        email = (request.form.get("email") or "").strip().lower()
        account_matches = User.query.filter(func.lower(User.username) == username.lower()).limit(2).all()
        user = account_matches[0] if len(account_matches) == 1 else None
        if not user or not check_password_hash(user.password, password):
            flash("The username or password is incorrect, or the legacy username is ambiguous.", "error")
        elif not valid_email(email):
            flash("Enter a valid email address.", "error")
        elif db.session.query(User.id).filter(func.lower(User.email) == email, User.id != user.id).first():
            flash("That email address is already linked to another account.", "error")
        else:
            user.email = email
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("That email address is already linked to another account.", "error")
                return redirect(url_for("complete_legacy_account"))
            flash("Email saved. You can now log in using your email address.", "success")
            return redirect("/login")
        return redirect(url_for("complete_legacy_account"))
    return render_template("complete_account.html")


@app.route("/username-setup", methods=["GET", "POST"])
def username_setup():
    if "user_id" not in session:
        return redirect("/login")
    user = db.session.get(User, session["user_id"])
    if not user:
        session.clear()
        return redirect("/login")
    if (user.username or "").strip():
        return redirect("/")
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        if not valid_username(username):
            flash("Choose a username using 3–50 letters and numbers.", "error")
        elif username_taken(username, exclude_id=user.id):
            flash("That username is already taken. Try an available suggestion or choose another.", "error")
            return render_template("username_setup.html", username_suggestions=username_suggestions(username, user.id))
        else:
            user.username = username
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("That username is already taken. Choose another one.", "error")
            else:
                flash("Your username is ready.", "success")
                return redirect("/")
    return render_template("username_setup.html")


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        user = User.query.filter_by(email=email).first() if valid_email(email) else None
        if user:
            token = reset_serializer().dumps({
                "user_id": user.id, "email": user.email,
                "password_hash": user.password,
            })
            send_password_reset_email(user, token)

        # Keep the response the same for known and unknown email addresses.
        flash(
            "If an account uses that email address, a reset link will be sent. "
            "The link expires after one hour.",
            "success",
        )
        return redirect("/forgot-password")

    return render_template("forgot_password.html")


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        payload = reset_serializer().loads(token, max_age=RESET_TOKEN_MAX_AGE)
    except SignatureExpired:
        flash("That reset link has expired. Request a new one.", "error")
        return redirect("/forgot-password")
    except BadSignature:
        flash("That reset link is invalid. Request a new one.", "error")
        return redirect("/forgot-password")

    if not isinstance(payload, dict):
        flash("That reset link is no longer valid. Request a new one.", "error")
        return redirect("/forgot-password")

    user = db.session.get(User, payload.get("user_id"))
    if (
        not user or user.email != payload.get("email")
        or user.password != payload.get("password_hash")
    ):
        flash("That reset link is no longer valid. Request a new one.", "error")
        return redirect("/forgot-password")

    if request.method == "POST":
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        if not valid_new_password(password):
            flash(PASSWORD_REQUIREMENTS, "error")
        elif password != confirm_password:
            flash("The passwords do not match", "error")
        else:
            user.password = generate_password_hash(password)
            db.session.commit()
            flash("Password reset. You can now log in.", "success")
            return redirect("/login")

    return render_template("reset_password.html", token=token)


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/logged-out")


@app.route("/appearance", methods=["POST"])
def update_appearance():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "Please log in"}), 401
    data = request.get_json(silent=True) or request.form
    mode = data.get("mode")
    if mode not in {"light", "dark"}:
        return jsonify({"ok": False, "error": "Choose light or dark mode"}), 400
    user = db.session.get(User, session["user_id"])
    if user is None:
        session.clear()
        return jsonify({"ok": False, "error": "Please log in"}), 401
    user.appearance_mode = mode
    db.session.commit()
    return jsonify({"ok": True, "mode": mode})


@app.route("/logged-out")
def logged_out():
    return render_template("logged_out.html")


@app.route("/friends")
def friends():
    if "user_id" not in session:
        return redirect("/login")

    uid = session["user_id"]
    ids = get_friends(uid)
    streak_map = friend_streaks_for_user(uid, ids, utcnow())
    message_peer_ids = {row[0] for row in db.session.query(Message.sender_id).filter_by(receiver_id=uid).all()}
    message_peer_ids.update(row[0] for row in db.session.query(Message.receiver_id).filter_by(sender_id=uid).all())
    archive_rows = ConversationArchive.query.filter_by(user_id=uid).all()
    archived_ids = {row.peer_id for row in archive_rows}
    conversation_ids = set(ids) | message_peer_ids | archived_ids
    conversation_users = User.query.filter(User.id.in_(conversation_ids)).all() if conversation_ids else []
    conversation_users = [person for person in conversation_users
                          if can_message(uid, person.id) or can_message(person.id, uid)]
    now = utcnow()
    conversations = []
    for friend in conversation_users:
        conversation_filter = (
            ((Message.sender_id == uid) & (Message.receiver_id == friend.id)) |
            ((Message.sender_id == friend.id) & (Message.receiver_id == uid))
        )
        available = Message.expires_at.is_(None) | (Message.expires_at > now)
        latest = Message.query.filter(conversation_filter, available).order_by(Message.timestamp.desc(), Message.id.desc()).first()
        unread_count = unread_count_for(uid, friend.id)
        if latest is None:
            preview = "Start a conversation"
            timestamp = None
            time_label = ""
        else:
            timestamp = latest.timestamp
            if latest.message_type == "image":
                preview = f"{friend.username} sent a photo 📷" if latest.sender_id != uid else "You sent a photo 📷"
            elif latest.message_type == "video":
                preview = f"{friend.username} sent a video 🎥" if latest.sender_id != uid else "You sent a video 🎥"
            elif latest.message_type == "audio":
                preview = f"{friend.username} sent a voice message 🎙️" if latest.sender_id != uid else "You sent a voice message 🎙️"
            elif latest.message_type == "sticker":
                preview = f"{friend.username} sent a sticker ✨" if latest.sender_id != uid else "You sent a sticker ✨"
            elif latest.message_type == "poll":
                preview = "You created a poll 📊" if latest.sender_id == uid else f"{friend.username} created a poll 📊"
            else:
                preview = ("You: " if latest.sender_id == uid else "") + latest.content
            if timestamp and timestamp.date() == now.date():
                time_label = timestamp.strftime("%H:%M")
            elif timestamp and timestamp.date() == (now - timedelta(days=1)).date():
                time_label = "Yesterday"
            elif timestamp:
                time_label = timestamp.strftime("%A")
            else:
                time_label = ""
        conversations.append({
            "kind": "direct", "friend": friend, "preview": preview, "timestamp": timestamp,
            "time_label": time_label, "unread_count": unread_count,
            "archived": friend.id in archived_ids, "streak": streak_map.get(friend.id),
        })
    for membership in ChatGroupMember.query.filter_by(user_id=uid).all():
        group = db.session.get(ChatGroup, membership.group_id)
        if not group:
            continue
        latest = GroupMessage.query.filter_by(group_id=group.id).filter(
            GroupMessage.expires_at.is_(None) | (GroupMessage.expires_at > now)
        ).order_by(GroupMessage.created_at.desc(), GroupMessage.id.desc()).first()
        timestamp = latest.created_at if latest else group.created_at
        sender = db.session.get(User, latest.sender_id) if latest else None
        preview = (("You: " if latest and latest.sender_id == uid else f"{sender.username}: " if sender else "")
                   + latest.content) if latest else "Group conversation created"
        if timestamp and timestamp.date() == now.date():
            time_label = timestamp.strftime("%H:%M")
        elif timestamp and timestamp.date() == (now - timedelta(days=1)).date():
            time_label = "Yesterday"
        else:
            time_label = timestamp.strftime("%A") if timestamp else ""
        archived = GroupArchive.query.filter_by(group_id=group.id, user_id=uid).first() is not None
        conversations.append({
            "kind": "group", "group": group, "preview": preview, "timestamp": timestamp,
            "time_label": time_label, "unread_count": group_unread_count(uid, group.id),
            "archived": archived,
        })
    conversations.sort(key=lambda item: item["timestamp"] or datetime.min, reverse=True)

    return render_template(
        "chats.html", conversations=conversations, online_users=visible_online_user_ids(uid),
    )


def people_directory_context(uid):
    ids = get_friends(uid)
    people_friends = User.query.filter(User.id.in_(ids)).order_by(User.username).all() if ids else []
    block_rows = UserBlock.query.filter((UserBlock.blocker_id == uid) | (UserBlock.blocked_id == uid)).all()
    hidden_account_ids = {row.blocker_id if row.blocked_id == uid else row.blocked_id for row in block_rows}
    accounts = [account for account in User.query.filter(
        User.id != uid,
        or_(User.discoverable_by_email.is_(True), User.discoverable_by_email.is_(None)),
    ).order_by(User.username).all() if account.id not in hidden_account_ids]
    incoming_adds = [row for row in Friendship.query.filter_by(friend_id=uid, status="pending").all()
                     if not is_blocked(uid, row.user_id)]
    incoming_ids = [row.user_id for row in incoming_adds]
    incoming_people = User.query.filter(User.id.in_(incoming_ids)).all() if incoming_ids else []
    incoming_requests = [
        {"id": row.id, "person": person}
        for row in incoming_adds
        for person in incoming_people
        if person.id == row.user_id
    ]
    outgoing_adds = [row for row in Friendship.query.filter_by(user_id=uid, status="pending").all()
                     if not is_blocked(uid, row.friend_id)]
    outgoing_ids = {row.friend_id for row in outgoing_adds}
    pending_ids = set(incoming_ids) | outgoing_ids
    discover_accounts = [account for account in accounts
                         if account.id not in set(ids) and account.id not in pending_ids]
    outgoing_ids_to_load = list(outgoing_ids)
    outgoing_people = {person.id: person for person in User.query.filter(User.id.in_(outgoing_ids_to_load)).all()} if outgoing_ids_to_load else {}
    outgoing_requests = [{"id": row.id, "person": outgoing_people[row.friend_id], "status": "Pending"}
                         for row in outgoing_adds if row.friend_id in outgoing_people]
    group_memberships = ChatGroupMember.query.filter_by(user_id=uid).all()
    my_groups = [db.session.get(ChatGroup, row.group_id) for row in group_memberships]
    my_groups = [item for item in my_groups if item]
    incoming_request_by_user = {row.user_id: row.id for row in incoming_adds}
    online_users = visible_online_user_ids(uid)
    activity_by_user = {
        person.id: (activity_label(person, person.id in online_users)
                    if person.show_last_seen is not False else ("Active now" if person.id in online_users else "Offline"))
        for person in people_friends
    }
    streak_map = friend_streaks_for_user(uid, ids)
    streak_items = [{"friend": person, **streak_map[person.id]} for person in people_friends]
    return {
        "friends": people_friends,
        "accounts": accounts,
        "discover_accounts": discover_accounts,
        "friend_ids": set(ids),
        "incoming_requests": incoming_requests,
        "incoming_request_by_user": incoming_request_by_user,
        "outgoing_ids": outgoing_ids,
        "outgoing_requests": outgoing_requests,
        "activity_by_user": activity_by_user,
        "streak_map": streak_map,
        "streak_items": streak_items,
        "my_groups": my_groups,
        "online_users": online_users,
    }


@app.route("/people")
def people():
    if "user_id" not in session:
        return redirect("/login")
    active_tab = request.args.get("tab", "friends")
    if active_tab not in {"requests", "discover", "friends", "streaks"}:
        active_tab = "friends"
    return render_template(
        "friends.html", **people_directory_context(session["user_id"]),
        active_people_tab=active_tab,
    )


@app.post("/groups")
def create_chat_group():
    if "user_id" not in session:
        return redirect("/login")
    uid = session["user_id"]
    name = (request.form.get("name") or "").strip()
    if not name or len(name) > 80:
        flash("Group names must be 1–80 characters", "error")
        return redirect("/people")
    friend_ids = set(get_friends(uid))
    selected = set()
    for raw_id in request.form.getlist("member_ids"):
        try:
            member_id = int(raw_id)
        except (TypeError, ValueError):
            flash("Choose valid friends for the group", "error")
            return redirect("/people")
        if member_id not in friend_ids or is_blocked(uid, member_id):
            flash("Groups can include your accepted friends only", "error")
            return redirect("/people")
        selected.add(member_id)
    if not selected:
        flash("Choose at least one friend to start a group", "error")
        return redirect("/people")
    group = ChatGroup(name=name, owner_id=uid)
    db.session.add(group)
    db.session.flush()
    db.session.add(ChatGroupMember(group_id=group.id, user_id=uid, role="owner"))
    db.session.add_all(ChatGroupMember(group_id=group.id, user_id=member_id) for member_id in selected)
    db.session.commit()
    flash(f"Group {name} created", "success")
    return redirect(url_for("group_chat", group_id=group.id))


@app.post("/groups/<int:group_id>/members")
def add_chat_group_member(group_id):
    if "user_id" not in session:
        return redirect("/login")
    uid = session["user_id"]
    group = db.session.get(ChatGroup, group_id)
    if not group or group.owner_id != uid or not is_group_member(uid, group_id):
        abort(404)
    member_id = request.form.get("user_id", type=int)
    if not member_id or member_id not in set(get_friends(uid)) or is_blocked(uid, member_id):
        flash("Choose one of your accepted friends", "error")
    elif is_group_member(member_id, group_id):
        flash("That person is already in the group", "error")
    else:
        db.session.add(ChatGroupMember(group_id=group_id, user_id=member_id))
        db.session.commit()
        flash("Friend added to the group", "success")
    return redirect(url_for("group_chat", group_id=group_id))


@app.post("/groups/<int:group_id>/leave")
def leave_chat_group(group_id):
    if "user_id" not in session:
        return redirect("/login")
    uid = session["user_id"]
    membership = ChatGroupMember.query.filter_by(group_id=group_id, user_id=uid).first_or_404()
    group = db.session.get(ChatGroup, group_id)
    members = ChatGroupMember.query.filter_by(group_id=group_id).order_by(ChatGroupMember.joined_at, ChatGroupMember.id).all()
    db.session.delete(membership)
    if group and group.owner_id == uid:
        next_owner = next((item for item in members if item.user_id != uid), None)
        if next_owner:
            group.owner_id = next_owner.user_id
            next_owner.role = "owner"
    db.session.commit()
    flash("You left the group", "success")
    return redirect("/friends")


@app.route("/groups/<int:group_id>")
def group_chat(group_id):
    if "user_id" not in session:
        return redirect("/login")
    uid = session["user_id"]
    group = db.session.get(ChatGroup, group_id)
    if not group or not is_group_member(uid, group_id):
        abort(404)
    members = ChatGroupMember.query.filter_by(group_id=group_id).order_by(ChatGroupMember.joined_at).all()
    people = {person.id: person for person in User.query.filter(
        User.id.in_([item.user_id for item in members])
    ).all()}
    available = GroupMessage.expires_at.is_(None) | (GroupMessage.expires_at > utcnow())
    messages = GroupMessage.query.filter_by(group_id=group_id).filter(available).order_by(GroupMessage.id).all()
    read_rows = GroupMessageRead.query.filter(
        GroupMessageRead.user_id == uid,
        GroupMessageRead.message_id.in_([item.id for item in messages] or [-1]),
    ).all()
    read_ids = {item.message_id for item in read_rows}
    member_choices = User.query.filter(User.id.in_(get_friends(uid)), User.id.notin_([item.user_id for item in members])).order_by(User.username).all() if get_friends(uid) else []
    archive = GroupArchive.query.filter_by(group_id=group_id, user_id=uid).first()
    return render_template(
        "group_chat.html", group=group, group_members=[people[item.user_id] for item in members if item.user_id in people],
        group_memberships=members, messages=messages, read_ids=read_ids, current_user_id=uid,
        group_unread=group_unread_count(uid, group_id), is_group_owner=group.owner_id == uid,
        member_choices=member_choices, archived=bool(archive),
    )


@app.post("/groups/<int:group_id>/archive")
def archive_chat_group(group_id):
    if "user_id" not in session:
        return redirect("/login")
    uid = session["user_id"]
    if not is_group_member(uid, group_id):
        abort(404)
    action = request.form.get("action", "archive")
    row = GroupArchive.query.filter_by(group_id=group_id, user_id=uid).first()
    if action == "archive" and row is None:
        db.session.add(GroupArchive(group_id=group_id, user_id=uid))
    elif action == "unarchive" and row:
        db.session.delete(row)
    elif action not in {"archive", "unarchive"}:
        abort(400)
    db.session.commit()
    return redirect("/friends?filter=tucked-away" if action == "archive" else "/friends")


@app.route("/people/search", methods=["POST"])
def search_people():
    """Find one discoverable account by exact username or registered email, without returning email."""
    def private_search_response(status, **payload):
        response = jsonify(**payload)
        response.status_code = status
        response.headers["Cache-Control"] = "no-store"
        response.headers["Vary"] = "Cookie"
        return response

    uid = session.get("user_id")
    if uid is None:
        return private_search_response(401, ok=False, error="Please sign in to search for people.")

    data = request.get_json(silent=True) or request.form
    query = (data.get("query") or data.get("email") or "").strip()
    if not query or len(query) > 254:
        return private_search_response(400, ok=False, error="Enter a username or email address to search.")

    if "@" in query:
        if not valid_email(query):
            return private_search_response(400, ok=False, error="Enter a valid email address or username.")
        matches = User.query.filter(func.lower(User.email) == query.lower()).limit(2).all()
    else:
        # Search exact legacy usernames too; older accounts may predate the
        # current username format rules.
        matches = User.query.filter(func.lower(User.username) == query.lower()).limit(2).all()
    if len(matches) != 1:
        return private_search_response(404, ok=False, error="No matching people found. Check the username or email and try again.")
    person = matches[0]
    if person.id == uid:
        return private_search_response(400, ok=False, error="That is your account. Search for someone else.")
    if person.discoverable_by_email is False or is_blocked(uid, person.id):
        return private_search_response(404, ok=False, error="No matching people found. Check the username or email and try again.")

    existing = Friendship.query.filter(
        ((Friendship.user_id == uid) & (Friendship.friend_id == person.id)) |
        ((Friendship.user_id == person.id) & (Friendship.friend_id == uid))
    ).first()
    state = "available"
    if are_friends(uid, person.id):
        state = "friends"
    elif existing and existing.status == "pending":
        state = "request_sent" if existing.user_id == uid else "request_received"

    return private_search_response(200,
        ok=True,
        person={
            "id": person.id,
            "username": person.username,
            "avatar_url": url_for("user_avatar", user_id=person.id) if can_view_profile_picture(person) else None,
            "state": state,
        },
    )


@app.route("/explore")
def explore():
    if "user_id" not in session:
        return redirect("/login")
    return render_template("explore.html", current_user=db.session.get(User, session["user_id"]))


def friend_action_redirect():
    destination = request.form.get("return_to", "/friends")
    if destination not in {"/people", "/friends", "/people#requests-panel", "/people#discover-panel",
                           "/people#friends-panel", "/people#streaks-panel"} and not re.fullmatch(r"/(chat|profile)/\d+", destination):
        destination = "/friends"
    return redirect(destination)


@app.route("/add_friend", methods=["POST"])
def add_friend():
    if "user_id" not in session:
        return redirect("/login")

    uid = session["user_id"]
    target_id = request.form.get("user_id", type=int)
    query = (request.form.get("query") or request.form.get("email") or "").strip()
    if target_id:
        other = db.session.get(User, target_id)
    elif "@" in query and valid_email(query):
        matches = User.query.filter(func.lower(User.email) == query.lower()).limit(2).all()
        other = matches[0] if len(matches) == 1 else None
    elif query:
        matches = User.query.filter(func.lower(User.username) == query.lower()).limit(2).all()
        other = matches[0] if len(matches) == 1 else None
    else:
        other = None
    existing = None
    if other is not None and other.id != uid:
        existing = Friendship.query.filter(
            ((Friendship.user_id == uid) & (Friendship.friend_id == other.id)) |
            ((Friendship.user_id == other.id) & (Friendship.friend_id == uid))
        ).first()

    if other is not None and other.id == uid:
        flash("You cannot add yourself", "error")
    elif other is None or other.discoverable_by_email is False or is_blocked(uid, other.id):
        flash("No matching people found. Check the username or email and try again.", "error")
    elif are_friends(uid, other.id):
        flash(f"{other.username} is already a friend", "error")
    elif existing and existing.status == "pending":
        if existing.user_id == uid:
            flash(f"Friend request already sent to {other.username}", "error")
        else:
            flash(f"{other.username} already sent you a request. Accept it on this page.", "error")
    else:
        db.session.add(Friendship(user_id=uid, friend_id=other.id, status="pending"))
        try:
            db.session.commit()
            flash(f"Friend request sent to {other.username}", "success")
            socketio.emit("friendship_updated", {"other_user_id": uid}, to=f"user_{other.id}")
        except IntegrityError:
            db.session.rollback()
            flash(f"A friend request or friendship with {other.username} already exists.", "error")

    return friend_action_redirect()


@app.route("/friend_request/<int:request_id>/<action>", methods=["POST"])
def respond_friend_request(request_id, action):
    if "user_id" not in session:
        return redirect("/login")
    if action not in {"accept", "decline"}:
        abort(404)

    friend_request = Friendship.query.filter_by(
        id=request_id, friend_id=session["user_id"], status="pending"
    ).first_or_404()
    requester_id, recipient_id = friend_request.user_id, friend_request.friend_id
    requester = db.session.get(User, friend_request.user_id)
    if action == "accept":
        friend_request.status = "accepted"
        flash(f"You and {requester.username} are now friends", "success")
    else:
        db.session.delete(friend_request)
        flash("Friend request declined", "success")
    db.session.commit()
    emit_pending_message_status(requester_id, recipient_id)
    socketio.emit("friendship_updated", {"other_user_id": recipient_id, "action": action}, to=f"user_{requester_id}")
    return friend_action_redirect()


@app.route("/remove_friend/<int:fid>", methods=["POST"])
def remove_friend(fid):
    if "user_id" not in session:
        return redirect("/login")

    uid = session["user_id"]
    rows = Friendship.query.filter(
        ((Friendship.user_id == uid) & (Friendship.friend_id == fid)) |
        ((Friendship.user_id == fid) & (Friendship.friend_id == uid))
    ).all()
    pending_senders = [(row.user_id, row.friend_id) for row in rows if row.status == "pending"]
    if rows:
        for row in rows:
            db.session.delete(row)
        db.session.commit()
        flash("Friend removed", "success")
        for sender_id, receiver_id in pending_senders:
            emit_pending_message_status(sender_id, receiver_id)
        socketio.emit("friendship_updated", {"other_user_id": uid, "action": "removed"}, to=f"user_{fid}")
    return friend_action_redirect()


def status_upload_location(media_url):
    """Resolve private or legacy status media paths inside approved folders."""
    roots = {
        "/private-uploads/status/": os.path.join(app.instance_path, "uploads", "status"),
        "/static/uploads/status/": os.path.join(app.static_folder, "uploads", "status"),
    }
    prefix = next((candidate for candidate in roots if media_url and media_url.startswith(candidate)), None)
    if not prefix:
        return None
    filename = media_url[len(prefix):]
    if not filename or os.path.basename(filename) != filename:
        return None
    root = os.path.realpath(roots[prefix])
    path = os.path.realpath(os.path.join(root, filename))
    if os.path.commonpath((root, path)) != root:
        return None
    return root, filename


def remove_status_upload(media_url):
    location = status_upload_location(media_url)
    if not location:
        return
    try:
        os.remove(os.path.join(*location))
    except FileNotFoundError:
        pass
    except OSError:
        app.logger.warning("Could not remove status media: %s", media_url)


@app.route("/status/<int:status_id>/media")
def status_media(status_id):
    uid = session.get("user_id")
    status = db.session.get(Status, status_id)
    location = status_upload_location(status.media_url) if status and status.media_url else None
    if not can_view_status(uid, status) or not location:
        abort(404)
    return send_from_directory(*location)


@app.route("/status", methods=["GET", "POST"])
def status_page():
    if "user_id" not in session:
        return redirect("/login")

    uid = session["user_id"]
    if request.method == "POST":
        content = (request.form.get("content") or "").strip()
        audience = request.form.get("audience", "friends")
        allowed_audiences = {"everyone", "friends", "selected"}
        friend_ids = set(get_friends(uid))
        selected_ids = set()
        audience_error = None
        if audience not in allowed_audiences:
            audience_error = "Choose a valid audience for your update"
        elif audience == "selected":
            for raw_id in request.form.getlist("selected_user_ids"):
                try:
                    selected_id = int(raw_id)
                except (TypeError, ValueError):
                    audience_error = "Choose valid friends for this update"
                    break
                if selected_id not in friend_ids:
                    audience_error = "Only accepted friends can be selected for an update"
                    break
                selected_ids.add(selected_id)
            if not selected_ids and not audience_error:
                audience_error = "Choose at least one friend for this update"
        poll_question = (request.form.get("poll_question") or "").strip()
        poll_options = [option.strip() for option in request.form.getlist("poll_option") if option.strip()]
        media_files = [item for item in request.files.getlist("media_files") if item and item.filename]
        # Continue accepting the original single-file field for older clients.
        if not media_files:
            legacy_file = request.files.get("media_file")
            if legacy_file and legacy_file.filename:
                media_files = [legacy_file]
        if len(media_files) > 10:
            flash("You can share up to 10 items in one update", "error")
            return redirect("/status")
        background = request.form.get("background", "forest")
        text_style = request.form.get("text_style", "classic")
        allowed_backgrounds = {"forest", "ocean", "sunset", "rose", "violet", "gold"}
        allowed_styles = {"classic", "bold", "serif"}
        if background not in allowed_backgrounds:
            background = "forest"
        if text_style not in allowed_styles:
            text_style = "classic"
        signatures = {
            "image/png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
            "image/gif": lambda data: data.startswith((b"GIF87a", b"GIF89a")),
            "image/webp": lambda data: data.startswith(b"RIFF") and data[8:12] == b"WEBP",
            "video/mp4": lambda data: len(data) >= 12 and data[4:8] == b"ftyp",
            "video/webm": lambda data: data.startswith(b"\x1a\x45\xdf\xa3"),
            "audio/mp4": lambda data: len(data) >= 12 and data[4:8] == b"ftyp",
            "audio/webm": lambda data: data.startswith(b"\x1a\x45\xdf\xa3"),
            "audio/mpeg": lambda data: data.startswith(b"ID3") or (len(data) >= 2 and data[0] == 0xff and data[1] & 0xe0 == 0xe0),
            "audio/ogg": lambda data: data.startswith(b"OggS"),
            "audio/wav": lambda data: len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WAVE",
            "audio/x-wav": lambda data: len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WAVE",
        }
        uploaded = []
        upload_error = None
        for media_file in media_files:
            media_bytes = media_file.read(MAX_STATUS_MEDIA_BYTES + 1)
            media_mime = (media_file.mimetype or "").lower()
            if len(media_bytes) > MAX_STATUS_MEDIA_BYTES:
                upload_error = "Choose photos, videos, or audio smaller than 25 MB each"
                break
            if media_mime not in signatures or not signatures[media_mime](media_bytes):
                upload_error = "Choose valid JPG, PNG, GIF, WebP, MP4, WebM, MP3, M4A, OGG, or WAV media"
                break
            uploaded.append((media_file, media_bytes, media_mime))

        poll_error = None
        if poll_question:
            if len(poll_question) > 200:
                poll_error = "Poll questions must be 200 characters or fewer"
            elif not 2 <= len(poll_options) <= 6:
                poll_error = "A poll needs between 2 and 6 non-empty options"
            elif any(len(option) > 100 for option in poll_options):
                poll_error = "Poll options must be 100 characters or fewer"
            elif len({option.casefold() for option in poll_options}) != len(poll_options):
                poll_error = "Poll options must be different"
            elif len(media_files) > 1:
                poll_error = "A poll update can include at most one photo, video, or audio file"
        elif poll_options:
            poll_error = "Add a poll question before adding poll options"

        if audience_error:
            flash(audience_error, "error")
        elif upload_error:
            flash(upload_error, "error")
        elif poll_error:
            flash(poll_error, "error")
        elif not content and not uploaded and not poll_question:
            flash("Write an update or add a photo, video, or audio file", "error")
        elif len(content) > 500:
            flash("Update must be 500 characters or fewer", "error")
        else:
            if not uploaded:
                uploaded = [(None, None, None)]
            created_statuses = []
            for media_file, media_bytes, media_mime in uploaded:
                media_url = None
                media_type = None
                if media_bytes:
                    extension = {
                        "image/png": "png", "image/jpeg": "jpg",
                        "image/gif": "gif", "image/webp": "webp",
                        "video/mp4": "mp4", "video/webm": "webm",
                        "audio/mp4": "m4a", "audio/webm": "webm",
                        "audio/mpeg": "mp3", "audio/ogg": "ogg",
                        "audio/wav": "wav", "audio/x-wav": "wav",
                    }[media_mime]
                    upload_dir = os.path.join(app.instance_path, "uploads", "status")
                    os.makedirs(upload_dir, exist_ok=True)
                    filename = f"{uuid.uuid4().hex}.{extension}"
                    with open(os.path.join(upload_dir, filename), "wb") as uploaded_file:
                        uploaded_file.write(media_bytes)
                    media_url = f"/private-uploads/status/{filename}"
                    media_type = media_mime.split("/", 1)[0]

                status = Status(
                    user_id=uid, content=content,
                    media_url=media_url, media_type=media_type,
                    background=background, text_style=text_style, audience=audience
                )
                db.session.add(status)
                created_statuses.append(status)
            db.session.flush()
            if selected_ids:
                db.session.add_all(
                    StatusAudience(status_id=status.id, user_id=person_id)
                    for status in created_statuses for person_id in selected_ids
                )
            if poll_question and created_statuses:
                poll = StatusPoll(status_id=created_statuses[0].id, question=poll_question)
                db.session.add(poll)
                db.session.flush()
                db.session.add_all(
                    StatusPollOption(poll_id=poll.id, label=option, position=position)
                    for position, option in enumerate(poll_options)
                )
            db.session.commit()
            flash("Update shared", "success")
            return redirect("/status")

    friend_ids = get_friends(uid)
    feed_friends = User.query.filter(User.id.in_(friend_ids)).order_by(User.username).all() if friend_ids else []
    cutoff = utcnow() - timedelta(hours=12)
    recent_statuses = Status.query.filter(Status.timestamp >= cutoff).order_by(Status.timestamp.desc()).all()
    statuses = []
    for status in recent_statuses:
        if not can_view_status(uid, status):
            continue
        author = db.session.get(User, status.user_id)
        if author:
            statuses.append((status, author))
    own_statuses = [(status, author) for status, author in statuses if author.id == uid]
    friend_statuses = [(status, author) for status, author in statuses if author.id != uid]
    status_ids = [status.id for status, _author in statuses]
    seen_ids = {row.status_id for row in StatusView.query.filter(
        StatusView.viewer_id == uid, StatusView.status_id.in_(status_ids)
    ).all()} if status_ids else set()
    reaction_rows = StatusReaction.query.filter(StatusReaction.status_id.in_(status_ids)).all() if status_ids else []
    reaction_counts = {}
    my_reactions = {}
    for row in reaction_rows:
        counts = reaction_counts.setdefault(row.status_id, {})
        counts[row.reaction] = counts.get(row.reaction, 0) + 1
        if row.user_id == uid:
            my_reactions[row.status_id] = row.reaction

    poll_info_by_status = {}
    polls = StatusPoll.query.filter(StatusPoll.status_id.in_(status_ids)).all() if status_ids else []
    for poll in polls:
        options = StatusPollOption.query.filter_by(poll_id=poll.id).order_by(
            StatusPollOption.position, StatusPollOption.id
        ).all()
        votes = StatusPollVote.query.filter_by(poll_id=poll.id).all()
        own_vote = next((vote.option_id for vote in votes if vote.user_id == uid), None)
        owner_id = next((status.user_id for status, _author in statuses if status.id == poll.status_id), None)
        results_visible = own_vote is not None or owner_id == uid
        total_votes = len(votes)
        vote_counts = {}
        for vote in votes:
            vote_counts[vote.option_id] = vote_counts.get(vote.option_id, 0) + 1
        poll_info_by_status[poll.status_id] = {
            "id": poll.id,
            "question": poll.question,
            "my_vote": own_vote,
            "results_visible": results_visible,
            "total_votes": total_votes if results_visible else None,
            "options": [{
                "id": option.id,
                "label": option.label,
                "votes": vote_counts.get(option.id, 0) if results_visible else None,
                "percent": round(vote_counts.get(option.id, 0) * 100 / total_votes) if results_visible and total_votes else 0,
            } for option in options],
        }

    viewer_stories = []
    grouped_stories = {}
    for status, author in statuses:
        created_at = status.timestamp or utcnow()
        expires_at = created_at + timedelta(hours=12)
        item = {
            "id": status.id,
            "user_id": author.id,
            "author": "You" if author.id == uid else author.username,
            "username": author.username,
            "avatar_url": url_for("user_avatar", user_id=author.id) if can_view_profile_picture(author) else None,
            "initial": (author.username or "?")[0].upper(),
            "content": status.content or "",
            "media_url": url_for("status_media", status_id=status.id) if status.media_url else "",
            "media_type": status.media_type or "",
            "audience": status.audience or "friends",
            "background": status.background or "forest",
            "text_style": status.text_style or "classic",
            "timestamp": created_at.isoformat() + "Z",
            "time_label": created_at.strftime("%b %d, %H:%M") + " UTC",
            "expires_at": expires_at.isoformat() + "Z",
            "delete_url": url_for("delete_status", status_id=status.id) if author.id == uid else "",
            "seen": status.id in seen_ids or author.id == uid,
            "reactions": reaction_counts.get(status.id, {}),
            "my_reaction": my_reactions.get(status.id, ""),
            "poll": poll_info_by_status.get(status.id),
        }
        viewer_stories.append(item)
        group = grouped_stories.get(author.id)
        if group is None:
            group = {"user_id": author.id, "username": author.username,
                     "initial": item["initial"], "avatar_url": item["avatar_url"],
                     "unseen": False, "start_index": len(viewer_stories) - 1}
            grouped_stories[author.id] = group
        if not item["seen"]:
            group["unseen"] = True

    return render_template(
        "status.html", own_statuses=own_statuses,
        friend_statuses=friend_statuses, current_user_id=uid,
        current_user=db.session.get(User, uid), viewer_stories=viewer_stories,
        story_authors=list(grouped_stories.values()), feed_friends=feed_friends,
    )


@app.post("/status/<int:status_id>/view")
def view_status(status_id):
    uid = session.get("user_id")
    if uid is None:
        return jsonify(ok=False, error="Sign in to view updates"), 401
    status = db.session.get(Status, status_id)
    cutoff = utcnow() - timedelta(hours=12)
    if not status or status.timestamp < cutoff or not can_view_status(uid, status):
        return jsonify(ok=False, error="This update is no longer available"), 404
    if status.user_id != uid and not StatusView.query.filter_by(status_id=status_id, viewer_id=uid).first():
        db.session.add(StatusView(status_id=status_id, viewer_id=uid))
        db.session.commit()
    return jsonify(ok=True)


def status_poll_results(poll, viewer_id, already_voted=False):
    options = StatusPollOption.query.filter_by(poll_id=poll.id).order_by(
        StatusPollOption.position, StatusPollOption.id
    ).all()
    votes = StatusPollVote.query.filter_by(poll_id=poll.id).all()
    counts = {}
    viewer_vote = None
    for vote in votes:
        counts[vote.option_id] = counts.get(vote.option_id, 0) + 1
        if vote.user_id == viewer_id:
            viewer_vote = vote.option_id
    total = len(votes)
    owner = db.session.get(Status, poll.status_id)
    results_visible = already_voted or viewer_vote is not None or bool(owner and owner.user_id == viewer_id)
    return {
        "id": poll.id,
        "question": poll.question,
        "my_vote": viewer_vote,
        "results_visible": results_visible,
        "total_votes": total if results_visible else None,
        "options": [{
            "id": option.id,
            "label": option.label,
            "votes": counts.get(option.id, 0) if results_visible else None,
            "percent": round(counts.get(option.id, 0) * 100 / total) if results_visible and total else 0,
        } for option in options],
    }


@app.post("/status/<int:status_id>/poll/vote")
def vote_on_status_poll(status_id):
    uid = session.get("user_id")
    if uid is None:
        return jsonify(ok=False, error="Sign in to vote"), 401
    status = db.session.get(Status, status_id)
    cutoff = utcnow() - timedelta(hours=12)
    if not status or status.timestamp < cutoff or not can_view_status(uid, status):
        return jsonify(ok=False, error="This update is no longer available"), 404
    poll = StatusPoll.query.filter_by(status_id=status_id).first()
    if not poll:
        return jsonify(ok=False, error="This update does not have a poll"), 404
    if status.user_id == uid:
        return jsonify(ok=False, error="You cannot vote in your own poll"), 403
    if StatusPollVote.query.filter_by(poll_id=poll.id, user_id=uid).first():
        return jsonify(ok=False, error="You have already voted in this poll"), 409
    raw_option_id = (request.get_json(silent=True) or {}).get("option_id")
    try:
        option_id = int(raw_option_id)
    except (TypeError, ValueError):
        return jsonify(ok=False, error="Choose an option from this poll"), 400
    option = StatusPollOption.query.filter_by(id=option_id, poll_id=poll.id).first()
    if not option:
        return jsonify(ok=False, error="Choose an option from this poll"), 400
    db.session.add(StatusPollVote(poll_id=poll.id, option_id=option.id, user_id=uid))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(ok=False, error="You have already voted in this poll"), 409
    return jsonify(ok=True, poll=status_poll_results(poll, uid, already_voted=True))


@app.post("/status/<int:status_id>/react")
def react_to_status(status_id):
    uid = session.get("user_id")
    if uid is None:
        return jsonify(ok=False, error="Sign in to react"), 401
    status = db.session.get(Status, status_id)
    allowed = {"❤️", "😂", "😮", "😢", "👏", "🔥"}
    reaction = (request.get_json(silent=True) or {}).get("reaction", "")
    if not status or status.timestamp < utcnow() - timedelta(hours=12) or not can_view_status(uid, status):
        return jsonify(ok=False, error="This update is no longer available"), 404
    if reaction not in allowed:
        return jsonify(ok=False, error="Choose a supported reaction"), 400
    existing = StatusReaction.query.filter_by(status_id=status_id, user_id=uid).first()
    if existing and existing.reaction == reaction:
        db.session.delete(existing)
        mine = ""
    elif existing:
        existing.reaction = reaction
        existing.created_at = utcnow()
        mine = reaction
    else:
        db.session.add(StatusReaction(status_id=status_id, user_id=uid, reaction=reaction))
        mine = reaction
    db.session.commit()
    rows = StatusReaction.query.filter_by(status_id=status_id).all()
    counts = {}
    for row in rows:
        counts[row.reaction] = counts.get(row.reaction, 0) + 1
    payload = {"status_id": status_id, "counts": counts}
    socketio.emit("status_reaction", payload, to=f"user_{status.user_id}")
    return jsonify(ok=True, my_reaction=mine, counts=counts)


@app.post("/status/<int:status_id>/reply")
def reply_to_status(status_id):
    uid = session.get("user_id")
    if uid is None:
        return jsonify(ok=False, error="Sign in to reply"), 401
    status = db.session.get(Status, status_id)
    content = ((request.get_json(silent=True) or {}).get("content") or "").strip()
    if not status or status.user_id == uid or status.timestamp < utcnow() - timedelta(hours=12) or not can_view_status(uid, status):
        return jsonify(ok=False, error="This update is no longer available"), 404
    if not content:
        return jsonify(ok=False, error="Write a reply first"), 400
    if len(content) > MAX_MESSAGE_LEN:
        return jsonify(ok=False, error=f"Reply must be {MAX_MESSAGE_LEN} characters or fewer"), 400
    if not can_message(uid, status.user_id):
        return jsonify(ok=False, error="This person is not accepting private messages"), 403
    allowed, remaining = reserve_pending_message_slot(uid, status.user_id)
    if not allowed:
        return jsonify(ok=False, error="You can't send more messages until your friend accepts your request."), 403
    now = utcnow()
    sender = db.session.get(User, uid)
    recipient = db.session.get(User, status.user_id)
    room_name = room(uid, status.user_id)
    retention = conversation_retention(uid, status.user_id)
    message = Message(sender_id=uid, receiver_id=status.user_id, content=content,
                      message_type="text", timestamp=now, expires_at=message_expiry(retention, now),
                      delete_after_seen=retention == "seen",
                      read_receipt_hidden=False)
    recipient_is_viewing = mark_message_delivery(message, status.user_id, recipient, room_name, now)
    db.session.add(message)
    db.session.commit()
    record_friend_streak_message(uid, status.user_id, now)
    if remaining is not None:
        emit_pending_message_status(uid, status.user_id)
    payload = {"id": message.id, "content": message.content, "message_type": "text",
               "sender_id": uid, "receiver_id": status.user_id, "time": now.strftime("%H:%M"),
               "receipt": "seen" if message.read_at and not message.read_receipt_hidden else
                         ("delivered" if message.delivered_at else "sent"),
               "expires_at": message.expires_at.isoformat() if message.expires_at else None}
    payload["expires_at"] = message.expires_at.isoformat() + "Z" if message.expires_at else None
    socketio.emit("receive_message", payload, room=room_name)
    notify_inbox(status.user_id, {"sender_id": uid, "receiver_id": status.user_id,
                                  "message_id": message.id, "is_unread": message.read_at is None,
                                  "content": content, "message_type": "text"})
    return jsonify(ok=True, message="Private reply sent")


@app.route("/status/<int:status_id>/delete", methods=["POST"])
def delete_status(status_id):
    if "user_id" not in session:
        return redirect("/login")

    status = db.session.get(Status, status_id)
    if status and status.user_id == session["user_id"]:
        media_url = status.media_url
        poll = StatusPoll.query.filter_by(status_id=status.id).first()
        if poll:
            StatusPollVote.query.filter_by(poll_id=poll.id).delete(synchronize_session=False)
            StatusPollOption.query.filter_by(poll_id=poll.id).delete(synchronize_session=False)
            db.session.delete(poll)
        StatusView.query.filter_by(status_id=status.id).delete(synchronize_session=False)
        StatusReaction.query.filter_by(status_id=status.id).delete(synchronize_session=False)
        StatusAudience.query.filter_by(status_id=status.id).delete(synchronize_session=False)
        db.session.delete(status)
        db.session.commit()
        remove_status_upload(media_url)
        flash("Update deleted", "success")
    return redirect("/status")


@app.route("/profile", methods=["GET", "POST"])
@app.route("/profile/<int:user_id>", methods=["GET", "POST"])
def profile(user_id=None):
    if "user_id" not in session:
        return redirect("/login")

    current_id = session["user_id"]
    is_owner = user_id is None or user_id == current_id
    target_id = current_id if user_id is None else user_id
    user = db.session.get(User, target_id)
    if user is None:
        abort(404)
    if not is_owner and is_blocked(current_id, target_id):
        abort(404)
    if not is_owner and UserBlock.query.filter_by(blocker_id=target_id, blocked_id=current_id).first():
        abort(404)
    viewer_blocked_target = bool(not is_owner and UserBlock.query.filter_by(
        blocker_id=current_id, blocked_id=target_id
    ).first())
    relationship = Friendship.query.filter(
        ((Friendship.user_id == current_id) & (Friendship.friend_id == target_id)) |
        ((Friendship.user_id == target_id) & (Friendship.friend_id == current_id))
    ).first() if not is_owner else None
    if viewer_blocked_target:
        profile_relationship = "blocked_by_me"
    elif relationship and (relationship.status is None or relationship.status == "accepted"):
        profile_relationship = "friends"
    elif relationship and relationship.status == "pending":
        profile_relationship = "request_sent" if relationship.user_id == current_id else "request_received"
    else:
        profile_relationship = "none"
    back_chat_id = request.args.get("from_chat", type=int)
    if back_chat_id != target_id or not are_friends(current_id, target_id):
        back_chat_id = None
    can_view_friend_list = is_owner or user.show_friends is not False
    profile_friend_ids = get_friends(target_id) if can_view_friend_list else []
    profile_friends = User.query.filter(User.id.in_(profile_friend_ids)).order_by(User.username).all() if profile_friend_ids else []
    mutual_ids = set(profile_friend_ids).intersection(get_friends(current_id)) if not is_owner else set()
    mutual_friends = User.query.filter(User.id.in_(mutual_ids)).order_by(User.username).all() if mutual_ids else []
    shared_messages = []
    shared_media = {"photos": [], "videos": [], "documents": [], "links": []}
    message_query = (request.args.get("q") or "").strip()[:100]
    profile_chat_theme = None
    if back_chat_id:
        theme_preference = ChatPreference.query.filter_by(user_id=current_id, friend_id=target_id).first()
        profile_chat_theme = theme_preference.theme if theme_preference and theme_preference.theme in CHAT_THEMES else None
        pair = (((Message.sender_id == current_id) & (Message.receiver_id == target_id)) |
                ((Message.sender_id == target_id) & (Message.receiver_id == current_id)))
        message_rows = Message.query.filter(pair).filter(
            Message.expires_at.is_(None) | (Message.expires_at > utcnow())
        ).order_by(Message.timestamp.asc(), Message.id.asc()).all()
        for row in message_rows:
            if row.message_type == "image":
                shared_media["photos"].append(row)
            elif row.message_type == "video":
                shared_media["videos"].append(row)
            elif row.message_type == "document":
                shared_media["documents"].append(row)
            for url in re.findall(r"https?://[^\s<>]+", row.content or ""):
                shared_media["links"].append((url.rstrip(".,);"), row))
        shared_messages = [row for row in message_rows if message_query.lower() in (row.content or "").lower()] if message_query else []
    if request.method == "POST" and not is_owner:
        abort(403)

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        username = (request.form.get("username") or "").strip()
        bio = (request.form.get("bio") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        birthday_raw = (request.form.get("birthday") or "").strip()
        gender = (request.form.get("gender") or "").strip()
        location = (request.form.get("location") or "").strip()
        interests = (request.form.get("interests") or "").strip()
        occupation = (request.form.get("occupation") or "").strip()
        birthday = None
        birthday_invalid = False
        if birthday_raw:
            try:
                birthday = date.fromisoformat(birthday_raw)
                birthday_invalid = birthday > date.today()
            except ValueError:
                birthday_invalid = True
        remove_picture = request.form.get("remove_picture") == "on"
        image = request.files.get("profile_picture")
        image_bytes = image.read(MAX_PROFILE_IMAGE_BYTES + 1) if image and image.filename else None

        if image_bytes and len(image_bytes) > MAX_PROFILE_IMAGE_BYTES:
            flash("Choose an image smaller than 3 MB", "error")
        elif image_bytes and not (
            (image_bytes.startswith(b"\x89PNG\r\n\x1a\n") and image.mimetype == "image/png")
            or (image_bytes.startswith(b"\xff\xd8\xff") and image.mimetype == "image/jpeg")
            or (image_bytes.startswith((b"GIF87a", b"GIF89a")) and image.mimetype == "image/gif")
            or (image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP" and image.mimetype == "image/webp")
        ):
            flash("Choose a valid PNG, JPG, GIF, or WebP image", "error")
        elif email and not valid_email(email):
            flash("Enter a valid recovery email address", "error")
        elif email and User.query.filter(func.lower(User.email) == email.lower(), User.id != user.id).first():
            flash("That email address is already used by another account", "error")
        elif not username or len(username) > 50:
            flash("Username must be between 1 and 50 characters", "error")
        elif username != user.username and not valid_username(username):
            flash("New usernames must use 3–50 letters and numbers.", "error")
        elif username_taken(username, exclude_id=user.id):
            flash("That username is already in use", "error")
        elif len(full_name) > 100:
            flash("Full name must be 100 characters or fewer", "error")
        elif birthday_invalid:
            flash("Enter a valid birthday that is not in the future", "error")
        elif len(gender) > 40:
            flash("Gender must be 40 characters or fewer", "error")
        elif len(location) > 120:
            flash("Location must be 120 characters or fewer", "error")
        elif len(interests) > 300:
            flash("Interests must be 300 characters or fewer", "error")
        elif len(occupation) > 100:
            flash("Occupation must be 100 characters or fewer", "error")
        elif len(bio) > 120:
            flash("Your bio must be 120 characters or fewer", "error")
        else:
            if image_bytes:
                extension = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}[image.mimetype]
                upload_dir = os.path.join(app.static_folder, "uploads")
                os.makedirs(upload_dir, exist_ok=True)
                filename = f"{uuid.uuid4().hex}.{extension}"
                with open(os.path.join(upload_dir, filename), "wb") as uploaded_file:
                    uploaded_file.write(image_bytes)
                user.avatar_url = f"/static/uploads/{filename}"
            elif remove_picture:
                user.avatar_url = None
            user.full_name = full_name or None
            user.username = username
            user.email = email or None
            user.bio = bio
            user.birthday = birthday
            user.gender = gender or None
            user.location = location or None
            user.interests = interests or None
            user.occupation = occupation or None
            db.session.commit()
            flash("Profile updated", "success")
            return redirect("/profile")

    return render_template(
        "profile.html", user=user, is_owner=is_owner,
        online_users=(online_user_ids() if is_owner else visible_online_user_ids(session.get("user_id"))),
        self_is_online=(user.id in online_user_ids()),
        back_chat_id=back_chat_id, today_iso=date.today().isoformat(),
        shared_media=shared_media, shared_messages=shared_messages, message_query=message_query,
        profile_chat_theme=CHAT_THEMES[profile_chat_theme]["label"] if profile_chat_theme else None,
        profile_friends=profile_friends, mutual_friends=mutual_friends,
        can_view_friend_list=can_view_friend_list,
        profile_relationship=profile_relationship,
        profile_friend_request_id=relationship.id if relationship and relationship.status == "pending" else None,
        profile_blocked_by_me=viewer_blocked_target
    )


@app.route("/avatar/<int:user_id>")
def user_avatar(user_id):
    if "user_id" not in session:
        abort(401)
    user = db.session.get(User, user_id)
    if not user or not can_view_profile_picture(user):
        abort(404)
    relative_path = (user.avatar_url or "").removeprefix("/static/")
    if not relative_path.startswith("uploads/"):
        abort(404)
    return send_from_directory(app.static_folder, relative_path)


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if "user_id" not in session:
        return redirect("/login")

    user = db.session.get(User, session["user_id"])
    if request.method == "POST":
        section = request.form.get("section")
        if section == "presence":
            user.show_online_status = request.form.get("show_online_status") == "on"
            user.show_last_seen = request.form.get("show_last_seen") == "on"
            user.show_read_receipts = True
            db.session.commit()
            active = user.id in online_user_ids()
            payload = {
                "user_id": user.id,
                "status": "online" if active and user.show_online_status else "offline",
                "last_active_at": user.last_active_at.isoformat() + "Z" if user.last_active_at and user.show_last_seen else "",
            }
            socketio.emit("user_status", payload, broadcast=True)
            flash("Privacy settings saved.", "success")
            return redirect("/settings")

        if section == "privacy":
            messages_from = request.form.get("allow_messages_from")
            avatar_visibility = request.form.get("avatar_visibility")
            if messages_from not in {"everyone", "friends", "nobody"} or avatar_visibility not in {"everyone", "friends", "nobody"}:
                flash("Choose valid privacy options.", "error")
            else:
                user.allow_messages_from = messages_from
                user.avatar_visibility = avatar_visibility
                user.discoverable_by_email = request.form.get("discoverable_by_email") == "on"
                user.show_friends = request.form.get("show_friends") == "on"
                user.show_birthday = request.form.get("show_birthday") == "on"
                db.session.commit()
                flash("Privacy choices saved.", "success")
                return redirect("/settings")

        if section == "notifications":
            user.notifications_enabled = request.form.get("notifications_enabled") == "on"
            db.session.commit()
            flash("Notification settings saved.", "success")
            return redirect("/settings")

        if section == "appearance":
            mode = request.form.get("appearance_mode")
            if mode not in {"light", "dark"}:
                flash("Choose light or dark mode.", "error")
            else:
                user.appearance_mode = mode
                db.session.commit()
                socketio.emit("appearance_updated", {"mode": mode}, to=f"user_{user.id}")
                flash("Appearance preference saved.", "success")
                return redirect("/settings")

        if section == "theme":
            theme = request.form.get("default_chat_theme")
            if theme not in CHAT_THEMES:
                flash("Choose a valid default chat theme.", "error")
            else:
                user.default_chat_theme = theme
                db.session.commit()
                flash("Default chat theme saved. Existing chat-specific choices stay as they are.", "success")
                return redirect("/settings")

        if section == "password":
            current_password = request.form.get("current_password") or ""
            new_password = request.form.get("new_password") or ""
            confirm_password = request.form.get("confirm_password") or ""
            if not check_password_hash(user.password, current_password):
                flash("Your current password is incorrect.", "error")
            elif not valid_new_password(new_password):
                flash(PASSWORD_REQUIREMENTS, "error")
            elif new_password != confirm_password:
                flash("The new passwords do not match.", "error")
            else:
                user.password = generate_password_hash(new_password)
                db.session.commit()
                flash("Password changed successfully.", "success")
                return redirect("/settings")

        if section == "delete_account":
            password = request.form.get("delete_password") or ""
            if not check_password_hash(user.password, password):
                flash("Enter your current password to delete your account.", "error")
            elif request.form.get("confirm_delete") != "on":
                flash("Confirm that you want to permanently delete your account.", "error")
            else:
                delete_user_account(user)
                session.clear()
                return redirect("/logged-out")

        if section == "retention":
            flash("Choose the shared disappearing-message timer inside each conversation.", "info")
            return redirect("/settings")

    blocked_rows = UserBlock.query.filter_by(blocker_id=user.id).all()
    blocked_users = [db.session.get(User, row.blocked_id) for row in blocked_rows]
    blocked_users = [person for person in blocked_users if person]
    blocked_ids = {person.id for person in blocked_users}
    all_accounts = User.query.filter(User.id != user.id).order_by(User.username).all()
    return render_template("settings.html", user=user, chat_themes=CHAT_THEMES,
                           blocked_users=blocked_users, blocked_ids=blocked_ids,
                           all_accounts=all_accounts)


def delete_user_account(user):
    uid = user.id
    posts = FeedPost.query.filter_by(user_id=uid).all()
    statuses = Status.query.filter_by(user_id=uid).all()
    owned_stickers = Sticker.query.filter_by(owner_id=uid).all()
    post_ids = [row.id for row in posts]
    status_ids = [row.id for row in statuses]
    status_poll_ids = [row.id for row in StatusPoll.query.filter(
        StatusPoll.status_id.in_(status_ids) if status_ids else False
    ).all()]
    post_media = PostMedia.query.filter(PostMedia.post_id.in_(post_ids)).all() if post_ids else []
    owned_sticker_ids = [row.id for row in owned_stickers]
    uploaded_media = [user.avatar_url]
    uploaded_media.extend(row.media_url for row in posts)
    uploaded_media.extend(row.media_url for row in post_media)
    uploaded_media.extend(row.media_url for row in statuses)
    uploaded_media.extend(
        row.value for row in owned_stickers if row.sticker_type == "image"
    )

    for viewers in chat_room_viewers.values():
        viewers.pop(uid, None)
    for sid in online_sessions.pop(uid, set()):
        socketio.server.disconnect(sid, namespace="/")

    owned_messages = Message.query.filter((Message.sender_id == uid) | (Message.receiver_id == uid)).all()
    for chat_message in owned_messages:
        delete_chat_poll_for_message(chat_message)
    Message.query.filter((Message.sender_id == uid) | (Message.receiver_id == uid)).delete(synchronize_session=False)
    streak_ids = [row.id for row in FriendStreak.query.filter(
        (FriendStreak.user_a_id == uid) | (FriendStreak.user_b_id == uid)
    ).all()]
    FriendStreakDay.query.filter(FriendStreakDay.streak_id.in_(streak_ids) if streak_ids else False).delete(synchronize_session=False)
    FriendStreak.query.filter((FriendStreak.user_a_id == uid) | (FriendStreak.user_b_id == uid)).delete(synchronize_session=False)
    Friendship.query.filter((Friendship.user_id == uid) | (Friendship.friend_id == uid)).delete(synchronize_session=False)
    UserBlock.query.filter((UserBlock.blocker_id == uid) | (UserBlock.blocked_id == uid)).delete(synchronize_session=False)
    ChatPreference.query.filter((ChatPreference.user_id == uid) | (ChatPreference.friend_id == uid)).delete(synchronize_session=False)
    ConversationArchive.query.filter((ConversationArchive.user_id == uid) | (ConversationArchive.peer_id == uid)).delete(synchronize_session=False)
    ConversationSetting.query.filter((ConversationSetting.user_a_id == uid) | (ConversationSetting.user_b_id == uid)).delete(synchronize_session=False)
    StatusPollVote.query.filter(
        (StatusPollVote.user_id == uid) |
        (StatusPollVote.poll_id.in_(status_poll_ids) if status_poll_ids else False)
    ).delete(synchronize_session=False)
    StatusPollOption.query.filter(StatusPollOption.poll_id.in_(status_poll_ids) if status_poll_ids else False).delete(synchronize_session=False)
    StatusPoll.query.filter(StatusPoll.id.in_(status_poll_ids) if status_poll_ids else False).delete(synchronize_session=False)
    StatusView.query.filter(
        (StatusView.viewer_id == uid) |
        (StatusView.status_id.in_(status_ids) if status_ids else False)
    ).delete(synchronize_session=False)
    StatusAudience.query.filter(
        (StatusAudience.user_id == uid) |
        (StatusAudience.status_id.in_(status_ids) if status_ids else False)
    ).delete(synchronize_session=False)
    StatusReaction.query.filter(
        (StatusReaction.user_id == uid) |
        (StatusReaction.status_id.in_(status_ids) if status_ids else False)
    ).delete(synchronize_session=False)
    Status.query.filter_by(user_id=uid).delete(synchronize_session=False)
    FeedComment.query.filter((FeedComment.user_id == uid) | (FeedComment.post_id.in_(post_ids) if post_ids else False)).delete(synchronize_session=False)
    FeedReaction.query.filter((FeedReaction.user_id == uid) | (FeedReaction.post_id.in_(post_ids) if post_ids else False)).delete(synchronize_session=False)
    FeedPostAudience.query.filter(
        (FeedPostAudience.user_id == uid) |
        (FeedPostAudience.post_id.in_(post_ids) if post_ids else False)
    ).delete(synchronize_session=False)
    PostMedia.query.filter(PostMedia.post_id.in_(post_ids) if post_ids else False).delete(synchronize_session=False)
    FeedPost.query.filter_by(user_id=uid).delete(synchronize_session=False)
    UserSticker.query.filter((UserSticker.user_id == uid) | (UserSticker.sticker_id.in_(owned_sticker_ids) if owned_sticker_ids else False)).delete(synchronize_session=False)
    StickerShare.query.filter((StickerShare.user_id == uid) | (StickerShare.sticker_id.in_(owned_sticker_ids) if owned_sticker_ids else False)).delete(synchronize_session=False)
    StickerReport.query.filter((StickerReport.reporter_id == uid) | (StickerReport.sticker_id.in_(owned_sticker_ids) if owned_sticker_ids else False)).delete(synchronize_session=False)
    Sticker.query.filter_by(owner_id=uid).delete(synchronize_session=False)
    db.session.delete(user)
    db.session.commit()

    # Remove files owned by the deleted account after the database transaction
    # succeeds. Only files within the application's upload directories qualify.
    uploads_root = os.path.realpath(os.path.join(app.static_folder, "uploads"))
    private_uploads_root = os.path.realpath(os.path.join(app.instance_path, "uploads"))
    for media_url in uploaded_media:
        if not media_url:
            continue
        if media_url.startswith("/static/uploads/"):
            file_path = os.path.realpath(os.path.join(app.static_folder, media_url.removeprefix("/static/")))
            allowed_root = uploads_root
        elif media_url.startswith("/private-uploads/posts/"):
            file_path = os.path.realpath(os.path.join(private_uploads_root, "posts", media_url.removeprefix("/private-uploads/posts/")))
            allowed_root = private_uploads_root
        elif media_url.startswith("/private-uploads/status/"):
            file_path = os.path.realpath(os.path.join(private_uploads_root, "status", media_url.removeprefix("/private-uploads/status/")))
            allowed_root = private_uploads_root
        else:
            continue
        if os.path.commonpath((allowed_root, file_path)) != allowed_root:
            continue
        try:
            if os.path.isfile(file_path):
                os.remove(file_path)
        except OSError:
            app.logger.warning("Could not remove uploaded file during account deletion: %s", file_path)


@app.route("/settings/block", methods=["POST"])
def block_user():
    if "user_id" not in session:
        return redirect("/login")
    uid = session["user_id"]
    try:
        blocked_id = int(request.form.get("user_id", ""))
    except (TypeError, ValueError):
        flash("Choose an account to block.", "error")
        return redirect("/settings")
    if blocked_id == uid or db.session.get(User, blocked_id) is None:
        flash("That account cannot be blocked.", "error")
        return redirect("/settings")
    if not UserBlock.query.filter_by(blocker_id=uid, blocked_id=blocked_id).first():
        db.session.add(UserBlock(blocker_id=uid, blocked_id=blocked_id))
        db.session.commit()
        socketio.emit("friendship_updated", {"other_user_id": uid, "action": "blocked"}, to=f"user_{blocked_id}")
    flash("Account blocked. They can no longer message or find your profile.", "success")
    return friend_action_redirect()


@app.route("/settings/unblock/<int:user_id>", methods=["POST"])
def unblock_user(user_id):
    if "user_id" not in session:
        return redirect("/login")
    row = UserBlock.query.filter_by(blocker_id=session["user_id"], blocked_id=user_id).first()
    if row:
        db.session.delete(row)
        db.session.commit()
        socketio.emit("friendship_updated", {"other_user_id": session["user_id"], "action": "unblocked"}, to=f"user_{user_id}")
        flash("Account unblocked.", "success")
    return friend_action_redirect()


@app.route("/chat/<int:fid>")
def chat(fid):
    if "user_id" not in session:
        return redirect("/login")

    uid = session["user_id"]
    friend = db.session.get(User, fid)

    if friend is None:
        abort(404)

    existing_conversation = Message.query.filter(
        (((Message.sender_id == uid) & (Message.receiver_id == fid)) |
         ((Message.sender_id == fid) & (Message.receiver_id == uid)))
    ).first() is not None
    blocked_by_me = UserBlock.query.filter_by(blocker_id=uid, blocked_id=fid).first() is not None
    blocked_me = UserBlock.query.filter_by(blocker_id=fid, blocked_id=uid).first() is not None
    chat_blocked = blocked_by_me or blocked_me
    if not (can_message(uid, fid) or can_message(fid, uid) or existing_conversation or chat_blocked):
        flash("You are not friends with that user", "error")
        return redirect("/friends")

    conversation_filter = (
        ((Message.sender_id == uid) & (Message.receiver_id == fid)) |
        ((Message.sender_id == fid) & (Message.receiver_id == uid))
    )
    expired = Message.query.filter(
        conversation_filter, Message.expires_at.isnot(None), Message.expires_at <= utcnow()
    ).all()
    for message in expired:
        remove_expired_message(message)
    if expired:
        db.session.commit()
    messages = Message.query.filter(conversation_filter).order_by(Message.id).all()
    poll_map = {int(message.content): chat_poll_payload(int(message.content), uid)
                for message in messages if message.message_type == "poll" and (message.content or "").isdigit()}

    ids = get_friends(uid)
    sidebar = User.query.filter(User.id.in_(ids)).all() if ids else []

    online_users = visible_online_user_ids(uid)
    friend_online = friend.id in online_users
    preference = ChatPreference.query.filter_by(user_id=uid, friend_id=fid).first()
    theme_name = preference.theme if preference and preference.theme in CHAT_THEMES else (db.session.get(User, uid).default_chat_theme or "forest")
    ensure_sticker_library()
    stickers = Sticker.query.filter(Sticker.is_active.isnot(False)).filter(
        (Sticker.owner_id.is_(None)) | (Sticker.owner_id == uid) |
        (Sticker.id.in_(db.session.query(StickerShare.sticker_id).filter_by(user_id=uid)))
    ).order_by(Sticker.owner_id.isnot(None), Sticker.pack, Sticker.name).all()
    sticker_ids = [item.id for item in stickers]
    user_stickers = UserSticker.query.filter_by(user_id=uid).filter(UserSticker.sticker_id.in_(sticker_ids)).all() if sticker_ids else []
    sticker_preferences = {item.sticker_id: item for item in user_stickers}
    sticker_map = {item.id: item for item in Sticker.query.filter(
        Sticker.id.in_([int(m.content) for m in messages if m.message_type == "sticker" and m.content.isdigit()])
    ).all()} if any(m.message_type == "sticker" and m.content.isdigit() for m in messages) else {}
    pending_remaining = pending_message_remaining(uid, fid)
    return render_template(
        "chat.html",
        friend=friend,
        friends=sidebar,
        messages=messages,
        current_user_id=uid,
        online_users=online_users,
        friend_activity=activity_label(friend, friend_online) if friend_online or friend.show_last_seen is not False else "Offline",
        chat_theme_name=theme_name,
        chat_theme=CHAT_THEMES[theme_name],
        chat_themes=CHAT_THEMES,
        stickers=stickers,
        sticker_preferences=sticker_preferences,
        sticker_map=sticker_map,
        pending_message_remaining=pending_remaining,
        chat_blocked=chat_blocked, blocked_by_me=blocked_by_me,
        poll_map=poll_map,
        viewing_setting=setting_payload(conversation_setting(uid, fid)),
    )


def ensure_sticker_library():
    existing = {item.name for item in Sticker.query.filter_by(owner_id=None).all()}
    for name, keywords, emoji, pack in STICKER_SEEDS:
        if name not in existing:
            db.session.add(Sticker(name=name, keywords=keywords, value=emoji,
                                   sticker_type="emoji", pack=pack))
    if len(existing) < len(STICKER_SEEDS):
        db.session.commit()


@app.route("/stickers/upload", methods=["POST"])
def upload_sticker():
    if "user_id" not in session:
        return redirect("/login")
    return_to = request.form.get("return_to", "/friends")
    if not return_to.startswith("/") or return_to.startswith("//"):
        return_to = "/friends"
    file = request.files.get("sticker_file")
    if not file or not file.filename:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify(ok=False, error="Choose an image to make a sticker"), 400
        flash("Choose an image to make a sticker", "error")
        return redirect(return_to)
    mime = (file.mimetype or "").lower()
    signatures = {
        "image/png": ("png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
        "image/jpeg": ("jpg", lambda b: b.startswith(b"\xff\xd8\xff")),
        "image/webp": ("webp", lambda b: b.startswith(b"RIFF") and b[8:12] == b"WEBP"),
        "image/gif": ("gif", lambda b: b.startswith((b"GIF87a", b"GIF89a"))),
    }
    data = file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024 or mime not in signatures or not signatures[mime][1](data):
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify(ok=False, error="Use a valid PNG, JPG, WebP, or animated GIF under 5 MB"), 400
        flash("Use a valid PNG, JPG, WebP, or animated GIF under 5 MB", "error")
        return redirect(return_to)
    folder = os.path.join(app.static_folder, "uploads", "stickers")
    os.makedirs(folder, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.{signatures[mime][0]}"
    with open(os.path.join(folder, filename), "wb") as image_file:
        image_file.write(data)
    name = (request.form.get("name") or "My sticker").strip()[:80] or "My sticker"
    keywords = (request.form.get("keywords") or name).strip()[:255]
    pack = (request.form.get("pack") or "My stickers").strip()[:60] or "My stickers"
    sticker = Sticker(owner_id=session["user_id"], name=name, keywords=keywords,
                      value=f"/static/uploads/stickers/{filename}",
                      sticker_type="image", pack=pack)
    db.session.add(sticker)
    db.session.flush()
    db.session.add(UserSticker(user_id=session["user_id"], sticker_id=sticker.id, favorite=True))
    db.session.commit()
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify(ok=True, sticker={"id": sticker.id, "name": sticker.name,
            "keywords": sticker.keywords, "value": sticker.value, "type": sticker.sticker_type,
            "pack": sticker.pack, "favorite": True})
    flash("Sticker added to My stickers", "success")
    return redirect(return_to)


@app.route("/stickers/<int:sticker_id>/favorite", methods=["POST"])
def favorite_sticker(sticker_id):
    if "user_id" not in session:
        return jsonify(ok=False), 401
    uid = session["user_id"]
    visible = Sticker.query.filter_by(id=sticker_id).filter(Sticker.is_active.isnot(False)).filter(
        (Sticker.owner_id.is_(None)) | (Sticker.owner_id == uid) |
        (Sticker.id.in_(db.session.query(StickerShare.sticker_id).filter_by(user_id=uid)))
    ).first()
    if not visible:
        return jsonify(ok=False), 404
    preference = UserSticker.query.filter_by(user_id=uid, sticker_id=sticker_id).first()
    if preference is None:
        preference = UserSticker(user_id=uid, sticker_id=sticker_id, favorite=True)
        db.session.add(preference)
    else:
        preference.favorite = not preference.favorite
    db.session.commit()
    return jsonify(ok=True, favorite=preference.favorite)


@app.route("/stickers/<int:sticker_id>/report", methods=["POST"])
def report_sticker(sticker_id):
    if "user_id" not in session:
        return jsonify(ok=False), 401
    sticker = db.session.get(Sticker, sticker_id)
    if not sticker or sticker.is_active is False or sticker.owner_id is None or sticker.owner_id == session["user_id"]:
        return jsonify(ok=False), 404
    if not StickerShare.query.filter_by(sticker_id=sticker_id, user_id=session["user_id"]).first():
        return jsonify(ok=False), 404
    db.session.add(StickerReport(sticker_id=sticker_id, reporter_id=session["user_id"],
                                 reason=(request.json or {}).get("reason", "Inappropriate sticker")[:255]))
    db.session.commit()
    return jsonify(ok=True)


@app.route("/stickers/<int:sticker_id>/delete", methods=["POST"])
def delete_sticker(sticker_id):
    if "user_id" not in session:
        return jsonify(ok=False), 401
    sticker = db.session.get(Sticker, sticker_id)
    if not sticker or sticker.owner_id != session["user_id"]:
        return jsonify(ok=False), 404
    sticker.is_active = False
    db.session.commit()
    return jsonify(ok=True)


@app.route("/stickers/packs/delete", methods=["POST"])
def delete_sticker_pack():
    if "user_id" not in session:
        return jsonify(ok=False), 401
    pack = ((request.json or {}).get("pack") or "").strip()[:60]
    if not pack:
        return jsonify(ok=False), 400
    owned = Sticker.query.filter_by(owner_id=session["user_id"], pack=pack).filter(
        Sticker.is_active.isnot(False)
    ).all()
    if not owned:
        return jsonify(ok=False), 404
    for sticker in owned:
        sticker.is_active = False
    db.session.commit()
    return jsonify(ok=True, count=len(owned))


@app.route("/stickers/packs/share", methods=["POST"])
def share_sticker_pack():
    if "user_id" not in session:
        return jsonify(ok=False), 401
    data = request.get_json(silent=True) or {}
    pack = (data.get("pack") or "").strip()[:60]
    try:
        friend_id = int(data.get("friend_id"))
    except (TypeError, ValueError):
        return jsonify(ok=False), 400
    uid = session["user_id"]
    if not pack or not are_friends(uid, friend_id):
        return jsonify(ok=False), 403
    stickers = Sticker.query.filter_by(owner_id=uid, pack=pack).filter(
        Sticker.is_active.isnot(False)
    ).all()
    if not stickers:
        return jsonify(ok=False), 404
    for sticker in stickers:
        if not StickerShare.query.filter_by(sticker_id=sticker.id, user_id=friend_id).first():
            db.session.add(StickerShare(sticker_id=sticker.id, user_id=friend_id))
        if not UserSticker.query.filter_by(user_id=friend_id, sticker_id=sticker.id).first():
            db.session.add(UserSticker(user_id=friend_id, sticker_id=sticker.id))
    db.session.commit()
    socketio.emit("sticker_pack_shared", {
        "sender_id": uid,
        "stickers": [{"id": item.id, "name": item.name, "keywords": item.keywords,
                      "value": item.value, "type": item.sticker_type,
                      "pack": item.pack, "owner_id": item.owner_id} for item in stickers],
    }, to=room(uid, friend_id))
    return jsonify(ok=True, count=len(stickers))


@app.route("/chat/<int:fid>/theme", methods=["POST"])
def update_chat_theme(fid):
    if "user_id" not in session:
        return jsonify(ok=False, error="Login required"), 401
    uid = session["user_id"]
    if not (can_message(uid, fid) or can_message(fid, uid)):
        return jsonify(ok=False, error="Chat unavailable"), 403

    data = request.get_json(silent=True) or request.form
    theme_name = data.get("theme")
    if theme_name not in CHAT_THEMES:
        return jsonify(ok=False, error="Unknown theme"), 400

    preference = ChatPreference.query.filter_by(user_id=uid, friend_id=fid).first()
    if preference is None:
        preference = ChatPreference(user_id=uid, friend_id=fid)
        db.session.add(preference)
    preference.theme = theme_name
    db.session.commit()
    return jsonify(ok=True, theme=theme_name)


@app.post("/chat/<int:fid>/photo")
def send_chat_photo(fid):
    if "user_id" not in session:
        return jsonify(ok=False, error="Log in to send a photo"), 401
    uid = session["user_id"]
    if not can_message(uid, fid):
        return jsonify(ok=False, error="Chat unavailable"), 403
    image = request.files.get("photo")
    if not image or not image.filename:
        return jsonify(ok=False, error="Choose a photo first"), 400
    mime = (image.mimetype or "").lower()
    signatures = {
        "image/png": ("png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
        "image/jpeg": ("jpg", lambda b: b.startswith(b"\xff\xd8\xff")),
        "image/gif": ("gif", lambda b: b.startswith((b"GIF87a", b"GIF89a"))),
        "image/webp": ("webp", lambda b: b.startswith(b"RIFF") and b[8:12] == b"WEBP"),
    }
    data = image.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024 or mime not in signatures or not signatures[mime][1](data):
        return jsonify(ok=False, error="Choose a valid JPG, PNG, GIF, or WebP photo under 10 MB"), 400
    reserved, remaining = reserve_pending_message_slot(uid, fid)
    if not reserved:
        return jsonify(ok=False, error="This chat cannot accept another message yet"), 403
    upload_dir = os.path.join(app.instance_path, "uploads", "chats")
    os.makedirs(upload_dir, exist_ok=True)
    now = utcnow()
    recipient = db.session.get(User, fid)
    room_name = room(uid, fid)
    viewing = bool(chat_room_viewers.get(room_name, {}).get(fid))
    retention = conversation_retention(uid, fid)
    message = Message(sender_id=uid, receiver_id=fid, content="", message_type="image", timestamp=now,
                      delivered_at=now if viewing or online_sessions.get(fid) else None,
                      read_at=None,
                      delete_after_seen=retention == "seen",
                      expires_at=message_expiry(retention, now),
                      read_receipt_hidden=False)
    db.session.add(message)
    db.session.flush()
    filename = f"{message.id}.{signatures[mime][0]}"
    with open(os.path.join(upload_dir, filename), "wb") as saved:
        saved.write(data)
    message.content = f"/chat/media/{message.id}"
    db.session.commit()
    record_friend_streak_message(uid, fid, now)
    payload = {"id": message.id, "content": message.content, "message_type": "image", "sender_id": uid,
               "receiver_id": fid, "timestamp": now.isoformat() + "Z",
               "receipt": "seen" if message.read_at and not message.read_receipt_hidden else ("delivered" if message.delivered_at else "sent")}
    payload["expires_at"] = message.expires_at.isoformat() + "Z" if message.expires_at else None
    socketio.emit("receive_message", payload, to=room_name)
    socketio.emit("inbox_message", payload, to=f"user_{fid}")
    emit_unread_count(uid, fid)
    emit_unread_count(fid, uid)
    return jsonify(ok=True, message=payload, remaining=remaining)


@app.get("/chat/media/<int:message_id>")
def serve_chat_media(message_id):
    if "user_id" not in session:
        abort(401)
    message = db.session.get(Message, message_id)
    uid = session["user_id"]
    if not message_available(message) or message.message_type != "image" or uid not in {message.sender_id, message.receiver_id}:
        abort(404)
    filename = next((f"{message.id}.{ext}" for ext in ("png", "jpg", "gif", "webp")
                     if os.path.isfile(os.path.join(app.instance_path, "uploads", "chats", f"{message.id}.{ext}"))), None)
    if filename is None:
        abort(404)
    response = send_from_directory(os.path.join(app.instance_path, "uploads", "chats"), filename, max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def chat_poll_payload(poll_id, viewer_id):
    poll = db.session.get(ChatPoll, poll_id)
    if not poll:
        return None
    message = db.session.get(Message, poll.message_id)
    if not message_available(message) or viewer_id not in {message.sender_id, message.receiver_id}:
        return None
    options = ChatPollOption.query.filter_by(poll_id=poll.id).order_by(ChatPollOption.id).all()
    votes = ChatPollVote.query.filter_by(poll_id=poll.id).all()
    mine = next((vote.option_id for vote in votes if vote.user_id == viewer_id), None)
    return {"id": poll.id, "message_id": message.id, "question": poll.question,
            "options": [{"id": option.id, "label": option.label,
                         "votes": sum(vote.option_id == option.id for vote in votes)} for option in options],
            "total": len(votes), "my_vote": mine}


@app.post("/chat/<int:fid>/poll")
def create_chat_poll(fid):
    if "user_id" not in session:
        return jsonify(ok=False, error="Log in to create a poll"), 401
    uid = session["user_id"]
    if not can_message(uid, fid):
        return jsonify(ok=False, error="Chat unavailable"), 403
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    options = list(dict.fromkeys((str(item).strip()[:100] for item in (data.get("options") or []) if str(item).strip())))
    if not question or len(question) > 200 or not 2 <= len(options) <= 6:
        return jsonify(ok=False, error="Add a question and 2–6 different answer options"), 400
    reserved, _remaining = reserve_pending_message_slot(uid, fid)
    if not reserved:
        return jsonify(ok=False, error="This chat cannot accept another message yet"), 403
    now = utcnow()
    retention = conversation_retention(uid, fid)
    recipient = db.session.get(User, fid)
    room_name = room(uid, fid)
    viewing = bool(chat_room_viewers.get(room_name, {}).get(fid))
    message = Message(sender_id=uid, receiver_id=fid, content="", message_type="poll", timestamp=now,
                      delivered_at=now if viewing or online_sessions.get(fid) else None,
                      read_at=None,
                      delete_after_seen=retention == "seen",
                      expires_at=message_expiry(retention, now),
                      read_receipt_hidden=False)
    db.session.add(message)
    db.session.flush()
    poll = ChatPoll(message_id=message.id, question=question)
    db.session.add(poll)
    db.session.flush()
    db.session.add_all(ChatPollOption(poll_id=poll.id, label=label) for label in options)
    message.content = str(poll.id)
    db.session.commit()
    record_friend_streak_message(uid, fid, now)
    payload = {"id": message.id, "sender_id": uid, "receiver_id": fid, "content": message.content,
               "message_type": "poll", "poll": chat_poll_payload(poll.id, uid),
               "receipt": "seen" if message.read_at and not message.read_receipt_hidden else ("delivered" if message.delivered_at else "sent")}
    payload["expires_at"] = message.expires_at.isoformat() + "Z" if message.expires_at else None
    socketio.emit("receive_message", payload, to=room(uid, fid))
    socketio.emit("inbox_message", payload, to=f"user_{fid}")
    emit_unread_count(uid, fid)
    emit_unread_count(fid, uid)
    return jsonify(ok=True, poll=payload["poll"])


@app.post("/chat/polls/<int:poll_id>/vote")
def vote_chat_poll(poll_id):
    if "user_id" not in session:
        return jsonify(ok=False, error="Log in to vote"), 401
    uid = session["user_id"]
    poll = db.session.get(ChatPoll, poll_id)
    message = db.session.get(Message, poll.message_id) if poll else None
    if not poll or not message_available(message) or uid not in {message.sender_id, message.receiver_id}:
        abort(404)
    data = request.get_json(silent=True) or {}
    option = db.session.get(ChatPollOption, data.get("option_id"))
    if not option or option.poll_id != poll.id:
        return jsonify(ok=False, error="Choose one of the poll options"), 400
    vote = ChatPollVote.query.filter_by(poll_id=poll.id, user_id=uid).first()
    if vote:
        vote.option_id = option.id
    else:
        db.session.add(ChatPollVote(poll_id=poll.id, option_id=option.id, user_id=uid))
    db.session.commit()
    payload = chat_poll_payload(poll.id, uid)
    socketio.emit("poll_update", payload, to=room(message.sender_id, message.receiver_id))
    return jsonify(ok=True, poll=payload)


def remove_expired_message(message):
    deleted = Message.query.filter(Message.id == message.id, Message.expires_at.isnot(None),
        Message.expires_at <= utcnow()).delete(synchronize_session=False)
    if not deleted:
        return
    delete_chat_poll_for_message(message)
    if message.message_type == "image":
        for ext in ("png", "jpg", "gif", "webp"):
            try:
                os.remove(os.path.join(app.instance_path, "uploads", "chats", f"{message.id}.{ext}"))
            except FileNotFoundError:
                pass
            except OSError:
                app.logger.warning("Could not remove expired private photo %s", message.id)
    db.session.expunge(message)


def expire_messages_loop():
    while True:
        socketio.sleep(1)
        with app.app_context():
            expired = Message.query.filter(
                Message.expires_at.isnot(None), Message.expires_at <= utcnow()
            ).all()
            for message in expired:
                socketio.emit(
                    "message_deleted",
                    {"id": message.id},
                    to=room(message.sender_id, message.receiver_id),
                )
                remove_expired_message(message)
            if expired:
                db.session.commit()
            db.session.remove()


# ======================
# SOCKET EVENTS
# ======================
@socketio.on("connect")
def on_connect():
    global expiry_cleanup_started
    if not expiry_cleanup_started:
        expiry_cleanup_started = True
        socketio.start_background_task(expire_messages_loop)

    uid = socket_user()
    if uid:
        join_room(f"user_{uid}")
        sessions = online_sessions.setdefault(uid, set())
        was_offline = not sessions
        sessions.add(request.sid)
        pending = Message.query.filter_by(receiver_id=uid, delivered_at=None).filter(or_(Message.message_type.is_(None), Message.message_type != "system")).all()
        for message in pending:
            message.delivered_at = utcnow()
        db.session.commit()
        for sender_id in {m.sender_id for m in pending}:
            socketio.emit("receipt_update", {"message_ids": [m.id for m in pending if m.sender_id == sender_id],
                          "status": "delivered"}, to=room(uid, sender_id))
        if was_offline:
            user = db.session.get(User, uid)
            if user and user.show_online_status is not False:
                emit("user_status", {"user_id": uid, "status": "online"}, broadcast=True)
            else:
                emit("user_status", {
                    "user_id": uid, "status": "offline",
                    "last_active_at": user.last_active_at.isoformat() + "Z" if user and user.last_active_at and user.show_last_seen is not False else "",
                }, broadcast=True)


@socketio.on("disconnect")
def on_disconnect():
    uid = socket_user()
    if uid:
        for room_name, viewers in list(chat_room_viewers.items()):
            user_sids = viewers.get(uid)
            if user_sids:
                user_sids.discard(request.sid)
                if not user_sids:
                    viewers.pop(uid, None)
                if not viewers:
                    chat_room_viewers.pop(room_name, None)
        sessions = online_sessions.get(uid, set())
        sessions.discard(request.sid)
        if not sessions:
            online_sessions.pop(uid, None)
            last_active = utcnow()
            user = db.session.get(User, uid)
            if user:
                user.last_active_at = last_active
                db.session.commit()
            emit("user_status", {
                "user_id": uid,
                "status": "offline",
                "last_active_at": last_active.isoformat() + "Z" if user and user.show_last_seen is not False else "",
            }, broadcast=True)


@socketio.on("join")
def on_join(data):
    uid = socket_user()
    fid = peer_id(data)
    if uid is None or not (can_message(uid, fid) or can_message(fid, uid)):
        return

    # The room is derived server-side -- never trust a client-supplied name.
    room_name = room(uid, fid)
    join_room(room_name)
    viewers = chat_room_viewers.setdefault(room_name, {})
    viewers.setdefault(uid, set()).add(request.sid)

    messages = Message.query.filter(
        ((Message.sender_id == uid) & (Message.receiver_id == fid)) |
        ((Message.sender_id == fid) & (Message.receiver_id == uid)),
        or_(Message.message_type.is_(None), Message.message_type != "system"),
        Message.expires_at.is_(None) | (Message.expires_at > utcnow())
    ).all()
    for message in messages:
        if message.receiver_id == uid:
            message.delivered_at = message.delivered_at or utcnow()
    db.session.commit()
    for status in ("sent", "delivered", "seen"):
        ids = [m.id for m in messages if
               ("seen" if m.read_at else "delivered" if m.delivered_at else "sent") == status]
        if ids:
            emit("receipt_update", {"message_ids": ids, "status": status}, room=room_name)
    emit("viewing_setting", {"friend_id": fid, "setting": setting_payload(conversation_setting(uid, fid))})
    emit_unread_count(uid, fid)
    return {"ok": True}


@socketio.on("messages_viewed")
def on_messages_viewed(data):
    uid = socket_user()
    fid = peer_id(data)
    if uid is None or fid is None or request.sid not in chat_room_viewers.get(room(uid, fid), {}).get(uid, set()):
        return
    ids = data.get("message_ids")
    if not isinstance(ids, list) or len(ids) > 200 or any(type(i) is not int for i in ids):
        return
    now = utcnow()
    messages = Message.query.filter(Message.id.in_(ids), Message.sender_id == fid,
        Message.receiver_id == uid, Message.read_at.is_(None), or_(Message.message_type.is_(None), Message.message_type != "system"),
        Message.expires_at.is_(None) | (Message.expires_at > now)).all()
    for message in messages:
        message.delivered_at = message.delivered_at or now
        message.read_at = now
        message.read_receipt_hidden = False
        if message.delete_after_seen:
            message.expires_at = now
    db.session.commit()
    if messages:
        emit("receipt_update", {"message_ids": [m.id for m in messages], "status": "seen"}, room=room(uid, fid))
        emit("message_expiration", {"messages": [{"id": m.id, "expires_at": m.expires_at.isoformat() + "Z"}
              for m in messages if m.delete_after_seen and m.expires_at]}, room=room(uid, fid))
        immediate_ids = [m.id for m in messages if m.delete_after_seen]
        if immediate_ids:
            emit("message_deleted", {"ids": immediate_ids}, room=room(uid, fid))
    emit_unread_count(uid, fid)


@socketio.on("send_message")
def handle_send_message(data):
    uid, fid = valid_peer(data)
    if uid is None:
        return

    content = (data.get("content") or "").strip()
    if not content:
        return

    slot_reserved, remaining = reserve_pending_message_slot(uid, fid)
    if not slot_reserved:
        emit_pending_message_status(uid, fid)
        return

    # sender_id comes from the session, so a client cannot impersonate.
    sender = db.session.get(User, uid)
    retention = conversation_retention(uid, fid)
    now = utcnow()
    recipient_is_viewing = bool(
        chat_room_viewers.get(room(uid, fid), {}).get(fid)
    )
    recipient = db.session.get(User, fid)
    msg = Message(
        sender_id=uid,
        receiver_id=fid,
        content=content[:MAX_MESSAGE_LEN],
        message_type="text",
        timestamp=now,
        expires_at=message_expiry(retention, now),
        delete_after_seen=retention == "seen",
        read_receipt_hidden=False,
    )
    mark_message_delivery(msg, fid, recipient, room(uid, fid), now)

    db.session.add(msg)
    db.session.commit()
    record_friend_streak_message(uid, fid, now)
    if remaining is not None:
        emit_pending_message_status(uid, fid)

    emit("receive_message", {
        "id": msg.id,
        "content": msg.content,
        "message_type": msg.message_type or "text",
        "sender_id": msg.sender_id,
        "receiver_id": msg.receiver_id,
        "time": msg.timestamp.strftime("%H:%M"),
        "receipt": "seen" if msg.read_at and not msg.read_receipt_hidden else ("delivered" if msg.delivered_at else "sent"),
        "expires_at": msg.expires_at.isoformat() if msg.expires_at else None,
    }, room=room(uid, fid))
    notify_inbox(fid, {"sender_id": uid, "receiver_id": fid, "message_id": msg.id,
                       "is_unread": msg.read_at is None, "content": msg.content,
                       "message_type": msg.message_type or "text"})


@socketio.on("send_sticker")
def handle_send_sticker(data):
    uid, fid = valid_peer(data)
    if uid is None:
        return
    try:
        sticker_id = int(data.get("sticker_id"))
    except (TypeError, ValueError, AttributeError):
        return
    sticker = db.session.get(Sticker, sticker_id)
    if not sticker or sticker.is_active is False:
        return
    if sticker.owner_id is not None and sticker.owner_id != uid and not StickerShare.query.filter_by(
        sticker_id=sticker_id, user_id=uid
    ).first():
        return

    slot_reserved, remaining = reserve_pending_message_slot(uid, fid)
    if not slot_reserved:
        emit_pending_message_status(uid, fid)
        return

    now = utcnow()
    sender = db.session.get(User, uid)
    recipient = db.session.get(User, fid)
    retention = conversation_retention(uid, fid)
    room_name = room(uid, fid)
    recipient_is_viewing = bool(chat_room_viewers.get(room_name, {}).get(fid))
    message = Message(sender_id=uid, receiver_id=fid, content=str(sticker.id),
                      message_type="sticker", timestamp=now,
                      expires_at=message_expiry(retention, now),
                      delete_after_seen=retention == "seen",
                      read_receipt_hidden=False)
    mark_message_delivery(message, fid, recipient, room_name, now)
    preference = UserSticker.query.filter_by(user_id=uid, sticker_id=sticker_id).first()
    if preference is None:
        preference = UserSticker(user_id=uid, sticker_id=sticker_id)
        db.session.add(preference)
    preference.recent_at = now
    recipient_preference = UserSticker.query.filter_by(user_id=fid, sticker_id=sticker_id).first()
    if recipient_preference is None:
        recipient_preference = UserSticker(user_id=fid, sticker_id=sticker_id)
        db.session.add(recipient_preference)
    recipient_preference.recent_at = now
    if sticker.owner_id is not None and not StickerShare.query.filter_by(sticker_id=sticker_id, user_id=fid).first():
        db.session.add(StickerShare(sticker_id=sticker_id, user_id=fid))
    db.session.add(message)
    db.session.commit()
    record_friend_streak_message(uid, fid, now)
    if remaining is not None:
        emit_pending_message_status(uid, fid)
    payload = {"id": message.id, "content": message.content, "message_type": "sticker",
               "sender_id": uid, "receiver_id": fid, "time": now.strftime("%H:%M"),
               "receipt": "seen" if message.read_at and not message.read_receipt_hidden else ("delivered" if message.delivered_at else "sent"),
               "sticker": {"id": sticker.id, "name": sticker.name, "keywords": sticker.keywords,
                           "value": sticker.value, "type": sticker.sticker_type,
                           "pack": sticker.pack, "owner_id": sticker.owner_id}}
    payload["expires_at"] = message.expires_at.isoformat() + "Z" if message.expires_at else None
    emit("receive_message", payload, room=room_name)
    notify_inbox(fid, {"sender_id": uid, "receiver_id": fid, "message_id": message.id,
                       "is_unread": message.read_at is None, "content": sticker.name,
                       "message_type": "sticker"})


@socketio.on("edit_message")
def handle_edit_message(data):
    uid, fid = valid_peer(data)
    if uid is None:
        return
    try:
        message_id = int(data.get("message_id"))
    except (TypeError, ValueError):
        return

    msg = Message.query.filter_by(
        id=message_id, sender_id=uid, receiver_id=fid
    ).first()
    content = (data.get("content") or "").strip()
    if not message_available(msg) or msg.message_type not in {None, "text"} or not content:
        return

    content = content[:MAX_MESSAGE_LEN]
    if content == msg.content:
        return

    msg.content = content
    msg.edited_at = utcnow()
    db.session.commit()
    emit("message_updated", {
        "id": msg.id,
        "content": msg.content,
    }, room=room(uid, fid))


@socketio.on("delete_message")
def handle_delete_message(data):
    uid, fid = valid_peer(data)
    if uid is None:
        return {"ok": False}
    try:
        message_id = int(data.get("message_id"))
    except (TypeError, ValueError):
        return {"ok": False}

    msg = Message.query.filter_by(id=message_id).filter(
        ((Message.sender_id == uid) & (Message.receiver_id == fid)) |
        ((Message.sender_id == fid) & (Message.receiver_id == uid))
    ).first()
    if msg is None or msg.message_type == "system":
        return {"ok": False}

    delete_chat_poll_for_message(msg)
    db.session.delete(msg)
    db.session.commit()
    emit("message_deleted", {"id": message_id}, room=room(uid, fid))
    return {"ok": True}


@socketio.on("forward_message")
def handle_forward_message(data):
    uid, source_friend_id = valid_peer(data)
    if uid is None:
        return {"ok": False}
    try:
        message_id = int(data.get("message_id"))
        target_id = int(data.get("target_id"))
    except (TypeError, ValueError):
        return {"ok": False}
    if not can_message(uid, target_id):
        return {"ok": False}

    source = Message.query.filter_by(id=message_id).filter(
        ((Message.sender_id == uid) & (Message.receiver_id == source_friend_id)) |
        ((Message.sender_id == source_friend_id) & (Message.receiver_id == uid))
    ).first()
    if not message_available(source) or source.message_type not in {"text", "image", "sticker"}:
        return {"ok": False}

    slot_reserved, remaining = reserve_pending_message_slot(uid, target_id)
    if not slot_reserved:
        emit_pending_message_status(uid, target_id)
        target = db.session.get(User, target_id)
        return {"ok": False, "error": "message_limit",
                "recipient_name": target.username if target else "your friend"}

    target_room = room(uid, target_id)
    target_is_viewing = bool(chat_room_viewers.get(target_room, {}).get(target_id))
    sender = db.session.get(User, uid)
    recipient = db.session.get(User, target_id)
    retention = conversation_retention(uid, target_id)
    now = utcnow()
    forwarded_sticker = db.session.get(Sticker, int(source.content)) if source.message_type == "sticker" and source.content.isdigit() else None
    if source.message_type == "sticker" and (not forwarded_sticker or forwarded_sticker.is_active is False):
        return {"ok": False}
    forwarded = Message(
        sender_id=uid,
        receiver_id=target_id,
        content=source.content if source.message_type == "sticker" else ("↪ Forwarded: " + source.content)[:MAX_MESSAGE_LEN],
        message_type=source.message_type or "text",
        timestamp=now,
        expires_at=message_expiry(retention, now),
        delete_after_seen=retention == "seen",
        read_receipt_hidden=False,
    )
    mark_message_delivery(forwarded, target_id, recipient, target_room, now)
    if forwarded_sticker:
        target_preference = UserSticker.query.filter_by(user_id=target_id, sticker_id=forwarded_sticker.id).first()
        if target_preference is None:
            target_preference = UserSticker(user_id=target_id, sticker_id=forwarded_sticker.id)
            db.session.add(target_preference)
        target_preference.recent_at = now
        if forwarded_sticker.owner_id is not None and not StickerShare.query.filter_by(
            sticker_id=forwarded_sticker.id, user_id=target_id
        ).first():
            db.session.add(StickerShare(sticker_id=forwarded_sticker.id, user_id=target_id))
    db.session.add(forwarded)
    db.session.flush()
    if source.message_type == "image":
        directory = os.path.join(app.instance_path, "uploads", "chats")
        original = next((os.path.join(directory, f"{source.id}.{ext}") for ext in ("png", "jpg", "gif", "webp")
                         if os.path.isfile(os.path.join(directory, f"{source.id}.{ext}"))), None)
        if not original:
            db.session.rollback()
            return {"ok": False}
        shutil.copyfile(original, os.path.join(directory, f"{forwarded.id}{os.path.splitext(original)[1]}"))
        forwarded.content = f"/chat/media/{forwarded.id}"
    db.session.commit()
    record_friend_streak_message(uid, target_id, now)
    if remaining is not None:
        emit_pending_message_status(uid, target_id)

    payload = {
        "id": forwarded.id,
        "content": forwarded.content,
        "sender_id": uid,
        "receiver_id": target_id,
        "time": forwarded.timestamp.strftime("%H:%M"),
        "message_type": forwarded.message_type,
        "receipt": "seen" if forwarded.read_at and not forwarded.read_receipt_hidden else ("delivered" if forwarded.delivered_at else "sent"),
        "expires_at": forwarded.expires_at.isoformat() if forwarded.expires_at else None,
    }
    if forwarded_sticker:
        payload["sticker"] = {"id": forwarded_sticker.id, "name": forwarded_sticker.name,
                              "keywords": forwarded_sticker.keywords, "value": forwarded_sticker.value,
                              "type": forwarded_sticker.sticker_type, "pack": forwarded_sticker.pack,
                              "owner_id": forwarded_sticker.owner_id}
    emit("receive_message", payload, room=target_room)
    notify_inbox(target_id, {"sender_id": uid, "receiver_id": target_id, "message_id": forwarded.id,
                             "is_unread": forwarded.read_at is None, "content": forwarded.content,
                             "message_type": forwarded.message_type or "text"})
    return {"ok": True}


@socketio.on("typing")
def on_typing(data):
    uid, fid = valid_peer(data)
    if uid is None:
        return

    emit("typing", {"user": uid}, room=room(uid, fid), include_self=False)


@socketio.on("stop_typing")
def on_stop_typing(data):
    uid, fid = valid_peer(data)
    if uid is None:
        return

    emit("stop_typing", {"user": uid}, room=room(uid, fid), include_self=False)


def pick_port(preferred=5000, tries=20):
    """`preferred`, or the first free port above it if it is already taken.

    Port 5000 is a popular squatter -- macOS AirPlay and, on Windows, any
    service that bound it first. Losing that race is not this app's fault, and
    the failure mode (`bind` dying with "access permissions" or "address
    already in use") is cryptic. Probing here turns it into a non-event.

    Deliberately no SO_REUSEADDR: on Windows that lets `bind` appear to succeed
    against a port another process holds exclusively, which is exactly the case
    we are trying to detect.
    """
    for port in range(preferred, preferred + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port

    return preferred


def migrate_legacy_status_media():
    """Move referenced public status files to private storage without loss.

    A status row is redirected to the private copy only after the copy verifies
    and the new URL commits. The old static file is removed only when no rows
    still reference it, making this safe to retry after an interrupted startup.
    """
    os.makedirs(os.path.join(app.instance_path, "uploads", "status"), exist_ok=True)

    def digest(path):
        value = hashlib.sha256()
        with open(path, "rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                value.update(chunk)
        return value.digest()

    legacy_rows = Status.query.filter(Status.media_url.like("/static/uploads/status/%")).all()
    for status in legacy_rows:
        old_url = status.media_url
        source_location = status_upload_location(old_url)
        if not source_location:
            app.logger.warning("Skipping an unsafe legacy status media path on update %s", status.id)
            continue
        source_path = os.path.join(*source_location)
        if not os.path.isfile(source_path):
            app.logger.warning("Legacy status media file is missing for update %s", status.id)
            continue

        private_root = os.path.realpath(os.path.join(app.instance_path, "uploads", "status"))
        filename = source_location[1]
        destination_path = os.path.realpath(os.path.join(private_root, filename))
        if os.path.commonpath((private_root, destination_path)) != private_root:
            continue
        if os.path.exists(destination_path) and digest(source_path) != digest(destination_path):
            filename = f"{uuid.uuid4().hex}{os.path.splitext(filename)[1]}"
            destination_path = os.path.join(private_root, filename)
        try:
            if not os.path.exists(destination_path):
                shutil.copy2(source_path, destination_path)
            if digest(source_path) != digest(destination_path):
                app.logger.error("Status media copy verification failed for update %s", status.id)
                continue
            status.media_url = f"/private-uploads/status/{filename}"
            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception("Could not migrate status media for update %s", status.id)
            continue

        if not Status.query.filter_by(media_url=old_url).first():
            try:
                os.remove(source_path)
            except FileNotFoundError:
                pass
            except OSError:
                app.logger.warning("Could not remove migrated public status media: %s", old_url)


# ======================
# RUN SERVER
# ======================
# Run this at import time, not just under __main__: gunicorn and `flask run`
# only import the module, and without this they would serve an app whose
# tables (or columns) do not exist yet.
from opportunity_routes import configure_opportunities
from ai_service import configure_chat_ai


def can_use_chat_ai(user_id, peer_id):
    if not peer_id or peer_id == user_id or db.session.get(User, peer_id) is None or is_blocked(user_id, peer_id):
        return False
    has_conversation = Message.query.filter(
        ((Message.sender_id == user_id) & (Message.receiver_id == peer_id)) |
        ((Message.sender_id == peer_id) & (Message.receiver_id == user_id))
    ).first() is not None
    return can_message(user_id, peer_id) or can_message(peer_id, user_id) or has_conversation

if "opportunities" not in app.blueprints:
    app.register_blueprint(configure_opportunities(
        db,
        user=User,
        professional_profile=ProfessionalProfile,
        opportunity=Opportunity,
        application=OpportunityApplication,
        media=OpportunityMedia,
        interest=OpportunityInterest,
        saved=SavedOpportunity,
        like=OpportunityLike,
        comment=OpportunityComment,
        now_function=utcnow,
    ))
if "chat_ai" not in app.blueprints:
    app.register_blueprint(configure_chat_ai(
        db, user_model=User, usage_model=AIUsage,
        conversation_access=can_use_chat_ai, now_function=utcnow,
    ))

with app.app_context():
    _added = ensure_schema()
    if _added:
        print("Schema updated: " + ", ".join(_added))
    migrate_legacy_status_media()


if __name__ == "__main__":
    # PORT pins a specific port (containers, tunnels); otherwise take the first
    # free one at or above 5000 and say so when that is not 5000.
    if os.environ.get("PORT"):
        _port = int(os.environ["PORT"])
    else:
        # Resolve once, then hand the answer to the reloader's child through the
        # environment. Re-probing on every reload would walk the port upward:
        # the outgoing child still holds the old port for an instant, so the
        # fresh probe sees it as busy and takes the next one.
        _port = int(os.environ.get("_CHATTI_PORT") or pick_port())
        os.environ["_CHATTI_PORT"] = str(_port)

        if _port != 5000 and not os.environ.get("WERKZEUG_RUN_MAIN"):
            print(f"Port 5000 is busy -- starting on http://127.0.0.1:{_port} instead.")

    socketio.run(app, host="127.0.0.1", port=_port, debug=True)
