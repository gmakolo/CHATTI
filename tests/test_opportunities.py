"""Privacy and ownership regression tests for the opportunities marketplace."""
import os
import tempfile
import unittest
import json
from io import BytesIO
from unittest.mock import patch

_sandbox = tempfile.TemporaryDirectory(prefix="chatti-opportunities-")
os.environ["CHATTI_INSTANCE_PATH"] = _sandbox.name
os.environ["CHATTI_DATABASE_URI"] = "sqlite:///opportunities-test.db"

import app as chatti
from app import (app, db, User, Friendship, ProfessionalProfile, Opportunity,
                 OpportunityApplication, AIUsage, Message, ensure_schema)
from opportunity_routes import _private_upload_dir
from ai_service import generate_assistance


class OpportunityTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        chatti.expiry_cleanup_started = True
        self.ctx = app.app_context()
        self.ctx.push()
        db.drop_all()
        ensure_schema()
        self.owner = User(username="Employer", password="test")
        self.applicant = User(username="Candidate", password="test")
        self.other = User(username="Outsider", password="test")
        db.session.add_all([self.owner, self.applicant, self.other])
        db.session.flush()
        db.session.add(ProfessionalProfile(user_id=self.applicant.id, title="Engineer",
                                           skills="Python, Flask", visibility="members"))
        self.job = Opportunity(owner_id=self.owner.id, kind="job", title="Engineer",
                               description="Build useful software", status="open",
                               is_verified=False)
        db.session.add(self.job)
        db.session.commit()
        self.client = app.test_client()

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.ctx.pop()

    def login(self, user):
        with self.client.session_transaction() as state:
            state["user_id"] = user.id

    def test_discovery_and_unverified_disclaimer(self):
        response = self.client.get("/opportunities?type=job&q=Engineer")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Engineer", response.data)
        self.assertIn(b"unverified", response.data)

    def test_opportunity_pages_render_with_authenticated_user(self):
        self.login(self.owner)
        for path in ("/opportunities/profile", "/opportunities/new",
                     f"/opportunities/{self.job.id}", "/opportunities/dashboard"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

    def test_chat_ai_requires_auth_and_conversation_access(self):
        self.assertEqual(self.client.post("/ai/message-assist", json={}).status_code, 401)
        self.login(self.other)
        denied = self.client.post("/ai/message-assist", json={
            "action": "improve", "text": "my selected draft", "friend_id": self.owner.id
        })
        self.assertEqual(denied.status_code, 404)

    def test_chat_ai_records_quota_metadata_but_not_prompt_text(self):
        db.session.add(Friendship(user_id=self.owner.id, friend_id=self.applicant.id, status="accepted"))
        db.session.add(Message(sender_id=self.owner.id, receiver_id=self.applicant.id,
                               content="Old private message"))
        db.session.commit()
        self.login(self.applicant)
        with patch("ai_service.generate_assistance", return_value="Clear, polite suggestion"):
            response = self.client.post("/ai/message-assist", json={
                "action": "professional", "text": "This is the one draft I chose",
                "friend_id": self.owner.id,
            })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["ok"])
        usage = AIUsage.query.one()
        self.assertEqual(usage.action, "professional")
        self.assertFalse(hasattr(usage, "text"))

    def test_chat_composer_renders_explicit_ai_controls(self):
        db.session.add(Friendship(user_id=self.owner.id, friend_id=self.applicant.id, status="accepted"))
        db.session.add(Message(sender_id=self.owner.id, receiver_id=self.applicant.id,
                               content="A single incoming message"))
        db.session.commit()
        self.login(self.applicant)
        response = self.client.get(f"/chat/{self.owner.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"CHATTI AI", response.data)
        self.assertIn(b"Suggest replies with CHATTI AI", response.data)
        self.assertIn(b"Nothing is sent until you choose Generate", response.data)

    def test_openai_responses_request_has_only_supplied_text_and_no_stored_conversation(self):
        class FakeResponse:
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def read(self, _limit): return b'{"output_text":"A refined draft"}'
        with app.app_context(), patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "CHATTI_OPENAI_MODEL": "test-model"}), \
                patch("ai_service.urlopen", return_value=FakeResponse()) as mocked:
            result = generate_assistance("improve", "Only this selected draft")
        self.assertEqual(result, "A refined draft")
        request_body = json.loads(mocked.call_args.args[0].data)
        self.assertEqual(request_body["input"], "Only this selected draft")
        self.assertIs(request_body["store"], False)
        self.assertNotIn("conversation", request_body)

    def test_cv_visibility_and_private_storage(self):
        profile = ProfessionalProfile.query.filter_by(user_id=self.applicant.id).first()
        os.makedirs(_private_upload_dir(), exist_ok=True)
        profile.cv_filename = "candidate.pdf"
        profile.cv_original_name = "candidate.pdf"
        with open(os.path.join(_private_upload_dir(), profile.cv_filename), "wb") as output:
            output.write(b"%PDF-test")
        db.session.commit()
        self.login(self.other)
        response = self.client.get(f"/opportunities/cv/{self.applicant.id}")
        self.assertEqual(response.status_code, 200)  # registered members can access the members-only CV
        response.close()
        profile.visibility = "private"
        db.session.commit()
        response = self.client.get(f"/opportunities/cv/{self.applicant.id}")
        self.assertEqual(response.status_code, 404)
        response.close()
        self.login(self.applicant)
        response = self.client.get(f"/opportunities/cv/{self.applicant.id}")
        self.assertEqual(response.status_code, 200)
        response.close()
        profile.visibility = "public"
        db.session.commit()
        response = self.client.get(f"/opportunities/cv/{self.applicant.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        response.close()
        self.assertNotIn("static", os.path.realpath(_private_upload_dir()).split(os.sep))

    def test_application_cv_only_applicant_and_owner_can_download(self):
        self.login(self.applicant)
        response = self.client.post(f"/opportunities/{self.job.id}/apply", data={
            "cover_note": "I am interested", "cv_file": (BytesIO(b"%PDF-test"), "candidate.pdf")
        }, content_type="multipart/form-data", follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        application = OpportunityApplication.query.one()
        stored_path = os.path.join(_private_upload_dir(), application.cv_filename)
        self.assertTrue(os.path.isfile(stored_path))
        self.assertNotIn("static", stored_path.split(os.sep))
        response = self.client.get(f"/opportunities/applications/{application.id}/cv")
        self.assertEqual(response.status_code, 200)
        response.close()
        self.login(self.other)
        denied = self.client.get(f"/opportunities/applications/{application.id}/cv")
        self.assertEqual(denied.status_code, 404)
        self.login(self.owner)
        response = self.client.get(f"/opportunities/applications/{application.id}/cv")
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_owner_can_publish_job_listing_without_verified_claim(self):
        self.login(self.owner)
        response = self.client.post("/opportunities/new", data={
            "kind": "job", "title": "Backend engineer", "description": "Build APIs",
            "employment_type": "Remote", "skills": "Python, Flask",
            "salary_range": "Negotiable", "deadline": "2099-01-01",
        })
        self.assertEqual(response.status_code, 302)
        item = Opportunity.query.filter_by(title="Backend engineer").one()
        self.assertFalse(item.is_verified)
        self.assertEqual(item.kind, "job")

    def test_pitch_deck_is_restricted_until_investor_expresses_interest(self):
        self.login(self.owner)
        response = self.client.post("/opportunities/new", data={
            "kind": "investment", "title": "Community solar", "description": "A local energy project",
            "industry": "Energy", "development_stage": "Prototype",
            "pitch_file": (BytesIO(b"%PDF-pitch"), "pitch.pdf"),
        }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 302)
        item = Opportunity.query.filter_by(kind="investment").one()
        self.login(self.other)
        denied = self.client.get(f"/opportunities/{item.id}/pitch")
        self.assertEqual(denied.status_code, 404)
        self.client.post(f"/opportunities/{item.id}/interest", data={"note": "Please share the deck"})
        response = self.client.get(f"/opportunities/{item.id}/pitch")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        response.close()

    def test_job_owner_status_change_and_duplicate_application_guard(self):
        self.login(self.applicant)
        data = {"cv_file": (BytesIO(b"%PDF-test"), "candidate.pdf")}
        response = self.client.post(f"/opportunities/{self.job.id}/apply", data=data,
                                    content_type="multipart/form-data")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.post(f"/opportunities/{self.job.id}/apply").status_code, 302)
        application = OpportunityApplication.query.one()
        self.login(self.other)
        denied = self.client.post(f"/opportunities/applications/{application.id}/status",
                                  data={"status": "shortlisted"})
        self.assertEqual(denied.status_code, 404)
        self.login(self.owner)
        updated = self.client.post(f"/opportunities/applications/{application.id}/status",
                                   data={"status": "under_review"})
        self.assertEqual(updated.status_code, 302)
        self.assertEqual(db.session.get(OpportunityApplication, application.id).status, "under_review")


if __name__ == "__main__":
    unittest.main()
