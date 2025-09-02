from flask import Flask, render_template, request, redirect, url_for, session
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
import psycopg2
import os

app = Flask(__name__)
app.secret_key = "supersecretkey"  # change in production

# ---------------- LOGIN SETUP ----------------
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

# ---------------- DATABASE CONNECTION ----------------
def get_db_connection():
    conn = psycopg2.connect(
        dbname="memory_agent_db",
        user="postgres",          # replace with your pg username
        password="password",      # replace with your pg password
        host="localhost",
        port="5432"
    )
    return conn


# ---------------- USER MODEL ----------------
class User(UserMixin):
    def __init__(self, id, username):
        self.id = id
        self.username = username


@login_manager.user_loader
def load_user(user_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM auth.users WHERE id = %s", (int(user_id),))
    user = cur.fetchone()
    cur.close()
    conn.close()
    if user:
        return User(id=user[0], username=user[1])
    return None


# ---------------- ROUTES ----------------

@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT id, name, password FROM auth.users WHERE email = %s", (email,))
        user = cur.fetchone()
        cur.close()
        conn.close()

        if user and user[2] == password:  # ⚠️ later we’ll hash passwords
            user_obj = User(id=user[0], username=user[1])
            login_user(user_obj)
            return redirect(url_for("consent"))
        else:
            return "Invalid credentials. Try again."

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"]
        age = request.form["age"]
        gender = request.form["gender"]
        email = request.form["email"]
        password = request.form["password"]

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO auth.users (name, age, gender, email, password)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
        """, (name, age, gender, email, password))
        conn.commit()
        cur.close()
        conn.close()

        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/consent", methods=["GET", "POST"])
@login_required
def consent():
    if request.method == "POST":
        consent_choice = request.form.get("consent")
        if consent_choice == "yes":
            session["consent_given"] = True
            return redirect(url_for("input_page"))
        else:
            return "Consent not given. You cannot proceed."

    return render_template("consent.html")


@app.route("/input", methods=["GET", "POST"])
@login_required
def input_page():
    if "consent_given" not in session or not session["consent_given"]:
        return redirect(url_for("consent"))

    transcription = None
    if request.method == "POST":
        if "text_input" in request.form:
            transcription = request.form["text_input"]
            # here later we will push into vectorDB

    return render_template("input.html", transcription=transcription)


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)
