import os
import json
import cloudinary
import cloudinary.uploader
from dotenv import load_dotenv
from flask import Flask, render_template, redirect, url_for, request, flash, jsonify, abort
from flask_login import LoginManager, login_user, login_required, logout_user, current_user
from flask_mail import Mail, Message
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from models import db, User, Medication, Schedule, Prescription
from datetime import datetime
import re
import threading
import atexit
import sys

load_dotenv()

# -----------------------------------------------------------------------
# APP & CONFIG
# -----------------------------------------------------------------------
app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'medtrack-secret-key-change-in-prod')

basedir = os.path.abspath(os.path.dirname(__file__))
instance_path = os.path.join(basedir, 'instance')
os.makedirs(instance_path, exist_ok=True)

# Database — PostgreSQL on Render, SQLite locally
db_uri = os.environ.get('DATABASE_URL', '')
if db_uri.startswith("postgres://"):
    db_uri = db_uri.replace("postgres://", "postgresql://", 1)
app.config['SQLALCHEMY_DATABASE_URI'] = db_uri or f"sqlite:///{os.path.join(instance_path, 'medtrack.db')}"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
    'pool_pre_ping': True,       # auto-reconnect on dropped connections
    'pool_recycle': 300,         # recycle connections every 5 min
}

# Local upload folder (fallback when Cloudinary is not configured)
app.config['UPLOAD_FOLDER'] = os.path.join(basedir, 'static', 'uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# --- CLOUDINARY CONFIG ---
_cloudinary_url = os.environ.get('CLOUDINARY_URL', '')
if _cloudinary_url:
    cloudinary.config(cloudinary_url=_cloudinary_url)
CLOUDINARY_ENABLED = bool(_cloudinary_url)

# --- MAIL CONFIG ---
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = os.getenv('MAIL_USERNAME', 'patlollakarthikreddy77990@gmail.com')
app.config['MAIL_PASSWORD'] = os.getenv('MAIL_PASSWORD', '')
app.config['MAIL_DEFAULT_SENDER'] = ('MedTrack', os.getenv('MAIL_USERNAME', 'patlollakarthikreddy77990@gmail.com'))

if not os.getenv('MAIL_PASSWORD'):
    print('[MAIL WARNING] MAIL_PASSWORD is not set — email sending will fail silently.', file=sys.stderr)

# -----------------------------------------------------------------------
# EXTENSIONS — init first, create tables below
# -----------------------------------------------------------------------
db.init_app(app)
mail = Mail(app)

login_manager = LoginManager()
login_manager.login_view = 'login'
login_manager.init_app(app)

@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except Exception:
        return None

# -----------------------------------------------------------------------
# CREATE TABLES AT STARTUP — runs once when Gunicorn loads the module.
# This is safe because with --workers 1 there is only one process.
# -----------------------------------------------------------------------
with app.app_context():
    try:
        db.create_all()
        print("[DB] Tables created / verified OK")
    except Exception as e:
        # Log clearly so Render logs show the real reason
        print(f"[DB STARTUP ERROR] Could not create tables: {e}", file=sys.stderr)
        # Do NOT raise here — let the process start so /health returns 200
        # The real error will appear in the logs for diagnosis

# -----------------------------------------------------------------------
# HEALTH CHECK — lets Render verify the app is alive
# -----------------------------------------------------------------------
@app.route('/health')
def health():
    return jsonify({'status': 'ok'}), 200

# -----------------------------------------------------------------------
# GEMINI — lazy init so a missing key never crashes startup
# -----------------------------------------------------------------------
_gemini_client = None

def get_gemini_client():
    global _gemini_client
    if _gemini_client is None:
        api_key = os.getenv('GEMINI_API_KEY', '')
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not set. Please add it in the Render dashboard under Environment.")
        from google import genai
        _gemini_client = genai.Client(api_key=api_key)
    return _gemini_client

# -----------------------------------------------------------------------
# EMAIL HELPERS
# -----------------------------------------------------------------------
def _send_async(app_ctx, msg):
    with app_ctx.app_context():
        try:
            mail.send(msg)
        except Exception as e:
            print(f'[EMAIL ERROR] {e}')

def send_email(subject, recipients, html_body):
    if not recipients or not recipients[0]:
        return
    try:
        msg = Message(subject=subject, recipients=recipients)
        msg.html = html_body
        t = threading.Thread(target=_send_async, args=(app, msg))
        t.daemon = True
        t.start()
    except Exception as e:
        print(f'[EMAIL SEND ERROR] {e}')

# -----------------------------------------------------------------------
# EMAIL TEMPLATES
# -----------------------------------------------------------------------
def _email_wrap(body_html):
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:600px;margin:auto;
                border:1px solid #e2e8f0;border-radius:12px;overflow:hidden;">
        <div style="background:linear-gradient(135deg,#10b981,#34d399);
                    padding:24px;text-align:center;">
            <h1 style="color:white;margin:0;font-size:1.6rem;">💊 MedTrack</h1>
        </div>
        <div style="padding:28px;background:white;">
            {body_html}
            <p style="color:#94a3b8;font-size:0.8rem;margin-top:28px;
                      border-top:1px solid #e2e8f0;padding-top:14px;">
                MedTrack – Your Smart Health Companion. Stay healthy 💚
            </p>
        </div>
    </div>"""

def login_email_html(username, meds_rows):
    rows = meds_rows or '<tr><td colspan="3" style="text-align:center;color:#94a3b8">No medications scheduled yet</td></tr>'
    return _email_wrap(f"""
        <p>Hi <strong>{username}</strong> 👋,</p>
        <p>You just logged in to <strong>MedTrack</strong>. Here is your medication schedule for today:</p>
        <table style="width:100%;border-collapse:collapse;margin:16px 0;font-size:0.9rem;">
            <thead><tr style="background:#f0fdf4;">
                <th style="padding:10px;text-align:left;border-bottom:2px solid #d1fae5;">Medication</th>
                <th style="padding:10px;text-align:left;border-bottom:2px solid #d1fae5;">Dosage</th>
                <th style="padding:10px;text-align:left;border-bottom:2px solid #d1fae5;">Time</th>
            </tr></thead>
            <tbody>{rows}</tbody>
        </table>
    """)

def reminder_email_html(username, med_name, dosage, time_str):
    return _email_wrap(f"""
        <p>Hi <strong>{username}</strong>,</p>
        <p>⏰ Time to take your medication:</p>
        <div style="background:#f0fdf4;border-left:4px solid #10b981;padding:18px;border-radius:8px;margin:16px 0;">
            <h2 style="color:#065f46;margin:0 0 6px 0;">{med_name}</h2>
            <p style="color:#047857;margin:0;">📋 {dosage}</p>
            <p style="color:#047857;margin:4px 0 0 0;">🕐 {time_str}</p>
        </div>
    """)

def welcome_email_html(username):
    return _email_wrap(f"""
        <p>Hi <strong>{username}</strong> 🎉,</p>
        <p>Welcome to <strong>MedTrack</strong>! Your account is all set.</p>
        <ul>
            <li>📷 Scan prescriptions with AI</li>
            <li>⏰ Receive email reminders</li>
            <li>📊 Track daily adherence</li>
        </ul>
    """)

def prescription_email_html(username, meds):
    rows = ''.join(
        f'<tr><td style="padding:8px;">{m["name"]}</td>'
        f'<td style="padding:8px;">{m["dosage"]}</td>'
        f'<td style="padding:8px;">{m.get("time","08:00")}</td></tr>'
        for m in meds
    )
    return _email_wrap(f"""
        <p>Hi <strong>{username}</strong>,</p>
        <p>✅ Prescription scanned! Medications added to your schedule:</p>
        <table style="width:100%;border-collapse:collapse;font-size:0.9rem;margin:16px 0;">
            <thead><tr style="background:#f0fdf4;">
                <th style="padding:10px;text-align:left;border-bottom:2px solid #d1fae5;">Medication</th>
                <th style="padding:10px;text-align:left;border-bottom:2px solid #d1fae5;">Dosage</th>
                <th style="padding:10px;text-align:left;border-bottom:2px solid #d1fae5;">Time</th>
            </tr></thead>
            <tbody>{rows}</tbody>
        </table>
    """)

# -----------------------------------------------------------------------
# BACKGROUND SCHEDULER — medication reminders
# Starts only inside a Gunicorn worker or direct `python app.py` run.
# NOT started during `python -c "from app import app"` import checks.
# -----------------------------------------------------------------------
def _run_reminders():
    with app.app_context():
        try:
            today        = datetime.now().strftime('%Y-%m-%d')
            current_time = datetime.now().strftime('%H:%M')

            for med in Medication.query.all():
                times = [t.strip() for t in med.frequency.split(',')] if med.frequency else ['08:00']
                for t in times:
                    if not Schedule.query.filter_by(medication_id=med.id, date=today, time=t).first():
                        db.session.add(Schedule(medication_id=med.id, date=today, time=t))
            db.session.commit()

            due = (Schedule.query.join(Medication)
                   .filter(Schedule.date == today, Schedule.taken == False,
                           Schedule.notified == False, Schedule.time <= current_time)
                   .all())
            for sch in due:
                u = sch.medication.owner
                send_email(
                    subject=f'⏰ MedTrack: Time to take {sch.medication.name}',
                    recipients=[u.email],
                    html_body=reminder_email_html(u.username, sch.medication.name, sch.medication.dosage, sch.time),
                )
                sch.notified = True
            db.session.commit()
        except Exception as e:
            print(f'[SCHEDULER ERROR] {e}')

# Detect whether we are running inside Gunicorn or as __main__
_running_in_gunicorn = "gunicorn" in os.environ.get("SERVER_SOFTWARE", "")
_running_as_main     = __name__ == "__main__"

if _running_in_gunicorn or _running_as_main:
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        _scheduler = BackgroundScheduler(daemon=True)
        _scheduler.add_job(func=_run_reminders, trigger='interval', minutes=1)
        _scheduler.start()
        atexit.register(lambda: _scheduler.shutdown(wait=False))
        print("[SCHEDULER] Reminder job started (every 1 min)")
    except Exception as e:
        print(f"[SCHEDULER WARNING] Could not start: {e}")

# -----------------------------------------------------------------------
# ROUTES
# -----------------------------------------------------------------------
@app.route('/')
def home():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        identifier = request.form.get('username', '').strip()
        password   = request.form.get('password', '')

        user = User.query.filter(
            (User.username == identifier) | (User.email == identifier)
        ).first()

        if user and check_password_hash(user.password_hash, password):
            login_user(user)

            today     = datetime.now().strftime('%Y-%m-%d')
            rows_html = ''
            for med in Medication.query.filter_by(user_id=user.id).all():
                sch = Schedule.query.filter_by(medication_id=med.id, date=today).first()
                t   = sch.time if sch else '—'
                rows_html += (f'<tr><td style="padding:8px;">{med.name}</td>'
                              f'<td style="padding:8px;">{med.dosage}</td>'
                              f'<td style="padding:8px;">{t}</td></tr>')

            send_email(
                subject='👋 MedTrack: You just logged in',
                recipients=[user.email],
                html_body=login_email_html(user.username, rows_html),
            )
            return redirect(url_for('dashboard'))
        flash('Invalid username or password')

    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        email    = request.form.get('email', '').strip() or None
        phone    = request.form.get('phone', '').strip() or None

        if User.query.filter_by(username=username).first():
            flash('Username already exists')
        elif email and User.query.filter_by(email=email).first():
            flash('An account with that email already exists')
        else:
            new_user = User(
                username=username, email=email, phone=phone,
                password_hash=generate_password_hash(password),
            )
            db.session.add(new_user)
            db.session.commit()
            login_user(new_user)
            if email:  # Only send if user provided an email address
                send_email('Welcome to MedTrack! 💊', [email], welcome_email_html(username))
            return redirect(url_for('dashboard'))

    return render_template('signup.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('index.html', user=current_user)

# -----------------------------------------------------------------------
# API — SCHEDULE
# -----------------------------------------------------------------------
@app.route('/api/schedule', methods=['GET'])
@login_required
def get_schedule():
    today = datetime.now().strftime('%Y-%m-%d')
    rows  = []
    for med in Medication.query.filter_by(user_id=current_user.id).all():
        times = [t.strip() for t in med.frequency.split(',')] if med.frequency else ['08:00']
        for t in times:
            sch = Schedule.query.filter_by(medication_id=med.id, date=today, time=t).first()
            if not sch:
                sch = Schedule(medication_id=med.id, date=today, time=t)
                db.session.add(sch)
                db.session.commit()
            rows.append({'id': f'dose-{sch.id}', 'db_id': sch.id,
                         'title': med.name, 'desc': med.dosage,
                         'time': sch.time, 'completed': sch.taken})
    rows.sort(key=lambda x: x['time'])
    return jsonify(rows)

@app.route('/api/notifications', methods=['GET'])
@login_required
def check_notifications():
    today        = datetime.now().strftime('%Y-%m-%d')
    current_time = datetime.now().strftime('%H:%M')
    due = (Schedule.query.join(Medication)
           .filter(Medication.user_id == current_user.id,
                   Schedule.date == today, Schedule.taken == False,
                   Schedule.notified == False, Schedule.time <= current_time)
           .all())
    out = []
    for sch in due:
        out.append({'id': sch.id, 'title': sch.medication.name,
                    'desc': sch.medication.dosage, 'time': sch.time})
        sch.notified = True
    db.session.commit()
    return jsonify({'notifications': out})

@app.route('/api/take/<int:schedule_id>', methods=['POST'])
@login_required
def take_dose(schedule_id):
    sch = db.session.get(Schedule, schedule_id)
    if sch and sch.medication.user_id == current_user.id:
        sch.taken = True
        db.session.commit()
        return jsonify({'success': True})
    return jsonify({'success': False}), 400

@app.route('/api/schedule/<int:schedule_id>/time', methods=['POST'])
@login_required
def edit_dose_time(schedule_id):
    sch = db.session.get(Schedule, schedule_id)
    if not sch or sch.medication.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 400
    data     = request.json or {}
    new_time = data.get('time', '')
    if not new_time:
        return jsonify({'success': False, 'message': 'No time provided'}), 400
    try:
        sch.time = new_time
        sch.notified = False
        med = sch.medication
        if ',' not in med.frequency:
            med.frequency = new_time
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

# -----------------------------------------------------------------------
# API — REPORTS
# -----------------------------------------------------------------------
@app.route('/api/reports', methods=['GET'])
@login_required
def get_reports():
    data = []
    for p in Prescription.query.filter_by(user_id=current_user.id).order_by(Prescription.id.desc()).all():
        meds = json.loads(p.detected_meds_json) if p.detected_meds_json else []
        if p.image_filename:
            img = p.image_filename if p.image_filename.startswith('http') \
                  else f'/static/uploads/{p.image_filename}'
        else:
            img = None
        data.append({'id': p.id, 'scanned_at': p.scanned_at,
                     'summary': p.summary, 'image': img, 'meds': meds})
    return jsonify(data)

# -----------------------------------------------------------------------
# API — SCAN
# -----------------------------------------------------------------------
@app.route('/api/scan', methods=['POST'])
@login_required
def scan_prescription():
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400
    f = request.files['file']
    if not f.filename:
        return jsonify({'error': 'No file selected'}), 400

    filename    = secure_filename(f.filename)
    image_bytes = f.read()

    # Upload image
    stored_ref = filename
    if CLOUDINARY_ENABLED:
        try:
            result   = cloudinary.uploader.upload(
                image_bytes, folder='medtrack/prescriptions',
                public_id=f"{current_user.id}_{datetime.now().strftime('%Y%m%d%H%M%S')}",
                resource_type='image')
            stored_ref = result['secure_url']
        except Exception as e:
            print(f'[CLOUDINARY ERROR] {e}')
            # fall back to disk
            with open(os.path.join(app.config['UPLOAD_FOLDER'], filename), 'wb') as fh:
                fh.write(image_bytes)
    else:
        with open(os.path.join(app.config['UPLOAD_FOLDER'], filename), 'wb') as fh:
            fh.write(image_bytes)

    # Gemini scan
    detected = []
    raw_text = ''
    try:
        from google.genai import types as genai_types
        client   = get_gemini_client()
        ext      = os.path.splitext(filename)[1].lower()
        mime_map = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
                    '.png': 'image/png',  '.webp': 'image/webp', '.gif': 'image/gif'}
        mime     = mime_map.get(ext, 'image/jpeg')

        resp = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=[
                genai_types.Part.from_bytes(data=image_bytes, mime_type=mime),
                ('You are an expert pharmacist. Extract ALL medications from this prescription image. '
                 'Return a valid JSON array where each item has keys "name", "dosage", and "time" '
                 '(24h format; morning=08:00, noon=13:00, evening=18:00, bedtime=22:00). '
                 'One object per dose time. Return [] if none found. JSON only, no markdown.')
            ],
            config=genai_types.GenerateContentConfig(response_mime_type='application/json')
        )

        raw_text = resp.text.strip()
        if raw_text.startswith('```'):
            raw_text = re.sub(r'^```[a-zA-Z]*\n?', '', raw_text)
            raw_text = re.sub(r'```$', '', raw_text).strip()

        detected = json.loads(raw_text)
        if isinstance(detected, dict):
            for key in ('medications', 'meds', 'data', 'results'):
                if key in detected and isinstance(detected[key], list):
                    detected = detected[key]
                    break
            else:
                detected = []
        if not isinstance(detected, list):
            detected = []
        if not detected:
            return jsonify({'error': 'No medications detected. Please ensure the prescription is clearly visible.'}), 400

    except json.JSONDecodeError as je:
        print(f'[SCAN JSON ERROR] {je}  raw={raw_text[:300]}')
        return jsonify({'error': 'AI response could not be parsed. Please try again.'}), 500
    except Exception as e:
        print(f'[GEMINI ERROR] {type(e).__name__}: {e}')
        return jsonify({'error': f'Scan failed: {str(e)}'}), 500

    # Persist medications
    today = datetime.now().strftime('%Y-%m-%d')
    for item in detected:
        freq = item.get('time', '08:00')
        if not Medication.query.filter_by(user_id=current_user.id, name=item['name'], frequency=freq).first():
            med = Medication(name=item['name'], dosage=item['dosage'],
                             frequency=freq, user_id=current_user.id)
            db.session.add(med)
            db.session.commit()
            db.session.add(Schedule(medication_id=med.id, time=freq, date=today))
            db.session.commit()

    # Save prescription record
    med_names    = ', '.join(m['name'] for m in detected)
    prescription = Prescription(
        user_id=current_user.id, image_filename=stored_ref,
        scanned_at=datetime.now().strftime('%Y-%m-%d %H:%M'),
        detected_meds_json=json.dumps(detected),
        summary=f'{len(detected)} medication(s): {med_names}',
    )
    db.session.add(prescription)
    db.session.commit()

    send_email('✅ MedTrack: Prescription Scheduled',
               [current_user.email],
               prescription_email_html(current_user.username, detected))

    return jsonify({'success': True, 'detected': detected})

# -----------------------------------------------------------------------
# ENTRY POINT (local dev only)
# -----------------------------------------------------------------------
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
