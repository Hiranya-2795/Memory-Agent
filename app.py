from flask import Flask, render_template, request, redirect, url_for, session
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
import psycopg2
from dotenv import load_dotenv
import os
import faster_whisper
from sentence_transformers import SentenceTransformer
import json

# ---------------- LOAD ENV ----------------
load_dotenv()

USER = os.getenv("USER")
PASSWORD = os.getenv("PASSWORD")
HOST = os.getenv("HOST")
PORT = os.getenv("PORT")
DBNAME = os.getenv("DBNAME")

# ---------------- FLASK SETUP ----------------
app = Flask(__name__)
app.secret_key = "supersecretkey"

# ---------------- LOGIN SETUP ----------------
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

# ---------------- DATABASE CONNECTION ----------------
def get_db_connection():
    conn = psycopg2.connect(
        user=USER,
        password=PASSWORD,
        host=HOST,
        port=PORT,
        dbname=DBNAME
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
    cur.execute("SELECT id, name FROM users WHERE id = %s", (int(user_id),))
    user = cur.fetchone()
    cur.close()
    conn.close()
    if user:
        return User(id=user[0], username=user[1])
    return None

# ---------------- LOAD MODELS ----------------
whisper_model = faster_whisper.WhisperModel("base")
embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

# ---------------- HELPER ----------------
def chunk_text(text, max_length=500):
    return [text[i:i+max_length] for i in range(0, len(text), max_length)]

# ---------------- ROUTES ----------------
@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT id, name, password FROM users WHERE email = %s", (email,))
        user = cur.fetchone()
        cur.close()
        conn.close()

        if user and user[2] == password:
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
            INSERT INTO users (name, age, gender, email, password)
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
    user_text = None

    if request.method == "POST":
        conn = get_db_connection()
        cur = conn.cursor()

        def save_memory_and_embeddings(memory_text):
            cur.execute(
                "INSERT INTO memories (user_id, memory_text) VALUES (%s, %s) RETURNING id",
                (current_user.id, memory_text)
            )
            memory_id = cur.fetchone()[0]
            conn.commit()

            chunks = chunk_text(memory_text)
            embeddings = embedding_model.encode(chunks)

            for emb in embeddings:
                cur.execute(
                    "INSERT INTO memory_embeddings (memory_id, embedding, model) VALUES (%s, %s, %s)",
                    (memory_id, json.dumps(emb.tolist()), "all-MiniLM-L6-v2")
                )
            conn.commit()

        user_text = request.form.get("text_input", "").strip()
        if user_text:
            save_memory_and_embeddings(user_text)

        audio_file = request.files.get("voice_input")
        if audio_file and audio_file.filename != "":
            upload_dir = os.path.join("uploads")
            os.makedirs(upload_dir, exist_ok=True)

            full_path = os.path.join(upload_dir, audio_file.filename)
            audio_file.save(full_path)

            if os.path.getsize(full_path) > 0:
                try:
                    segments, info = whisper_model.transcribe(full_path)
                    transcription = " ".join([seg.text for seg in segments])
                    save_memory_and_embeddings(transcription)
                except Exception as e:
                    transcription = f"Error during transcription: {e}"
            else:
                transcription = "Uploaded audio file is empty."

        cur.close()
        conn.close()

    return render_template("input.html", transcription=transcription, user_text=user_text)

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))

if __name__ == "__main__":
    app.run(debug=True)
