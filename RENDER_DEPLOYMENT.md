# MedTrack — Render Deployment Guide

This project is configured and tested for deployment on **Render.com**.

## Quick Deployment Steps

### 1. Database (Render PostgreSQL)
1. Go to **Render Dashboard** $\rightarrow$ **New +** $\rightarrow$ **PostgreSQL**.
2. Name: `medtrack-db`, Database: `medtrack`, User: `medtrack_user`.
3. Copy the **Internal Database URL**.

### 2. Web Service (Customer Portal)
1. Go to **New +** $\rightarrow$ **Web Service**.
2. Connect repository: `https://github.com/amshuvardhanreddy732-bot/MEDTRACK`.
3. Configure:
   - **Name**: `medtrack-customer`
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn app:app --workers 1 --threads 2 --timeout 120`
   - **Health Check Path**: `/health`
4. Add Environment Variables:
   - `DATABASE_URL`: *(Your PostgreSQL Internal URL)*
   - `SECRET_KEY`: *(Generate random string)*
   - `PYTHON_VERSION`: `3.11.0`
   - `GEMINI_API_KEY`: *(Your Google AI Studio API Key)*
   - `MAIL_USERNAME`: `patlollakarthikreddy77990@gmail.com`
   - `MAIL_PASSWORD`: `whgg tvzj kmgf dzvz`
   - `CLOUDINARY_URL`: *(Optional, for cloud persistent image storage)*

### 3. Web Service (Admin Portal - Optional)
1. **New +** $\rightarrow$ **Web Service** $\rightarrow$ Same Repository.
2. Configure:
   - **Name**: `medtrack-admin`
   - **Start Command**: `gunicorn admin_app:app --workers 1 --threads 2 --timeout 120`
   - **Health Check Path**: `/health`
   - Environment variables: same `DATABASE_URL`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`.
