"""Two-account HTTP/Socket.IO integration tests using an isolated SQLite database."""
import io
import os
import tempfile
import unittest
from datetime import timedelta

sandbox = tempfile.TemporaryDirectory(prefix="chatti-receipts-")
os.environ["CHATTI_INSTANCE_PATH"] = sandbox.name
os.environ["CHATTI_DATABASE_URI"] = "sqlite:///test.db"
import app as chatti
from app import app, db, Message, User, Friendship, ConversationSetting, Sticker


class ConversationTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        chatti.expiry_cleanup_started = True
        chatti.online_sessions.clear()
        chatti.chat_room_viewers.clear()
        self.ctx = app.app_context()
        self.ctx.push()
        db.drop_all()
        chatti.ensure_schema()
        db.session.add_all([User(id=1, username="Ray", password="test"),
                            User(id=2, username="Michael", password="test"),
                            User(id=3, username="Other", password="test")])
        db.session.add(Friendship(user_id=1, friend_id=2, status="accepted"))
        db.session.add(Sticker(id=1, name="Smile", value="🙂", sticker_type="emoji", is_active=True))
        db.session.commit()
        self.a, self.b = app.test_client(), app.test_client()
        for client, uid in ((self.a, 1), (self.b, 2)):
            with client.session_transaction() as session:
                session["user_id"] = uid
        self.sa = chatti.socketio.test_client(app, flask_test_client=self.a)
        self.sb = None
        self.sa.emit("join", {"friend_id": 2})

    def tearDown(self):
        for socket in (self.sa, self.sb):
            if socket and socket.is_connected():
                socket.disconnect()
        db.session.remove()
        db.engine.dispose()
        self.ctx.pop()

    def connect_b(self):
        self.sb = chatti.socketio.test_client(app, flask_test_client=self.b)
        self.sb.emit("join", {"friend_id": 1})

    def send(self, socket=None, friend=2, content="Hello"):
        (socket or self.sa).emit("send_message", {"friend_id": friend, "content": content})
        db.session.expire_all()
        return Message.query.filter_by(message_type="text").order_by(Message.id.desc()).first()

    def change(self, client, friend, action, mode=None, version=None):
        if version is None:
            version = client.get(f"/chat/{friend}/viewing").json["setting"]["version"]
        return client.post(f"/chat/{friend}/viewing", json=dict({"action": action, "version": version}, **({"mode": mode} if mode is not None else {})))

    def view(self, socket, friend, message):
        socket.emit("messages_viewed", {"friend_id": friend, "message_ids": [message.id]})
        db.session.expire_all()

    def test_sent_delivery_read_both_directions_and_refresh(self):
        message = self.send()
        self.assertIsNone(message.delivered_at)
        self.assertIsNone(message.read_at)
        self.connect_b()
        db.session.refresh(message)
        self.assertIsNotNone(message.delivered_at)
        self.assertIsNone(message.read_at, "Joining cannot mark messages viewed")
        self.view(self.sa, 2, message)
        self.assertIsNone(message.read_at, "Sender cannot acknowledge their own message")
        self.sa.get_received(); self.sb.get_received()
        self.view(self.sb, 1, message)
        self.assertIsNotNone(message.read_at)
        for socket in (self.sa, self.sb):
            events = socket.get_received()
            self.assertTrue(any(e["name"] == "receipt_update" and e["args"][0]["status"] == "seen" for e in events))
        for client, fid in ((self.a, 2), (self.b, 1)):
            page = client.get(f"/chat/{fid}")
            self.assertEqual(page.status_code, 200)
            self.assertIn(b'message-receipt seen', page.data)
        reply = self.send(self.sb, 1, "Reply")
        self.assertIsNone(reply.read_at)
        self.view(self.sa, 2, reply)
        self.assertIsNotNone(reply.read_at)
        message_id = message.id
        db.session.remove()
        self.assertIsNotNone(db.session.get(Message, message_id).read_at)

    def test_enable_keep_disable_notifications_shared_and_idempotent(self):
        self.connect_b()
        result = self.change(self.a, 2, "enable")
        self.assertEqual(result.status_code, 200)
        self.assertIn("Ray changed the disappearing-message timer", result.json["notice"]["content"])
        self.assertTrue(self.b.get('/chat/1/viewing').json['setting']['enabled'])
        self.assertTrue(any(e['name'] == 'viewing_setting' for e in self.sb.get_received()))
        kept = self.change(self.b, 1, "keep")
        self.assertIn("Michael kept", kept.json['notice']['content'])
        count = Message.query.filter_by(message_type='system').count()
        self.change(self.b, 1, "keep")
        self.change(self.a, 2, "keep")
        self.assertEqual(count, Message.query.filter_by(message_type='system').count())
        disabled = self.change(self.b, 1, "disable")
        self.assertIn("Michael changed the disappearing-message timer", disabled.json['notice']['content'])
        self.assertFalse(self.a.get('/chat/2/viewing').json['setting']['enabled'])
        self.assertEqual(0, chatti.unread_count_for(1))

    def test_stale_setting_write_rejected(self):
        self.change(self.a, 2, 'enable', version=0)
        result = self.change(self.b, 1, 'disable', version=0)
        self.assertEqual(result.status_code, 409)
        self.assertTrue(result.json['setting']['enabled'])

    def test_off_stops_pending_timers_without_restoring_expired(self):
        self.connect_b()
        self.change(self.a, 2, 'set', mode='seen')
        message = self.send()
        self.assertTrue(message.delete_after_seen)
        self.assertIsNone(message.expires_at)
        self.change(self.b, 1, 'set', mode='off')
        db.session.refresh(message)
        self.assertFalse(message.delete_after_seen, "Off stops pending timers on existing messages")
        self.view(self.sb, 1, message)
        self.assertIsNone(message.expires_at)
        self.assertTrue(chatti.message_available(message))
        self.change(self.a, 2, "set", mode="seen")
        db.session.refresh(message)
        self.assertFalse(chatti.message_available(message))
        self.change(self.a, 2, "set", mode="off")
        self.assertFalse(chatti.message_available(message))
        normal = self.send()
        self.view(self.sb, 1, normal)
        self.assertIsNone(normal.expires_at)
        self.assertFalse(normal.delete_after_seen)

    def test_photo_sticker_poll_and_expired_backend_access(self):
        self.connect_b()
        self.change(self.a, 2, 'enable')
        photo = self.a.post('/chat/2/photo', data={'photo': (io.BytesIO(b'\x89PNG\r\n\x1a\n' + b'test'), 'a.png', 'image/png')})
        self.assertEqual(photo.status_code, 200)
        mid = photo.json['message']['id']
        message = db.session.get(Message, mid)
        self.assertTrue(message.delete_after_seen)
        self.assertIsNone(message.read_at)
        with self.b.get(f'/chat/media/{mid}') as response:
            self.assertEqual(response.headers['Cache-Control'], 'private, no-store')
        self.view(self.sb, 1, message)
        self.assertIsNotNone(message.expires_at)
        message.expires_at = chatti.utcnow() - timedelta(seconds=1)
        db.session.commit()
        self.assertEqual(self.b.get(f'/chat/media/{mid}').status_code, 404)
        self.assertFalse(self.sa.emit('forward_message', {'friend_id':2, 'message_id':mid, 'target_id':2}, callback=True)['ok'])
        self.sa.emit('send_sticker', {'friend_id':2, 'sticker_id':1})
        sticker = Message.query.filter_by(message_type='sticker').one()
        self.assertIsNone(sticker.read_at)
        self.assertTrue(sticker.delete_after_seen)
        self.view(self.sb, 1, sticker)
        self.assertIsNotNone(sticker.expires_at)
        poll = self.a.post('/chat/2/poll', json={'question':'Coffee?', 'options':['Yes','No']})
        self.assertEqual(poll.status_code, 200)
        poll_message = Message.query.filter_by(message_type='poll').one()
        self.view(self.sb, 1, poll_message)
        self.assertIsNotNone(poll_message.expires_at)
        poll_message.expires_at = chatti.utcnow() - timedelta(seconds=1)
        db.session.commit()
        pid = int(poll_message.content)
        self.assertIsNone(chatti.chat_poll_payload(pid, 2))
        self.assertEqual(self.b.post(f'/chat/polls/{pid}/vote', json={'option_id':1}).status_code, 404)
        # Reading history triggers cleanup, including the private media file.
        self.b.get('/chat/1')
        self.assertIsNone(db.session.get(Message, mid))
        self.assertTrue(Message.query.filter_by(message_type='system').count())
        self.assertEqual(User.query.count(), 3)
        self.assertEqual(Friendship.query.count(), 1)

    def test_unauthorized_and_invalid_acknowledgements(self):
        self.connect_b()
        message = self.send()
        self.sb.emit('messages_viewed', {'friend_id':1, 'message_ids':['bad']})
        self.sb.emit('messages_viewed', {'message_ids':[message.id]})
        db.session.refresh(message)
        self.assertIsNone(message.read_at)
        self.assertEqual(self.a.post('/chat/3/viewing', json={'action':'enable'}).status_code, 403)
        self.assertEqual(app.test_client().get('/chat/2/viewing').status_code, 401)
        self.assertEqual(self.change(self.a, 2, 'set', mode='invalid').status_code, 400)

    def test_24_hours_and_30_days_apply_to_all_types_both_directions(self):
        from unittest.mock import patch
        self.connect_b()
        unrelated = Message(sender_id=1, receiver_id=3, content='Keep unrelated history', message_type='text')
        db.session.add(unrelated); db.session.commit(); unrelated_id = unrelated.id
        for mode, duration in (('24h', timedelta(hours=24)), ('30d', timedelta(days=30))):
            with self.subTest(mode=mode):
                result = self.change(self.a, 2, 'set', mode=mode)
                self.assertEqual(result.json['setting']['mode'],mode)
                self.assertEqual(self.b.get('/chat/1/viewing').json['setting']['mode'],mode)
                text = self.send()
                reply = self.send(self.sb, 1, 'Timed reply')
                self.sa.emit('send_sticker', {'friend_id':2,'sticker_id':1})
                sticker = Message.query.filter_by(message_type='sticker').order_by(Message.id.desc()).first()
                photo = self.a.post('/chat/2/photo',data={'photo':(io.BytesIO(b'\x89PNG\r\n\x1a\nfixture'),'photo.png','image/png')})
                image = db.session.get(Message,photo.json['message']['id'])
                self.a.post('/chat/2/poll',json={'question':'Timer?', 'options':['Yes','No']})
                poll = Message.query.filter_by(message_type='poll').order_by(Message.id.desc()).first()
                items = [text,reply,sticker,image,poll]
                deadlines = {m.id:m.expires_at for m in items}
                for message in items:
                    self.assertEqual(message.expires_at-message.timestamp,duration)
                    self.assertFalse(message.delete_after_seen)
                    self.view(self.sa if message.receiver_id==1 else self.sb, 2 if message.receiver_id==1 else 1,message)
                    self.assertEqual(message.expires_at,deadlines[message.id])
                self.change(self.b,1,'set',mode='off')
                db.session.expire_all()
                for message in items:
                    self.assertIsNone(message.expires_at)
                self.assertIsNone(self.send(content='Ordinary after off').expires_at)
                self.change(self.a,2,'set',mode=mode)
                db.session.expire_all()
                for message in items:
                    self.assertEqual(message.expires_at,deadlines[message.id])
                self.assertIn(b'Timed reply',self.a.get('/chat/2').data)
                expiry = max(deadlines.values())
                image_id=image.id
                ids=list(deadlines)
                with patch.object(chatti,'utcnow',return_value=expiry+timedelta(seconds=1)):
                    self.assertEqual(self.b.get(f'/chat/media/{image_id}').status_code,404)
                    self.a.get('/chat/2')
                for mid in ids:
                    self.assertIsNone(db.session.get(Message,mid))
                self.assertIsNotNone(db.session.get(Message,unrelated_id))
                for notice in Message.query.filter_by(message_type='system').all():
                    self.assertIsNone(notice.expires_at)

    def test_save_applies_to_existing_messages_both_sides_and_preserves_notices(self):
        self.connect_b()
        now=chatti.utcnow()
        rows=[Message(sender_id=1,receiver_id=2,content='Already viewed',message_type='text',read_at=now),
              Message(sender_id=2,receiver_id=1,content='Unread sticker',message_type='sticker',delivered_at=now),
              Message(sender_id=1,receiver_id=2,content='Persistent notice',message_type='system'),
              Message(sender_id=1,receiver_id=3,content='Other chat',message_type='text',read_at=now)]
        db.session.add_all(rows);db.session.commit()
        result=self.change(self.a,2,'set',mode='seen')
        self.assertIn(rows[0].id,result.json['expired_ids'])
        db.session.expire_all()
        self.assertFalse(chatti.message_available(rows[0]))
        self.assertTrue(rows[1].delete_after_seen)
        self.assertIsNone(rows[1].expires_at)
        self.assertIsNone(rows[2].expires_at)
        self.assertFalse(rows[3].delete_after_seen)
        self.view(self.sa,2,rows[1])
        self.assertFalse(chatti.message_available(rows[1]))
        for socket in (self.sa,self.sb):
            self.assertTrue(any(e['name']=='viewing_setting' and rows[0].id in e['args'][0].get('expired_ids',[]) for e in socket.get_received()))

    def test_same_saved_timer_applies_to_older_history_and_never_revives_expired(self):
        now=chatti.utcnow()
        self.change(self.a,2,'set',mode='24h')
        old=Message(sender_id=1,receiver_id=2,content='Older history',message_type='text',timestamp=now-timedelta(days=2))
        expired=Message(sender_id=1,receiver_id=2,content='Expired content',message_type='image',timestamp=now-timedelta(days=3),expires_at=now-timedelta(days=1))
        db.session.add_all([old,expired]);db.session.commit()
        result=self.change(self.a,2,'set',mode='24h')
        self.assertIn(old.id,result.json['expired_ids'])
        db.session.refresh(old)
        self.assertEqual(old.expires_at,old.timestamp+timedelta(hours=24))
        for mode in ('30d','off'):
            self.change(self.a,2,'set',mode=mode)
            db.session.refresh(old);db.session.refresh(expired)
            self.assertFalse(chatti.message_available(old))
            self.assertFalse(chatti.message_available(expired))

    def test_setting_mode_migration_and_database_reopen(self):
        row=chatti.conversation_setting(1,2)
        row.mode=None; row.enabled=True; db.session.commit()
        chatti.ensure_schema(); db.session.refresh(row)
        self.assertEqual(row.mode,'seen')
        self.change(self.a,2,'set',mode='30d')
        row_id=row.id
        db.session.remove(); db.engine.dispose()
        self.assertEqual(db.session.get(ConversationSetting,row_id).mode,'30d')
        self.assertEqual(chatti.ensure_schema(),[])

    def test_setting_account_cleanup_preserves_other_conversations(self):
        self.change(self.a, 2, 'enable')
        other = ConversationSetting(user_a_id=2, user_b_id=3, enabled=True)
        db.session.add(other)
        db.session.commit()
        chatti.online_sessions.clear()
        with app.test_request_context('/settings'):
            chatti.delete_user_account(db.session.get(User, 1))
        self.assertIsNone(ConversationSetting.query.filter_by(user_a_id=1, user_b_id=2).first())
        self.assertTrue(ConversationSetting.query.filter_by(user_a_id=2, user_b_id=3).one().enabled)
        self.assertEqual(User.query.count(), 2)

    def test_legacy_seen_does_not_silently_enable_and_migration_is_repeatable(self):
        db.session.get(User, 1).message_retention = 'seen'
        db.session.commit()
        message = self.send()
        self.assertFalse(message.delete_after_seen)
        self.assertIsNone(message.expires_at)
        self.assertEqual(chatti.ensure_schema(), [])
        self.assertIsNotNone(db.session.get(Message, message.id))


if __name__ == '__main__':
    unittest.main(verbosity=2)
