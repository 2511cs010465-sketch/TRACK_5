import os
import sys
import threading
import cloudinary
import cloudinary.uploader
from functools import wraps
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, Response
from flask_mail import Mail, Message
from datetime import datetime

load_dotenv()

# Initialize a new Flask app for the Admin Dashboard
app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('ADMIN_SECRET_KEY', 'medtrack-admin-secret-key')

basedir = os.path.abspath(os.path.dirname(__file__))
instance_path = os.path.join(basedir, 'instance')
os.makedirs(instance_path, exist_ok=True)

db_uri = os.environ.get('DATABASE_URL')
if db_uri and db_uri.startswith("postgres://"):
    db_uri = db_uri.replace("postgres://", "postgresql://", 1)

app.config['SQLALCHEMY_DATABASE_URI'] = db_uri or f"sqlite:///{os.path.join(instance_path, 'medtrack.db')}"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
    'pool_pre_ping': True,
    'pool_recycle': 300,
}

# --- CLOUDINARY CONFIG ---
_cloudinary_url = os.environ.get('CLOUDINARY_URL', '')
if _cloudinary_url:
    cloudinary.config(cloudinary_url=_cloudinary_url)

# Copy Mail config from main app
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = os.getenv('MAIL_USERNAME', 'patlollakarthikreddy77990@gmail.com')
app.config['MAIL_PASSWORD'] = os.getenv('MAIL_PASSWORD', '')
app.config['MAIL_DEFAULT_SENDER'] = ('MedTrack Admin', os.getenv('MAIL_USERNAME', 'patlollakarthikreddy77990@gmail.com'))

# --- Import shared models (fixes duplicate model definitions) ---
from models import db, User, Medication, Schedule, Prescription
db.init_app(app)

mail = Mail(app)

# Health check route — must be registered before DB init so Render can probe it
@app.route('/health')
def health():
    return jsonify({'status': 'ok'}), 200

# Create tables at module load time (safe with --workers 1)
with app.app_context():
    try:
        db.create_all()
        print("[ADMIN DB] Tables created / verified OK")
    except Exception as e:
        print(f"[ADMIN DB STARTUP ERROR] {e}", file=sys.stderr)

# -----------------------------------------------------------------------
# HTTP BASIC AUTH — protects all admin routes (Issue #7)
# Set ADMIN_USERNAME and ADMIN_PASSWORD env vars on Render dashboard.
# -----------------------------------------------------------------------
ADMIN_USERNAME = os.getenv('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', 'medtrack-admin-2024')

def check_auth(username, password):
    return username == ADMIN_USERNAME and password == ADMIN_PASSWORD

def require_admin_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.authorization
        if not auth or not check_auth(auth.username, auth.password):
            return Response(
                'Admin access required. Please authenticate.',
                401,
                {'WWW-Authenticate': 'Basic realm="MedTrack Admin"'}
            )
        return f(*args, **kwargs)
    return decorated

# -----------------------------------------------------------------------
# ASYNC EMAIL HELPER & STATS COUNTER
# -----------------------------------------------------------------------
class AdminStat(db.Model):
    __tablename__ = 'admin_stat'
    id = db.Column(db.Integer, primary_key=True)
    custom_emails_sent = db.Column(db.Integer, default=0)

def increment_custom_emails():
    with app.app_context():
        stat = AdminStat.query.first()
        if not stat:
            stat = AdminStat(custom_emails_sent=0)
            db.session.add(stat)
        stat.custom_emails_sent += 1
        db.session.commit()

def send_email_async(app, msg, is_custom=False):
    with app.app_context():
        try:
            mail.send(msg)
            if is_custom:
                increment_custom_emails()
        except Exception as e:
            print(f'[ADMIN EMAIL ERROR] {e}')

def send_email(subject, recipients, html_body, is_custom=False):
    if not recipients or not recipients[0]:
        return
    msg = Message(subject=subject, recipients=recipients)
    msg.html = html_body
    t = threading.Thread(target=send_email_async, args=(app, msg, is_custom))
    t.daemon = True
    t.start()

# -----------------------------------------------------------------------
# ADMIN ROUTES
# -----------------------------------------------------------------------
@app.route('/')
@require_admin_auth
def admin_dashboard():
    users = User.query.all()
    meds = db.session.query(Medication, User).join(User, Medication.user_id == User.id).all()
    medications_data = []
    for med, usr in meds:
        medications_data.append({
            'id': med.id, 'name': med.name, 'dosage': med.dosage, 'frequency': med.frequency,
            'user_id': usr.id, 'username': usr.username
        })

    notifications = db.session.query(Schedule, Medication, User)\
        .join(Medication, Schedule.medication_id == Medication.id)\
        .join(User, Medication.user_id == User.id)\
        .filter(Schedule.notified == True)\
        .order_by(Schedule.date.desc(), Schedule.time.desc())\
        .all()

    notif_logs = []
    for sch, med, usr in notifications:
        notif_logs.append({
            'schedule_id': sch.id,
            'username': usr.username,
            'email': usr.email,
            'medication': med.name,
            'dosage': med.dosage,
            'time': sch.time,
            'date': sch.date,
            'notified': sch.notified
        })

    reports_data = db.session.query(Prescription, User).join(User, Prescription.user_id == User.id).order_by(Prescription.scanned_at.desc()).all()
    reports = []
    for rep, usr in reports_data:
        user_total_scans = Prescription.query.filter_by(user_id=usr.id).count()
        # Resolve image URL — Cloudinary URL (already full) or local fallback
        if rep.image_filename and rep.image_filename.startswith('http'):
            image_url = rep.image_filename
        elif rep.image_filename:
            image_url = f'/static/uploads/{rep.image_filename}'
        else:
            image_url = None
        reports.append({
            'id': rep.id,
            'username': usr.username,
            'user_total_scans': user_total_scans,
            'scanned_at': rep.scanned_at,
            'summary': rep.summary,
            'detected_meds_json': rep.detected_meds_json,
            'image_url': image_url  # Use computed URL directly
        })

    return render_template('admin_dashboard.html', users=users, medications=medications_data, notifications=notif_logs, reports=reports)

@app.route('/api/stats')
@require_admin_auth
def get_stats():
    # Regular emails sent via schedule notification loop
    scheduled_emails = Schedule.query.filter_by(notified=True).count()

    # Custom emails sent via the "Push" or "Msg" button in the admin interface
    stat = AdminStat.query.first()
    custom_emails = stat.custom_emails_sent if stat else 0

    total_emails = scheduled_emails + custom_emails

    return jsonify({
        'users': User.query.count(),
        'medications': Medication.query.count(),
        'notifications_sent': total_emails,
        'reports': Prescription.query.count()
    })

# --- USER ROUTES ---
@app.route('/api/users/<int:user_id>', methods=['POST', 'DELETE'])
@require_admin_auth
def api_users(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({'success': False, 'message': 'User not found'}), 404

    if request.method == 'DELETE':
        try:
            db.session.delete(user)
            db.session.commit()
            return jsonify({'success': True, 'message': 'User deleted'})
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'message': str(e)}), 400

    data = request.json or {}
    if 'username' in data: user.username = data['username']
    if 'email' in data: user.email = data['email']
    if 'phone' in data: user.phone = data['phone']
    try:
        db.session.commit()
        return jsonify({'success': True, 'message': 'User updated'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 400

@app.route('/api/users/<int:user_id>/notify', methods=['POST'])
@require_admin_auth
def notify_user(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({'success': False, 'message': 'User not found'}), 404

    msg = request.json.get('message', 'Hello from MedTrack Admin!')

    html = f"""
    <div style="font-family:Arial,sans-serif;max-width:600px;margin:auto;border:1px solid #e2e8f0;border-radius:12px;overflow:hidden;">
        <div style="background:linear-gradient(135deg,#0ea5e9,#38bdf8);padding:24px;text-align:center;">
            <h1 style="color:white;margin:0;font-size:1.6rem;">Admin Message</h1>
        </div>
        <div style="padding:28px;background:white;">
            <p>Hi <strong>{user.username}</strong>,</p>
            <p>{msg}</p>
        </div>
    </div>
    """
    send_email(subject="MedTrack Admin Alert", recipients=[user.email], html_body=html, is_custom=True)
    return jsonify({'success': True, 'message': 'Message sent'})

# --- MEDICATION ROUTES ---
@app.route('/api/medications/<int:med_id>', methods=['POST', 'DELETE'])
@require_admin_auth
def api_medications(med_id):
    med = db.session.get(Medication, med_id)
    if med is None:
        return jsonify({'success': False, 'message': 'Medication not found'}), 404

    if request.method == 'DELETE':
        try:
            db.session.delete(med)
            db.session.commit()
            return jsonify({'success': True, 'message': 'Medication deleted'})
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'message': str(e)}), 400

    data = request.json or {}
    if 'name' in data: med.name = data['name']
    if 'dosage' in data: med.dosage = data['dosage']
    if 'frequency' in data: med.frequency = data['frequency']
    try:
        db.session.commit()
        return jsonify({'success': True, 'message': 'Medication updated'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 400

# --- SCHEDULE ROUTES (NOTIFICATION LOG) ---
@app.route('/api/schedules/<int:sch_id>', methods=['POST', 'DELETE'])
@require_admin_auth
def api_schedules(sch_id):
    sch = db.session.get(Schedule, sch_id)
    if sch is None:
        return jsonify({'success': False, 'message': 'Schedule not found'}), 404

    if request.method == 'DELETE':
        try:
            db.session.delete(sch)
            db.session.commit()
            return jsonify({'success': True, 'message': 'Schedule log deleted'})
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'message': str(e)}), 400

    data = request.json or {}
    if 'date' in data:
        sch.date = data['date']
        sch.notified = False
    if 'time' in data:
        sch.time = data['time']
        sch.notified = False

        # Also update the Medication frequency so it stays synced for future days generated
        med = sch.medication
        if ',' not in med.frequency:
            med.frequency = data['time']
    try:
        db.session.commit()
        return jsonify({'success': True, 'message': 'Schedule updated'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 400

# --- REPORTS ROUTES ---
@app.route('/api/reports_data', methods=['GET'])
@require_admin_auth
def get_reports_data():
    reports_data = db.session.query(Prescription, User).join(User, Prescription.user_id == User.id).order_by(Prescription.scanned_at.desc()).all()
    reports = []
    for rep, usr in reports_data:
        user_total_scans = Prescription.query.filter_by(user_id=usr.id).count()
        if rep.image_filename and rep.image_filename.startswith('http'):
            image_url = rep.image_filename
        elif rep.image_filename:
            image_url = f'/static/uploads/{rep.image_filename}'
        else:
            image_url = None
        reports.append({
            'id': rep.id,
            'username': usr.username,
            'user_total_scans': user_total_scans,
            'scanned_at': rep.scanned_at,
            'summary': rep.summary,
            'detected_meds_json': rep.detected_meds_json,
            'image_url': image_url  # Use computed URL directly
        })
    return jsonify({'success': True, 'reports': reports})

@app.route('/api/reports/<int:report_id>', methods=['DELETE'])
@require_admin_auth
def api_reports(report_id):
    report = db.session.get(Prescription, report_id)
    if report is None:
        return jsonify({'success': False, 'message': 'Report not found'}), 404
    try:
        db.session.delete(report)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Report deleted'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 400

@app.route('/api/schedules/<int:sch_id>/push', methods=['POST'])
@require_admin_auth
def push_schedule(sch_id):
    sch = db.session.get(Schedule, sch_id)
    if sch is None:
        return jsonify({'success': False, 'message': 'Schedule not found'}), 404

    med = sch.medication
    user = med.owner

    html = f"""
    <div style="font-family:Arial,sans-serif;max-width:600px;margin:auto;border:1px solid #e2e8f0;border-radius:12px;overflow:hidden;">
        <div style="background:linear-gradient(135deg,#f59e0b,#fbbf24);padding:24px;text-align:center;">
            <h1 style="color:white;margin:0;font-size:1.6rem;">Admin Reminder</h1>
        </div>
        <div style="padding:28px;background:white;">
            <p>Hi <strong>{user.username}</strong>,</p>
            <p>This is an administrative reminder to take your medication:</p>
            <div style="background:#fef3c7;border-left:4px solid #f59e0b;padding:18px;border-radius:8px;margin:16px 0;">
                <h2 style="color:#b45309;margin:0 0 6px 0;">{med.name}</h2>
                <p style="color:#92400e;margin:0;">📋 {med.dosage}</p>
                <p style="color:#92400e;margin:4px 0 0 0;">🕐 Scheduled: {sch.date} at {sch.time}</p>
            </div>
            <p>Please log in to MedTrack to mark this dose as taken.</p>
        </div>
    </div>
    """
    send_email(subject=f"💊 Admin Push: {med.name} Reminder", recipients=[user.email], html_body=html, is_custom=True)

    sch.notified = True  # Ensures it shows up in "Sent Logs" if it wasn't already
    db.session.commit()

    return jsonify({'success': True, 'message': 'Push reminder sent'})

# -----------------------------------------------------------------------
# NOTE: The medication reminder scheduler has been REMOVED from admin_app.py.
# Only app.py runs the reminder scheduler to prevent duplicate emails (Issue #1).
# -----------------------------------------------------------------------

if __name__ == '__main__':
    print("Starting MedTrack Admin Dashboard on port 5001...")
    with app.app_context():
        db.create_all()
    app.run(host='0.0.0.0', port=5001, debug=True)
