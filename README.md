# Jumba App — Deploy on Render (Free)

## What's included
- Backend + SQLite database
- Admin panel
- Loading screen (mbwembwe) while server wakes up
- M-Pesa number: 0768431997
- Property types: nyumba, kiwanja, duka, ofisi, fremu, ghala...

## Demo accounts
| Role  | Email           | Password |
|-------|-----------------|----------|
| Admin | admin@jumba.tz  | admin123 |
| Owner | owner@demo.tz  | demo123  |
| Renter| renter@demo.tz  | demo123  |

Admin panel: https://YOUR-APP.onrender.com/admin

## Deploy steps (Render + GitHub)

### 1. Create GitHub account (free)
https://github.com/signup

### 2. Create new repository
- Name: `jumba-app`
- Public
- Do NOT add README

### 3. Upload these files to GitHub
On the repo page → "uploading an existing file"
Upload EVERYTHING inside this folder (server.py, index.html, admin.html, css/, js/, Procfile, requirements.txt, render.yaml, runtime.txt)

### 4. Deploy on Render
1. Go to https://render.com → Sign up (with GitHub)
2. New → Web Service
3. Connect the `jumba-app` repo
4. Settings:
   - Name: jumba-app
   - Runtime: Python 3
   - Build Command: `echo ok`
   - Start Command: `python server.py`
5. Create Web Service

### 5. Wait 2–5 minutes
You will get a link like: https://jumba-app.onrender.com

### Notes
- Free tier sleeps after ~15 min idle → first open shows loading screen (20–40 sec)
- After wake-up, app is fast
- Database resets if the free service is fully wiped (rare); for production later use paid disk
