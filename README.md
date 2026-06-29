# Gather & Garnish

A Flask, HTML, and SQLite cookbook website for a software systems engineering demo. It includes public recipe browsing, accounts, favorites, local image uploads, profile pictures, and a weekly meal planner.

## Local Setup

Run these commands from this workspace:

```powershell
cd "C:\Users\xhene\Documents\Software systems engineering"
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
flask --app app init-db
python seed.py
flask --app app run
```

Then open:

```text
http://127.0.0.1:5000/
```

## Demo Accounts

```text
Admin:  admin / admin123
Member: mila  / demo123
```

## Configuration

Copy `.env.example` to `.env` if you want to customize local settings.

```env
FLASK_APP=app.py
FLASK_DEBUG=1
SECRET_KEY=replace-this-locally
DATABASE=instance/cookbook.sqlite
UPLOAD_FOLDER=static/uploads
MAX_CONTENT_LENGTH=2097152
```

## Viewing SQLite Data With DBeaver

The local SQLite database is created here after you run `flask --app app init-db`:

```text
C:\Users\xhene\Documents\Software systems engineering\instance\cookbook.sqlite
```

To open it in DBeaver:

1. Open DBeaver.
2. Select **Database > New Database Connection**.
3. Choose **SQLite**.
4. For the database file, browse to:

   ```text
   C:\Users\xhene\Documents\Software systems engineering\instance\cookbook.sqlite
   ```

5. Click **Test Connection**.
6. If DBeaver asks to download the SQLite driver, allow it.
7. Click **Finish**.
8. Expand the connection, then open **Tables** to view:
   - `users`
   - `recipes`
   - `favorites`
   - `meal_plans`

If the database file does not exist yet, run:

```powershell
flask --app app init-db
python seed.py
```

Tip: stop the Flask app before manually editing rows in DBeaver. Viewing data while Flask is running is fine, but editing the database from two places at once can cause SQLite lock errors.

## Features

- Public recipe browsing and recipe detail pages
- Text search by title, description, category, cuisine, and ingredients
- "What do I have?" ingredient filtering
- Signup, login, and logout
- Recipe creation and editing
- Owner/admin permissions
- Favorites
- Profile pages with uploaded profile pictures
- Recipe image uploads with resizing/compression
- Weekly meal planner with breakfast, lunch, and dinner slots




