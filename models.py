from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=True)
    phone = db.Column(db.String(20), unique=True, nullable=True)
    medications = db.relationship('Medication', backref='owner', lazy=True, cascade="all, delete-orphan")
    prescriptions = db.relationship('Prescription', backref='owner', lazy=True, cascade="all, delete-orphan")

class Medication(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    dosage = db.Column(db.String(100), nullable=False)
    frequency = db.Column(db.String(50), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    schedules = db.relationship('Schedule', backref='medication', lazy=True, cascade="all, delete-orphan")

class Schedule(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    medication_id = db.Column(db.Integer, db.ForeignKey('medication.id'), nullable=False)
    time = db.Column(db.String(10), nullable=False)
    date = db.Column(db.String(10), nullable=False, default=lambda: datetime.now().strftime('%Y-%m-%d'))
    taken = db.Column(db.Boolean, default=False)
    notified = db.Column(db.Boolean, default=False)

class Prescription(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    # Wide enough for full Cloudinary HTTPS URLs (~120 chars) or local filenames
    image_filename = db.Column(db.String(500), nullable=True)
    scanned_at = db.Column(db.String(30), nullable=False, default=lambda: datetime.now().strftime('%Y-%m-%d %H:%M'))
    detected_meds_json = db.Column(db.Text, nullable=True)
    summary = db.Column(db.String(300), nullable=True)
