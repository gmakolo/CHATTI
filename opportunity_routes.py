"""Professional profiles and opportunity marketplace routes for CHATTI."""
import os
import re
import uuid
import zipfile
from datetime import date
from io import BytesIO

from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, send_file, session, url_for)
from sqlalchemy import or_
from werkzeug.utils import secure_filename

opportunities_bp = Blueprint("opportunities", __name__, url_prefix="/opportunities")
# Dependencies are supplied by app.py after all models have been defined. This
# keeps this module importable while app.py is running as either `app` or `__main__`.
db = User = ProfessionalProfile = Opportunity = OpportunityApplication = None
OpportunityMedia = OpportunityInterest = SavedOpportunity = OpportunityLike = OpportunityComment = None
utcnow = None
KINDS = {"job", "project", "investment", "freelance"}
STATUSES = {"submitted", "under_review", "shortlisted", "rejected", "accepted"}
EMPLOYMENT_TYPES = {"Full-time", "Part-time", "Internship", "Remote", "Contract"}
CV_TYPES = {
    ".pdf": ("application/pdf", lambda data: data.startswith(b"%PDF-")),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",
              lambda data: data.startswith(b"PK") and zipfile.is_zipfile(BytesIO(data))),
}
MAX_CV_BYTES = 8 * 1024 * 1024
MAX_PITCH_BYTES = 12 * 1024 * 1024
MAX_PROJECT_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_SIGNATURES = {
    ".jpg": lambda data: data.startswith(b"\xff\xd8\xff"),
    ".jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
    ".png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
    ".webp": lambda data: data.startswith(b"RIFF") and data[8:12] == b"WEBP",
}


def configure_opportunities(database, *, user, professional_profile, opportunity,
                            application, media, interest, saved, like, comment,
                            now_function):
    """Bind app-owned models without importing app.py back into this module."""
    global db, User, ProfessionalProfile, Opportunity, OpportunityApplication
    global OpportunityMedia, OpportunityInterest, SavedOpportunity
    global OpportunityLike, OpportunityComment, utcnow
    db = database
    User = user
    ProfessionalProfile = professional_profile
    Opportunity = opportunity
    OpportunityApplication = application
    OpportunityMedia = media
    OpportunityInterest = interest
    SavedOpportunity = saved
    OpportunityLike = like
    OpportunityComment = comment
    utcnow = now_function
    return opportunities_bp


def _user_id():
    return session.get("user_id")


def _need_login():
    if not _user_id():
        return redirect(url_for("login", next=request.path))
    return None


def _clip(value, length):
    return (value or "").strip()[:length]


def _safe_url(value, max_length=500):
    value = _clip(value, max_length)
    if not value:
        return None
    if not re.match(r"^https?://", value, re.IGNORECASE):
        raise ValueError("Links must start with https:// or http://")
    return value


def _private_upload_dir():
    return os.path.join(current_app.instance_path, "uploads", "opportunities")


def _save_upload(upload, allowed, max_bytes, label):
    if not upload or not upload.filename:
        return None, None
    original = secure_filename(upload.filename)[:255]
    ext = os.path.splitext(original)[1].lower()
    if ext not in allowed:
        raise ValueError(f"Choose an allowed {label} file")
    data = upload.stream.read(max_bytes + 1)
    if not data or len(data) > max_bytes:
        raise ValueError(f"{label.title()} file is empty or exceeds {max_bytes // (1024 * 1024)} MB")
    mime, validate = allowed[ext] if isinstance(allowed[ext], tuple) else (None, allowed[ext])
    if not validate(data):
        raise ValueError(f"The {label} file content does not match its file type")
    os.makedirs(_private_upload_dir(), exist_ok=True)
    stored = f"{uuid.uuid4().hex}{ext}"
    with open(os.path.join(_private_upload_dir(), stored), "xb") as output:
        output.write(data)
    return stored, original


def _safe_private_path(filename):
    if not filename or os.path.basename(filename) != filename:
        return None
    root = os.path.realpath(_private_upload_dir())
    path = os.path.realpath(os.path.join(root, filename))
    return path if os.path.commonpath((root, path)) == root and os.path.isfile(path) else None


def _profile_for(user_id):
    return ProfessionalProfile.query.filter_by(user_id=user_id).first()


def _csv(value, limit=2000):
    return ", ".join(dict.fromkeys(part.strip()[:60] for part in (value or "").split(",") if part.strip()))[:limit]


def _user_for(item):
    return db.session.get(User, item.owner_id)


@opportunities_bp.get("")
def index():
    viewer = _user_id()
    section = request.args.get("type", "all")
    query_text = _clip(request.args.get("q"), 100)
    skill = _clip(request.args.get("skill"), 80)
    location = _clip(request.args.get("location"), 100)
    category = _clip(request.args.get("category"), 100)
    page = max(1, request.args.get("page", 1, type=int) or 1)
    per_page = 12
    items, candidates = [], []
    total = 0
    if section == "candidates":
        profiles = ProfessionalProfile.query.join(User, User.id == ProfessionalProfile.user_id).filter(
            ProfessionalProfile.visibility.in_(["public", "members"] if viewer else ["public"])
        )
        if skill:
            profiles = profiles.filter(ProfessionalProfile.skills.ilike(f"%{skill}%"))
        if query_text:
            profiles = profiles.filter(or_(ProfessionalProfile.title.ilike(f"%{query_text}%"),
                                            ProfessionalProfile.skills.ilike(f"%{query_text}%"),
                                            ProfessionalProfile.opportunity_interest.ilike(f"%{query_text}%")))
        total = profiles.count()
        candidates = profiles.order_by(ProfessionalProfile.updated_at.desc(), ProfessionalProfile.id.desc()).offset((page - 1) * per_page).limit(per_page).all()
    else:
        listings = Opportunity.query.filter_by(status="open")
        if section in KINDS:
            listings = listings.filter_by(kind=section)
        if query_text:
            like = f"%{query_text}%"
            listings = listings.filter(or_(Opportunity.title.ilike(like), Opportunity.description.ilike(like),
                                            Opportunity.skills.ilike(like), Opportunity.organization.ilike(like),
                                            Opportunity.industry.ilike(like), Opportunity.category.ilike(like)))
        if skill:
            listings = listings.filter(Opportunity.skills.ilike(f"%{skill}%"))
        if location:
            listings = listings.filter(Opportunity.location.ilike(f"%{location}%"))
        if category:
            listings = listings.filter(or_(Opportunity.category.ilike(f"%{category}%"),
                                            Opportunity.industry.ilike(f"%{category}%")))
        total = listings.count()
        items = listings.order_by(Opportunity.created_at.desc(), Opportunity.id.desc()).offset((page - 1) * per_page).limit(per_page).all()
    saved_ids = {row.opportunity_id for row in SavedOpportunity.query.filter_by(user_id=viewer).all()} if viewer else set()
    liked_ids = {row.opportunity_id for row in OpportunityLike.query.filter_by(user_id=viewer).all()} if viewer else set()
    return render_template("opportunities.html", section=section, items=items, candidates=candidates,
                           saved_ids=saved_ids, liked_ids=liked_ids, total=total, page=page,
                           per_page=per_page, query_text=query_text, skill=skill, location=location,
                           category=category, listing_user=_user_for)


@opportunities_bp.route("/profile", methods=["GET", "POST"])
def professional_profile():
    gate = _need_login()
    if gate:
        return gate
    user_id = _user_id()
    profile = _profile_for(user_id)
    if not profile:
        profile = ProfessionalProfile(user_id=user_id)
        db.session.add(profile)
        db.session.flush()
    if request.method == "POST":
        try:
            profile.title = _clip(request.form.get("title"), 140) or None
            profile.skills = _csv(request.form.get("skills")) or None
            profile.education = _clip(request.form.get("education"), 6000) or None
            profile.experience = _clip(request.form.get("experience"), 8000) or None
            profile.portfolio_url = _safe_url(request.form.get("portfolio_url"))
            profile.github_url = _safe_url(request.form.get("github_url"))
            profile.opportunity_interest = _clip(request.form.get("opportunity_interest"), 500) or None
            profile.visibility = request.form.get("visibility", "members")
            if profile.visibility not in {"public", "members", "private"}:
                raise ValueError("Choose a valid CV visibility setting")
            if request.files.get("cv_file") and request.files["cv_file"].filename:
                filename, original = _save_upload(request.files["cv_file"], CV_TYPES, MAX_CV_BYTES, "CV")
                profile.cv_filename, profile.cv_original_name = filename, original
                profile.cv_kind = os.path.splitext(original)[1].lower().lstrip(".")
            profile.updated_at = utcnow()
            db.session.commit()
            flash("Professional profile saved", "success")
            return redirect(url_for("opportunities.professional_profile"))
        except ValueError as error:
            db.session.rollback()
            flash(str(error), "error")
    return render_template("opportunity_profile.html", profile=profile)


@opportunities_bp.get("/cv/<int:user_id>")
def professional_cv(user_id):
    profile = _profile_for(user_id)
    viewer = _user_id()
    allowed = profile and (user_id == viewer or profile.visibility == "public" or
                           (viewer and profile.visibility == "members"))
    path = _safe_private_path(profile.cv_filename) if allowed and profile else None
    if not path:
        abort(404)
    response = send_file(path, as_attachment=True, download_name=profile.cv_original_name or "cv.pdf",
                         mimetype="application/octet-stream", max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@opportunities_bp.route("/new", methods=["GET", "POST"])
def create():
    gate = _need_login()
    if gate:
        return gate
    if request.method == "GET":
        return render_template("opportunity_form.html", item=None, kinds=KINDS, employment_types=EMPLOYMENT_TYPES)
    stored_files = []
    try:
        kind = request.form.get("kind", "")
        if kind not in KINDS:
            raise ValueError("Choose a valid opportunity category")
        title = _clip(request.form.get("title"), 180)
        description = _clip(request.form.get("description"), 12000)
        if not title or not description:
            raise ValueError("A title and description are required")
        employment = request.form.get("employment_type")
        if employment and employment not in EMPLOYMENT_TYPES:
            raise ValueError("Choose a valid employment type")
        deadline_raw = request.form.get("deadline", "").strip()
        deadline = date.fromisoformat(deadline_raw) if deadline_raw else None
        if deadline and deadline < date.today():
            raise ValueError("The deadline must be today or later")
        github = _safe_url(request.form.get("github_url"))
        live = _safe_url(request.form.get("live_url"))
        profile = Opportunity(owner_id=_user_id(), kind=kind, title=title,
            organization=_clip(request.form.get("organization"), 180) or None,
            description=description, problem=_clip(request.form.get("problem"), 6000) or None,
            solution=_clip(request.form.get("solution"), 6000) or None,
            skills=_csv(request.form.get("skills")) or None,
            technologies=_csv(request.form.get("technologies"), 1000) or None,
            employment_type=employment, location=_clip(request.form.get("location"), 160) or None,
            salary_range=_clip(request.form.get("salary_range"), 120) or None,
            deadline=deadline, application_instructions=_clip(request.form.get("application_instructions"), 1000) or None,
            category=_clip(request.form.get("category"), 100) or None, github_url=github,
            live_url=live, collaboration_type=_clip(request.form.get("collaboration_type"), 100) or None,
            industry=_clip(request.form.get("industry"), 100) or None,
            development_stage=_clip(request.form.get("development_stage"), 60) or None,
            founder_info=_clip(request.form.get("founder_info"), 1000) or None,
            funding_amount=_clip(request.form.get("funding_amount"), 120) or None,
            use_of_funds=_clip(request.form.get("use_of_funds"), 4000) or None,
            business_model=_clip(request.form.get("business_model"), 4000) or None,
            status="open", is_verified=False, updated_at=utcnow())
        if kind == "investment" and request.files.get("pitch_file") and request.files["pitch_file"].filename:
            filename, original = _save_upload(request.files["pitch_file"], {".pdf": ("application/pdf", lambda data: data.startswith(b"%PDF-"))}, MAX_PITCH_BYTES, "pitch deck")
            profile.pitch_filename, profile.pitch_original_name = filename, original
            stored_files.append(filename)
        db.session.add(profile)
        db.session.flush()
        if kind == "project":
            uploads = [item for item in request.files.getlist("project_images") if item and item.filename]
            if len(uploads) > 5:
                raise ValueError("Choose up to 5 project images")
            for position, upload in enumerate(uploads):
                filename, _original = _save_upload(upload, IMAGE_SIGNATURES, MAX_PROJECT_IMAGE_BYTES, "project image")
                stored_files.append(filename)
                db.session.add(OpportunityMedia(opportunity_id=profile.id, filename=filename,
                                                 media_type="image", position=position))
        db.session.commit()
        flash("Opportunity published. Listings are not independently verified by CHATTI.", "success")
        return redirect(url_for("opportunities.detail", opportunity_id=profile.id))
    except (ValueError, OSError) as error:
        db.session.rollback()
        for filename in stored_files:
            path = _safe_private_path(filename)
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass
        flash(str(error) or "The upload could not be saved", "error")
        return render_template("opportunity_form.html", item=None, kinds=KINDS, employment_types=EMPLOYMENT_TYPES), 400


@opportunities_bp.get("/<int:opportunity_id>")
def detail(opportunity_id):
    item = db.session.get(Opportunity, opportunity_id)
    if not item:
        abort(404)
    viewer = _user_id()
    author = db.session.get(User, item.owner_id)
    application = OpportunityApplication.query.filter_by(opportunity_id=item.id, applicant_id=viewer).first() if viewer else None
    comments = OpportunityComment.query.filter_by(opportunity_id=item.id).order_by(OpportunityComment.created_at.desc()).limit(50).all()
    comment_users = {comment.user_id: db.session.get(User, comment.user_id) for comment in comments}
    is_saved = bool(viewer and SavedOpportunity.query.filter_by(opportunity_id=item.id, user_id=viewer).first())
    is_liked = bool(viewer and OpportunityLike.query.filter_by(opportunity_id=item.id, user_id=viewer).first())
    is_interested = bool(viewer and OpportunityInterest.query.filter_by(opportunity_id=item.id, user_id=viewer).first())
    media = OpportunityMedia.query.filter_by(opportunity_id=item.id).order_by(OpportunityMedia.position).all()
    return render_template("opportunity_detail.html", item=item, author=author, application=application,
                           comments=comments, comment_users=comment_users, is_saved=is_saved,
                           is_liked=is_liked, is_interested=is_interested, media=media,
                           viewer=viewer)


@opportunities_bp.get("/media/<int:opportunity_id>/<int:media_id>")
def project_media(opportunity_id, media_id):
    item = db.session.get(Opportunity, opportunity_id)
    media = OpportunityMedia.query.filter_by(id=media_id, opportunity_id=opportunity_id).first()
    path = _safe_private_path(media.filename) if item and item.kind == "project" and item.status == "open" and media else None
    if not path:
        abort(404)
    return send_file(path, mimetype="image/jpeg" if path.lower().endswith((".jpg", ".jpeg")) else
                     "image/png" if path.lower().endswith(".png") else "image/webp", max_age=3600)


@opportunities_bp.post("/<int:opportunity_id>/save")
def save_listing(opportunity_id):
    gate = _need_login()
    if gate:
        return gate
    item = db.session.get(Opportunity, opportunity_id)
    if not item:
        abort(404)
    row = SavedOpportunity.query.filter_by(opportunity_id=item.id, user_id=_user_id()).first()
    if row:
        db.session.delete(row)
    else:
        db.session.add(SavedOpportunity(opportunity_id=item.id, user_id=_user_id()))
    db.session.commit()
    return redirect(request.form.get("next") or url_for("opportunities.detail", opportunity_id=item.id))


@opportunities_bp.post("/<int:opportunity_id>/like")
def like_listing(opportunity_id):
    gate = _need_login()
    if gate:
        return gate
    item = db.session.get(Opportunity, opportunity_id)
    if not item:
        abort(404)
    row = OpportunityLike.query.filter_by(opportunity_id=item.id, user_id=_user_id()).first()
    if row:
        db.session.delete(row)
    else:
        db.session.add(OpportunityLike(opportunity_id=item.id, user_id=_user_id()))
    db.session.commit()
    return redirect(url_for("opportunities.detail", opportunity_id=item.id))


@opportunities_bp.post("/<int:opportunity_id>/comment")
def comment_listing(opportunity_id):
    gate = _need_login()
    if gate:
        return gate
    item = db.session.get(Opportunity, opportunity_id)
    content = _clip(request.form.get("content"), 1500)
    if not item or not content:
        abort(404 if not item else 400)
    db.session.add(OpportunityComment(opportunity_id=item.id, user_id=_user_id(), content=content))
    db.session.commit()
    return redirect(url_for("opportunities.detail", opportunity_id=item.id) + "#comments")


@opportunities_bp.post("/<int:opportunity_id>/interest")
def express_interest(opportunity_id):
    gate = _need_login()
    if gate:
        return gate
    item = db.session.get(Opportunity, opportunity_id)
    if not item or item.kind != "investment":
        abort(404)
    if item.owner_id == _user_id():
        flash("You own this listing", "error")
    elif not OpportunityInterest.query.filter_by(opportunity_id=item.id, user_id=_user_id()).first():
        db.session.add(OpportunityInterest(opportunity_id=item.id, user_id=_user_id(),
                                           note=_clip(request.form.get("note"), 1000) or None))
        db.session.commit()
        flash("Interest sent to the founder", "success")
    return redirect(url_for("opportunities.detail", opportunity_id=item.id))


@opportunities_bp.get("/<int:opportunity_id>/pitch")
def pitch_deck(opportunity_id):
    viewer = _user_id()
    item = db.session.get(Opportunity, opportunity_id)
    interested = bool(viewer and OpportunityInterest.query.filter_by(opportunity_id=opportunity_id, user_id=viewer).first())
    path = _safe_private_path(item.pitch_filename) if item and item.kind == "investment" and (viewer == item.owner_id or interested) else None
    if not path:
        abort(404)
    response = send_file(path, as_attachment=True, download_name=item.pitch_original_name or "pitch-deck.pdf",
                         mimetype="application/octet-stream", max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@opportunities_bp.post("/<int:opportunity_id>/apply")
def apply_for_job(opportunity_id):
    gate = _need_login()
    if gate:
        return gate
    item = db.session.get(Opportunity, opportunity_id)
    if not item or item.kind != "job" or item.status != "open":
        abort(404)
    if item.owner_id == _user_id():
        flash("You cannot apply to your own listing", "error")
        return redirect(url_for("opportunities.detail", opportunity_id=item.id))
    if item.deadline and item.deadline < date.today():
        flash("The application deadline has passed", "error")
        return redirect(url_for("opportunities.detail", opportunity_id=item.id))
    if OpportunityApplication.query.filter_by(opportunity_id=item.id, applicant_id=_user_id()).first():
        flash("You already applied to this job", "error")
        return redirect(url_for("opportunities.detail", opportunity_id=item.id))
    saved_cv = None
    try:
        upload = request.files.get("cv_file")
        if upload and upload.filename:
            filename, original = _save_upload(upload, CV_TYPES, MAX_CV_BYTES, "CV")
            saved_cv = filename
        else:
            profile = _profile_for(_user_id())
            if not profile or not profile.cv_filename:
                raise ValueError("Upload a CV or save one to your professional profile before applying")
            filename, original = profile.cv_filename, profile.cv_original_name
        application = OpportunityApplication(opportunity_id=item.id, applicant_id=_user_id(),
            cv_filename=filename, cv_original_name=original,
            cover_note=_clip(request.form.get("cover_note"), 3000) or None, status="submitted", updated_at=utcnow())
        db.session.add(application)
        db.session.commit()
        flash("Application submitted", "success")
    except ValueError as error:
        db.session.rollback()
        if saved_cv:
            path = _safe_private_path(saved_cv)
            if path:
                os.remove(path)
        flash(str(error), "error")
    return redirect(url_for("opportunities.detail", opportunity_id=item.id))


@opportunities_bp.get("/applications/<int:application_id>/cv")
def application_cv(application_id):
    viewer = _user_id()
    if not viewer:
        abort(404)
    application = db.session.get(OpportunityApplication, application_id)
    item = db.session.get(Opportunity, application.opportunity_id) if application else None
    if not application or not item or viewer not in {application.applicant_id, item.owner_id}:
        abort(404)
    path = _safe_private_path(application.cv_filename)
    if not path:
        abort(404)
    response = send_file(path, as_attachment=True, download_name=application.cv_original_name or "application-cv.pdf",
                         mimetype="application/octet-stream", max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@opportunities_bp.post("/applications/<int:application_id>/status")
def update_application_status(application_id):
    gate = _need_login()
    if gate:
        return gate
    application = db.session.get(OpportunityApplication, application_id)
    item = db.session.get(Opportunity, application.opportunity_id) if application else None
    status = request.form.get("status")
    if not application or not item or item.owner_id != _user_id() or status not in STATUSES:
        abort(404)
    application.status, application.updated_at = status, utcnow()
    db.session.commit()
    flash("Application status updated", "success")
    return redirect(url_for("opportunities.dashboard") + "#received-applications")


@opportunities_bp.get("/dashboard")
def dashboard():
    gate = _need_login()
    if gate:
        return gate
    user_id = _user_id()
    own = Opportunity.query.filter_by(owner_id=user_id).order_by(Opportunity.created_at.desc()).all()
    applications = OpportunityApplication.query.filter_by(applicant_id=user_id).order_by(OpportunityApplication.created_at.desc()).all()
    own_ids = [item.id for item in own]
    received = OpportunityApplication.query.filter(OpportunityApplication.opportunity_id.in_(own_ids)).order_by(OpportunityApplication.created_at.desc()).all() if own_ids else []
    applicants = {row.id: db.session.get(User, row.applicant_id) for row in received}
    saved_rows = SavedOpportunity.query.filter_by(user_id=user_id).order_by(SavedOpportunity.created_at.desc()).all()
    saved = [db.session.get(Opportunity, row.opportunity_id) for row in saved_rows]
    profile = _profile_for(user_id)
    return render_template("opportunity_dashboard.html", own=own, applications=applications,
                           received=received, applicants=applicants, saved=[item for item in saved if item],
                           profile=profile, statuses=STATUSES)


@opportunities_bp.post("/<int:opportunity_id>/close")
def close_listing(opportunity_id):
    gate = _need_login()
    if gate:
        return gate
    item = db.session.get(Opportunity, opportunity_id)
    if not item or item.owner_id != _user_id():
        abort(404)
    item.status = "closed" if item.status == "open" else "open"
    item.updated_at = utcnow()
    db.session.commit()
    return redirect(url_for("opportunities.dashboard"))

