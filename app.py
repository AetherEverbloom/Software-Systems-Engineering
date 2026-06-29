import os
import sqlite3
import uuid
from datetime import date, timedelta
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from PIL import Image
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / os.getenv("DATABASE", "instance/cookbook.sqlite")
UPLOAD_FOLDER = BASE_DIR / os.getenv("UPLOAD_FOLDER", "static/uploads")
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret-key")
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_CONTENT_LENGTH", "2097152"))


def get_db():
    if "db" not in g:
        DATABASE.parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@app.cli.command("init-db")
def init_db_command():
    db = get_db()
    with app.open_resource("schema.sql") as schema:
        db.executescript(schema.read().decode("utf8"))
    print("Initialized the database.")


@app.before_request
def load_logged_in_user():
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        g.user = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            flash("Please log in first.")
            return redirect(url_for("login", next=request.path))
        return view(**kwargs)

    return wrapped_view


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_image(file_storage, folder, size):
    if not file_storage or not file_storage.filename:
        return ""
    if not allowed_file(file_storage.filename):
        flash("Please upload a JPG, PNG, or WebP image.")
        return ""

    upload_dir = UPLOAD_FOLDER / folder
    upload_dir.mkdir(parents=True, exist_ok=True)
    original = secure_filename(file_storage.filename)
    extension = original.rsplit(".", 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{extension}"
    path = upload_dir / filename

    image = Image.open(file_storage)
    image.thumbnail(size)
    if image.mode in ("RGBA", "P"):
        image = image.convert("RGB")
    image.save(path, optimize=True, quality=82)
    return f"uploads/{folder}/{filename}"


def recipe_query():
    return """
        SELECT recipes.*, users.username,
        EXISTS (
            SELECT 1 FROM favorites
            WHERE favorites.recipe_id = recipes.id AND favorites.user_id = ?
        ) AS is_favorite
        FROM recipes
        JOIN users ON users.id = recipes.user_id
    """


def current_user_id():
    return g.user["id"] if g.user else 0


def can_edit(recipe):
    return g.user and (g.user["role"] == "admin" or g.user["id"] == recipe["user_id"])


def split_ingredients(text):
    raw = text.replace("\n", ",").split(",")
    return [item.strip().lower() for item in raw if item.strip()]


@app.route("/")
def index():
    db = get_db()
    recipes = db.execute(
        recipe_query() + " ORDER BY recipes.created_at DESC LIMIT 6",
        (current_user_id(),),
    ).fetchall()
    categories = db.execute(
        "SELECT category, COUNT(*) AS count FROM recipes GROUP BY category ORDER BY category"
    ).fetchall()
    return render_template("index.html", recipes=recipes, categories=categories)


@app.route("/recipes")
def recipes():
    q = request.args.get("q", "").strip().lower()
    pantry = request.args.get("pantry", "").strip()
    params = [current_user_id()]
    where = []

    if q:
        like = f"%{q}%"
        where.append(
            "(LOWER(title) LIKE ? OR LOWER(description) LIKE ? OR LOWER(category) LIKE ? OR LOWER(cuisine) LIKE ? OR LOWER(ingredients) LIKE ?)"
        )
        params.extend([like, like, like, like, like])

    sql = recipe_query()
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY recipes.created_at DESC"
    all_recipes = get_db().execute(sql, params).fetchall()

    pantry_items = split_ingredients(pantry)
    if pantry_items:
        scored = []
        for recipe in all_recipes:
            ingredients = split_ingredients(recipe["ingredients"])
            score = sum(1 for item in pantry_items if any(item in ingredient for ingredient in ingredients))
            if score:
                scored.append((score, recipe))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        all_recipes = [recipe for _score, recipe in scored]

    return render_template("recipes.html", recipes=all_recipes, q=q, pantry=pantry)


@app.route("/recipes/<int:recipe_id>")
def recipe_detail(recipe_id):
    recipe = get_db().execute(recipe_query() + " WHERE recipes.id = ?", (current_user_id(), recipe_id)).fetchone()
    if recipe is None:
        abort(404)
    return render_template("recipe_detail.html", recipe=recipe, ingredients=split_ingredients(recipe["ingredients"]))


@app.route("/recipes/new", methods=("GET", "POST"))
@login_required
def recipe_new():
    if request.method == "POST":
        return save_recipe()
    return render_template("recipe_form.html", recipe=None)


@app.route("/recipes/<int:recipe_id>/edit", methods=("GET", "POST"))
@login_required
def recipe_edit(recipe_id):
    recipe = get_db().execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if recipe is None:
        abort(404)
    if not can_edit(recipe):
        abort(403)
    if request.method == "POST":
        return save_recipe(recipe)
    return render_template("recipe_form.html", recipe=recipe)


def save_recipe(recipe=None):
    form = request.form
    title = form.get("title", "").strip()
    description = form.get("description", "").strip()
    ingredients = form.get("ingredients", "").strip()
    instructions = form.get("instructions", "").strip()
    category = form.get("category", "").strip() or "Dinner"
    cuisine = form.get("cuisine", "").strip() or "Home Cooking"
    image_path = save_image(request.files.get("image"), "recipes", (1200, 900))

    if not title or not description or not ingredients or not instructions:
        flash("Title, description, ingredients, and instructions are required.")
        return render_template("recipe_form.html", recipe=recipe), 400

    values = (
        title,
        description,
        ingredients,
        instructions,
        int(form.get("prep_time") or 0),
        int(form.get("cook_time") or 0),
        int(form.get("servings") or 1),
        category,
        cuisine,
    )
    db = get_db()
    if recipe:
        final_image = image_path or recipe["image_path"]
        db.execute(
            """
            UPDATE recipes
            SET title = ?, description = ?, ingredients = ?, instructions = ?, prep_time = ?,
                cook_time = ?, servings = ?, category = ?, cuisine = ?, image_path = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            values + (final_image, recipe["id"]),
        )
        recipe_id = recipe["id"]
        flash("Recipe updated.")
    else:
        db.execute(
            """
            INSERT INTO recipes
            (user_id, title, description, ingredients, instructions, prep_time, cook_time, servings, category, cuisine, image_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (g.user["id"],) + values + (image_path,),
        )
        recipe_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        flash("Recipe added.")
    db.commit()
    return redirect(url_for("recipe_detail", recipe_id=recipe_id))


@app.post("/recipes/<int:recipe_id>/delete")
@login_required
def recipe_delete(recipe_id):
    recipe = get_db().execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if recipe is None:
        abort(404)
    if not can_edit(recipe):
        abort(403)
    db = get_db()
    db.execute("DELETE FROM meal_plans WHERE recipe_id = ?", (recipe_id,))
    db.execute("DELETE FROM favorites WHERE recipe_id = ?", (recipe_id,))
    db.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
    db.commit()
    flash("Recipe deleted.")
    return redirect(url_for("recipes"))


@app.post("/recipes/<int:recipe_id>/favorite")
@login_required
def favorite_toggle(recipe_id):
    db = get_db()
    existing = db.execute(
        "SELECT id FROM favorites WHERE user_id = ? AND recipe_id = ?",
        (g.user["id"], recipe_id),
    ).fetchone()
    if existing:
        db.execute("DELETE FROM favorites WHERE id = ?", (existing["id"],))
        flash("Removed from favorites.")
    else:
        db.execute("INSERT OR IGNORE INTO favorites (user_id, recipe_id) VALUES (?, ?)", (g.user["id"], recipe_id))
        flash("Saved to favorites.")
    db.commit()
    return redirect(request.referrer or url_for("recipes"))


@app.route("/favorites")
@login_required
def favorites():
    recipes = get_db().execute(
        recipe_query()
        + """
        JOIN favorites f ON f.recipe_id = recipes.id
        WHERE f.user_id = ?
        ORDER BY f.created_at DESC
        """,
        (g.user["id"], g.user["id"]),
    ).fetchall()
    return render_template("recipes.html", recipes=recipes, q="", pantry="", page_title="My Favorites")


@app.route("/meal-plan", methods=("GET", "POST"))
@login_required
def meal_plan():
    db = get_db()
    if request.method == "POST":
        planned_date = request.form["planned_date"]
        meal_slot = request.form["meal_slot"]
        recipe_id = request.form["recipe_id"]
        if recipe_id:
            db.execute(
                """
                INSERT INTO meal_plans (user_id, recipe_id, planned_date, meal_slot)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id, planned_date, meal_slot)
                DO UPDATE SET recipe_id = excluded.recipe_id
                """,
                (g.user["id"], recipe_id, planned_date, meal_slot),
            )
        else:
            db.execute(
                "DELETE FROM meal_plans WHERE user_id = ? AND planned_date = ? AND meal_slot = ?",
                (g.user["id"], planned_date, meal_slot),
            )
        db.commit()
        return redirect(url_for("meal_plan", start=request.args.get("start", "")))

    start_param = request.args.get("start")
    start_day = date.fromisoformat(start_param) if start_param else date.today()
    week_start = start_day - timedelta(days=start_day.weekday())
    days = [week_start + timedelta(days=offset) for offset in range(7)]
    plans = db.execute(
        """
        SELECT meal_plans.*, recipes.title
        FROM meal_plans
        JOIN recipes ON recipes.id = meal_plans.recipe_id
        WHERE meal_plans.user_id = ? AND planned_date BETWEEN ? AND ?
        """,
        (g.user["id"], days[0].isoformat(), days[-1].isoformat()),
    ).fetchall()
    plan_map = {(row["planned_date"], row["meal_slot"]): row for row in plans}
    all_recipes = db.execute("SELECT id, title FROM recipes ORDER BY title").fetchall()
    return render_template(
        "meal_plan.html",
        days=days,
        slots=["breakfast", "lunch", "dinner"],
        plan_map=plan_map,
        recipes=all_recipes,
        prev_week=(week_start - timedelta(days=7)).isoformat(),
        next_week=(week_start + timedelta(days=7)).isoformat(),
    )


@app.route("/profile/<username>")
def profile(username):
    user = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if user is None:
        abort(404)
    recipes = get_db().execute(
        recipe_query() + " WHERE recipes.user_id = ? ORDER BY recipes.created_at DESC",
        (current_user_id(), user["id"]),
    ).fetchall()
    return render_template("profile.html", profile_user=user, recipes=recipes)


@app.route("/settings/profile", methods=("GET", "POST"))
@login_required
def profile_settings():
    if request.method == "POST":
        bio = request.form.get("bio", "").strip()
        image_path = save_image(request.files.get("profile_image"), "profiles", (400, 400))
        db = get_db()
        if image_path:
            db.execute("UPDATE users SET bio = ?, profile_image = ? WHERE id = ?", (bio, image_path, g.user["id"]))
        else:
            db.execute("UPDATE users SET bio = ? WHERE id = ?", (bio, g.user["id"]))
        db.commit()
        flash("Profile updated.")
        return redirect(url_for("profile", username=g.user["username"]))
    return render_template("profile_settings.html")


@app.route("/signup", methods=("GET", "POST"))
def signup():
    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        if not username or not email or not password:
            flash("All fields are required.")
        else:
            try:
                db = get_db()
                db.execute(
                    "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                    (username, email, generate_password_hash(password)),
                )
                db.commit()
                flash("Account created. Please log in.")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("Username or email is already registered.")
    return render_template("auth.html", mode="signup")


@app.route("/login", methods=("GET", "POST"))
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        user = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(request.args.get("next") or url_for("index"))
        flash("Invalid username or password.")
    return render_template("auth.html", mode="login")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out.")
    return redirect(url_for("index"))


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


if __name__ == "__main__":
    app.run(debug=True)
