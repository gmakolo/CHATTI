"""Serve isolated two-account fixtures for browser QA; never loads the real database."""
import os
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ['CHATTI_INSTANCE_PATH'] = str(Path(sys.argv[1]).resolve()) if len(sys.argv) > 1 else tempfile.mkdtemp(prefix='chatti-browser-')
os.environ['CHATTI_DATABASE_URI'] = 'sqlite:///browser.db'
from app import app, db, User, Friendship, socketio
import app as chatti
from flask import request, session, jsonify
from datetime import timedelta
from werkzeug.security import generate_password_hash
with app.app_context():
    if not db.session.get(User, 1):
        db.session.add_all([User(id=1, username='Ray', email='ray@example.test', password=generate_password_hash('Test123!')),
                            User(id=2, username='Michael', email='michael@example.test', password=generate_password_hash('Test123!'))])
        db.session.add(Friendship(user_id=1, friend_id=2, status='accepted'))
        db.session.commit()
# Time acceleration exists ONLY in this isolated fixture server, never in app.py.
real_now = chatti.utcnow
clock_offset = timedelta()
chatti.utcnow = lambda: real_now() + clock_offset
@app.post('/__qa__/advance-time')
def advance_qa_time():
    global clock_offset
    if not session.get('user_id'):
        return jsonify(ok=False), 401
    seconds = (request.get_json(silent=True) or {}).get('seconds')
    if type(seconds) is not int or not 0 <= seconds <= 366 * 86400:
        return jsonify(ok=False), 400
    clock_offset += timedelta(seconds=seconds)
    return jsonify(ok=True)

socketio.run(app, host='127.0.0.1', port=5059, allow_unsafe_werkzeug=True, use_reloader=False)
