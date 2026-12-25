# CanteenX AI — Customer Website

A Flask customer-facing canteen ordering website with:
- Food menu and prices
- Add/remove items and quantity controls
- Cart total calculation
- Sarvam AI speech-to-text voice ordering
- Order confirmation with generated order ID

## Important limitation

This version is the customer website only. It does **not** include customer login,
a canteen dashboard, payment processing, or persistent order storage. The order
endpoint returns a confirmation and generated ID; orders are not saved.

## 1. Open the project in PowerShell

```powershell
cd "D:\Lizzy Project\CanteenX-AI"
```

Extract this ZIP into that folder, or use the extracted folder directly.

## 2. Create and activate a virtual environment

```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, run this once in the current terminal:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

## 3. Install dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 4. Configure Sarvam API key

1. Make a copy of `.env.example` and name the copy `.env`.
2. Open `.env`.
3. Replace the placeholder with your NEW Sarvam API key.

Example:

```env
SARVAM_API_KEY=your_new_key_here
```

Do not share your API key or upload `.env` to GitHub. If an earlier key was pasted into a chat or public place, revoke it and generate a new one.

## 5. Run the website

```powershell
python app.py
```

Open this address in Chrome:

http://127.0.0.1:5000

Allow microphone permission when prompted. Voice recording generally requires localhost or HTTPS.

## Azure deployment note

For Azure App Service, set `SARVAM_API_KEY` under the App Service's Environment variables / Configuration settings. Do not upload `.env` to Azure or commit it to GitHub. The included `gunicorn` dependency is for Linux App Service startup; a typical startup command is:

```bash
gunicorn --bind=0.0.0.0:8000 app:app
```

Check the App Service's configured port/startup settings before deployment.

## Included files

- `app.py` — Flask backend and Sarvam voice endpoint
- `templates/index.html` — customer website, styling, and browser JavaScript
- `requirements.txt` — Python dependencies
- `.env.example` — safe API-key template
- `.gitignore` — excludes secrets and virtual environment
