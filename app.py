from flask import Flask, render_template, redirect, url_for, request, flash, session, jsonify
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_mail import Mail, Message
import sqlite3
import random
import os

from googleapiclient.discovery import build
from google.oauth2 import service_account

# Tambahkan import ini di paling atas app.py
import platform

def parse_device_info(ua_string):
    if not ua_string or ua_string == 'Unknown':
        return "Unknown Device"
    
    # Deteksi Sederhana OS
    os = "Unknown OS"
    if "Windows" in ua_string: os = "Windows"
    elif "Android" in ua_string: os = "Android"
    elif "iPhone" in ua_string or "iPad" in ua_string: os = "iOS"
    elif "Macintosh" in ua_string: os = "MacOS"
    elif "Linux" in ua_string: os = "Linux"
    
    # Deteksi Browser
    browser = "Browser"
    if "Chrome" in ua_string and "Edg" not in ua_string: browser = "Chrome"
    elif "Edge" in ua_string or "Edg" in ua_string: browser = "Edge"
    elif "Firefox" in ua_string: browser = "Firefox"
    elif "Safari" in ua_string and "Chrome" not in ua_string: browser = "Safari"
    
    # Ambil info model di dalam kurung (biasanya ada merk HP di Android)
    model = ""
    try:
        parts = ua_string.split('(')[1].split(')')[0].split(';')
        if "Android" in os:
            # Biasanya model HP Android ada di bagian akhir kurung pertama
            model = f" [{parts[-1].strip()}]"
        elif "Windows" in os:
            model = "" # Windows jarang kasih nama laptop
    except:
        pass
        
    return f"{os}{model} ({browser})"

# Pastikan baris ini ada agar tidak error NameError
app = Flask(__name__)
app.secret_key = '3s_powder_secret_key' # Sesuaikan dengan secret key milikmu

# Setting Google API
SERVICE_ACCOUNT_FILE = 'service_account.json' # GANTI dengan nama file json-mu
SCOPES = ['https://www.googleapis.com/auth/drive']

# ==========================================
# 1. FUNGSI UNTUK MATRIKS (JANGAN DIUBAH)
# ==========================================
def give_google_drive_access(file_id, user_email):
    try:
        creds = service_account.Credentials.from_service_account_file(
            SERVICE_ACCOUNT_FILE, scopes=SCOPES)
        service = build('drive', 'v3', credentials=creds)
        
        # Logika memberi akses editor
        user_permission = {
            'type': 'user',
            'role': 'writer', # 'writer' berarti Editor
            'emailAddress': user_email
        }
        service.permissions().create(
            fileId=file_id,
            body=user_permission,
            fields='id',
        ).execute()
        return True
    except Exception as e:
        print(f"Error Google API Matriks: {e}")
        return False

# ==========================================
# 2. FUNGSI BARU KHUSUS 3S (DENGAN OPSI PERAN)
# ==========================================
def atur_akses_google_3s(id_file, email_user, peran_pilihan):
    try:
        creds = service_account.Credentials.from_service_account_file(
            SERVICE_ACCOUNT_FILE, scopes=SCOPES)
        service = build('drive', 'v3', credentials=creds)
        
        # Bersihkan ID jika ada awalan LS_ (Looker Studio)
        id_bersih = id_file.replace("LS_", "")
        
        # Mapping peran: 'pembaca' -> reader, 'editor' -> writer
        peran_google = 'reader' if peran_pilihan == 'pembaca' else 'writer'
        
        izin_user = {
            'type': 'user',
            'role': peran_google,
            'emailAddress': email_user
        }
        
        service.permissions().create(
            fileId=id_bersih,
            body=izin_user,
            fields='id',
        ).execute()
        
        return True
    except Exception as e:
        print(f"Error Google API 3S: {e}")
        return False

from datetime import datetime

# IMPORT MODUL BARU (Pastikan file google_service.py dan admin_edit_manager.py ada di folder)
from admin_edit_manager import process_grant_logic, process_revoke_logic

app = Flask(__name__)
app.secret_key = '3s_powder_secret_key'

# ---------------------------------------------------------
# KONFIGURASI EMAIL
# ---------------------------------------------------------
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USE_SSL'] = False
app.config['MAIL_USERNAME'] = 'anonymush84@gmail.com'
app.config['MAIL_PASSWORD'] = 'yhmf ohpk kmab zkbn' 
mail = Mail(app)

otp_storage = {}

# ---------------------------------------------------------
# DATABASE SETUP & LOGGING SYSTEM
# ---------------------------------------------------------
def get_db_connection():
    # 1. Tambahkan timeout=30 agar sistem antre (Solusi Locked)
    # 2. Pastikan nama database konsisten (saya pakai 'users.db' sesuai awal)
    conn = sqlite3.connect('users.db', timeout=30) 
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """ Fungsi untuk mengecek kolom & tabel saat aplikasi pertama kali jalan """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Cek kolom di tabel users
        cursor.execute("PRAGMA table_info(users)")
        columns = [info[1] for info in cursor.fetchall()]
        
        # Tambah kolom jika belum ada
        if 'is_multi_device' not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN is_multi_device INTEGER DEFAULT 0")
            print("✅ Kolom is_multi_device ditambahkan.")
            
        if 'device_limit' not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN device_limit INTEGER DEFAULT 1")
            print("✅ Kolom device_limit ditambahkan.")

        # Buat tabel setting jika belum ada
        cursor.execute("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT)")
        cursor.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES ('expiry_date', ?)", 
                       (datetime.now().strftime('%Y-%m-%d'),))
        
        conn.execute('''
            CREATE TABLE IF NOT EXISTS link_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                button_label TEXT NOT NULL,
                sheet_id TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                requested_by TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        conn.commit()
    except Exception as e:
        print(f"❌ Error saat init_db: {e}")
    finally:
        conn.close() # WAJIB ditutup setelah dicek

# Panggil init_db() sekali saja di luar route agar tidak bikin berat database
init_db()

def add_log(email, nama, aktivitas):
    try:
        conn = get_db_connection()
        conn.execute("INSERT INTO logs (email, nama, aktivitas, waktu) VALUES (?, ?, ?, ?)",
                      (email, nama, aktivitas, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Gagal mencatat log: {e}")

def init_db():
    conn = get_db_connection()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS users (
            email TEXT PRIMARY KEY,
            password TEXT NOT NULL,
            nama TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            device_id TEXT
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            nama TEXT NOT NULL,
            aktivitas TEXT NOT NULL,
            waktu DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.execute('''CREATE TABLE IF NOT EXISTS matriks_links 
                    (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                     key_id TEXT, 
                     sheet_id TEXT)''')
    
    conn.execute('''
        CREATE TABLE IF NOT EXISTS request_akses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            nama TEXT NOT NULL,
            requested_key TEXT,
            status TEXT DEFAULT 'pending',
            UNIQUE(email, requested_key)
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS user_edit_permissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            sheet_key TEXT NOT NULL,
            UNIQUE(email, sheet_key)
        )
    ''')

    # TABEL TAHUN UNTUK MATRIKS (Dashboard Hijau)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS daftar_tahun (
            tahun INTEGER PRIMARY KEY
        )
    ''')
    
    # TABEL TAHUN UNTUK PROJECT 3S (Dashboard Biru) - FITUR BARU
    conn.execute('''
        CREATE TABLE IF NOT EXISTS daftar_tahun_3s (
            tahun INTEGER PRIMARY KEY
        )
    ''')

    # --- TABEL BARU: CUSTOM TOMBOL DASHBOARD ---
    # --- TABEL BARU: CUSTOM TOMBOL DASHBOARD ---
    conn.execute('''
        CREATE TABLE IF NOT EXISTS dashboard_buttons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            module_name TEXT NOT NULL,
            button_label TEXT NOT NULL,
            sheet_id TEXT NOT NULL,
            tahun TEXT
        )
    ''')

    # Tambahkan baris ini tepat di bawahnya untuk "memaksa" kolom tahun masuk jika tabel sudah ada
    try:
        conn.execute("ALTER TABLE dashboard_buttons ADD COLUMN tahun TEXT")
    except:
        pass

    ### FITUR BARU: TABEL UNTUK MENYIMPAN NAMA & KOLOM DINAMIS DI MODULE ###
    conn.execute('''
        CREATE TABLE IF NOT EXISTS module_custom_inputs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            module_name TEXT NOT NULL,
            tahun TEXT NOT NULL,
            tipe TEXT NOT NULL, 
            label TEXT NOT NULL
        )
    ''')

    conn.execute('''
    CREATE TABLE IF NOT EXISTS user_access (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL,
        sheet_key TEXT NOT NULL,
        tahun TEXT NOT NULL
    )
''')
    
    cursor = conn.execute("PRAGMA table_info(users)")
    cols_users = [c[1] for c in cursor.fetchall()]
    if 'device_id' not in cols_users:
        conn.execute("ALTER TABLE users ADD COLUMN device_id TEXT")

    conn.execute("INSERT OR REPLACE INTO users (email, password, nama, status) VALUES (?, ?, ?, ?)", 
                  ('anonymush84@gmail.com', 'admin123', 'Admin QC', 'active'))
    conn.commit()
    conn.close()

init_db()

# ---------------------------------------------------------
# KONFIGURASI LOGIN
# ---------------------------------------------------------
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

class User(UserMixin):
    def __init__(self, id, nama, email):
        self.id = id
        self.nama = nama
        self.email = email

@login_manager.user_loader
def load_user(user_id):
    conn = get_db_connection()
    user_data = conn.execute("SELECT * FROM users WHERE email = ?", (user_id,)).fetchone()
    conn.close()
    if user_data:
        return User(user_data['email'], user_data['nama'], user_data['email'])
    return None

from datetime import datetime

@app.context_processor
def inject_expiry_reminder():
    show_popup = False
    days_left = 0
    target_date_str = ""
    
    try:
        conn = get_db_connection()
        res = conn.execute("SELECT value FROM app_settings WHERE key = 'expiry_date'").fetchone()
        conn.close()
        
        if res:
            target_date_str = res['value']
            expiry_date = datetime.strptime(target_date_str, '%Y-%m-%d')
            today = datetime.now()
            # Hitung selisih hari
            delta = (expiry_date - today).days + 1
            days_left = delta
            
            # MUNCIULKAN POP-UP jika sisa 3 hari atau kurang
            if delta <= 3:
                show_popup = True
    except:
        pass
            
    return dict(show_expiry_popup=show_popup, expiry_days_left=days_left, current_expiry_date=target_date_str)

@app.route("/update-maintenance", methods=['POST'])
@login_required
def update_maintenance():
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    
    new_date = request.form.get('new_expiry_date')
    if new_date:
        conn = get_db_connection()
        conn.execute("UPDATE app_settings SET value = ? WHERE key = 'expiry_date'", (new_date,))
        conn.commit()
        conn.close()
        flash(f"Masa aktif aplikasi diperbarui!")
    
    return redirect(request.referrer or url_for('user_list'))

# ---------------------------------------------------------
# ROUTES AUTHENTICATION
# ---------------------------------------------------------

@app.route("/")
@app.route("/gate")
def gate(): 
    return render_template("gate.html")

@app.route("/login", methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        raw_ua = request.headers.get('User-Agent', 'Unknown')
        current_device = parse_device_info(raw_ua)
        
        conn = get_db_connection()
        user_db = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        
        if user_db and user_db['password'] == password:
            if user_db['status'] == 'active':
                
                # 1. SPECIAL CASE: Admin Utama (Bebas Device)
                if email == 'anonymush84@gmail.com':
                    user_obj = User(user_db['email'], user_db['nama'], user_db['email'])
                    login_user(user_obj)
                    add_log(email, user_db['nama'], "ADMIN LOGIN (Multi-Device)")
                    conn.close()
                    return redirect(url_for('pilih_powder'))
                
                # 2. LOGIC PEMBATASAN DEVICE
                # Ambil daftar device yang sudah terdaftar (pecah string koma jadi list)
                registered_devices = user_db['device_id'].split(',') if user_db['device_id'] else []
                
                # Bersihkan spasi atau string kosong jika ada
                registered_devices = [d.strip() for d in registered_devices if d.strip()]

                # Jika device sekarang BELUM ada di daftar yang terdaftar
                if current_device not in registered_devices:
                    # Cek apakah masih ada slot berdasarkan device_limit
                    if len(registered_devices) < user_db['device_limit']:
                        registered_devices.append(current_device)
                        new_device_str = ",".join(registered_devices)
                        conn.execute("UPDATE users SET device_id = ? WHERE email = ?", (new_device_str, email))
                        conn.commit()
                        add_log(email, user_db['nama'], f"NEW DEVICE LINKED: {len(registered_devices)}/{user_db['device_limit']}")
                    else:
                        conn.close()
                        add_log(email, user_db['nama'], f"REJECTED: Device Limit Exceeded ({user_db['device_limit']})")
                        flash(f"AKSES DITOLAK: Batas maksimal {user_db['device_limit']} perangkat tercapai!")
                        return redirect(url_for('login'))

                # 3. LANJUTKAN PROSES LOGIN (Jika device cocok atau slot tersedia)
                user_obj = User(user_db['email'], user_db['nama'], user_db['email'])
                login_user(user_obj)
                add_log(user_db['email'], user_db['nama'], "LOGIN SUCCESS")
                conn.close()
                return redirect(url_for('pilih_powder')) 

            else:
                conn.close()
                flash('Akun belum di-approve Admin!')
        else:
            if user_db: conn.close()
            flash('Email atau Password salah!')
            
    return render_template("login.html")

@app.route("/register", methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        nama = request.form.get('nama')
        email = request.form.get('email')
        password = request.form.get('password')
        conn = get_db_connection()
        try:
            conn.execute("INSERT INTO users (email, password, nama, status) VALUES (?, ?, ?, ?)", 
                          (email, password, nama, 'pending'))
            conn.commit()
            add_log(email, nama, "NEW REGISTRATION")
            flash('Registrasi Berhasil! Tunggu persetujuan Admin.')
            return redirect(url_for('login'))
        except:
            flash('Email sudah terdaftar!')
        finally:
            conn.close()
    return render_template("register.html")

@app.route("/logout")
@login_required
def logout():
    add_log(current_user.email, current_user.nama, "LOGOUT")
    logout_user()
    return redirect(url_for('gate'))

# ---------------------------------------------------------
# FITUR ADMIN (APPROVAL & DATABASE MANAGER)
# ---------------------------------------------------------

@app.route("/admin-approval")
@login_required
def admin_approval():
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak!", 403
    conn = get_db_connection()
    
    # --- FITUR LAMA (JANGAN DIHAPUS) ---
    pending_users = conn.execute("SELECT * FROM users WHERE status = 'pending'").fetchall()
    total_active = conn.execute("SELECT COUNT(*) FROM users WHERE status = 'active'").fetchone()[0]
    total_pending = len(pending_users)
    total_logs = conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0]
    tahun_list = conn.execute("SELECT * FROM daftar_tahun_3s ORDER BY tahun DESC").fetchall()
    tahun_list_matriks = conn.execute("SELECT * FROM daftar_tahun ORDER BY tahun DESC").fetchall()

    # --- FITUR BARU: MINTA LINK (PASTIKAN NAMA TABEL link_requests) ---
    req_pending = conn.execute("SELECT * FROM link_requests WHERE status = 'pending'").fetchall()
    req_approved = conn.execute("SELECT * FROM link_requests WHERE status = 'approved'").fetchall()
    
    conn.close()
    
    # Kembalikan semua data ke template
    return render_template("admin_approval.html", 
                           pending_users=pending_users, 
                           req_pending=req_pending,  # Ini untuk tabel atas
                           req_approved=req_approved, # Ini untuk tabel bawah
                           total_active=total_active, 
                           total_pending=total_pending, 
                           total_logs=total_logs,
                           tahun_list=tahun_list,
                           tahun_list_matriks=tahun_list_matriks)

# ==========================================
# MANAJEMEN TAHUN - PROJECT 3S
# ==========================================

@app.route("/tambah-tahun", methods=['POST'])
@login_required
def tambah_tahun():
    if current_user.email != 'anonymush84@gmail.com': 
        return "Akses Ditolak", 403
        
    tahun = request.form.get('tahun')
    if tahun:
        conn = get_db_connection()
        # INSERT OR IGNORE agar tidak error jika tahun sudah ada
        conn.execute("INSERT OR IGNORE INTO daftar_tahun_3s (tahun) VALUES (?)", (tahun,))
        conn.commit()
        conn.close()
        flash(f"Tahun {tahun} berhasil ditambahkan ke Project 3S!", "success")
    return redirect(url_for('admin_approval'))

@app.route("/hapus-tahun/<int:tahun>")
@login_required
def hapus_tahun(tahun):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    conn = get_db_connection()
    try:
        conn.execute("DELETE FROM daftar_tahun_3s WHERE tahun = ?", (tahun,))
        conn.execute("DELETE FROM dashboard_buttons WHERE tahun = ?", (str(tahun),))
        conn.commit()
        flash(f"Tahun {tahun} & link 3S dibersihkan!", "warning")
    except sqlite3.OperationalError:
        flash("Gagal: Database sedang sibuk, coba lagi sebentar.", "danger")
    finally:
        conn.close()
    return redirect(url_for('admin_approval'))


# ==========================================
# MANAJEMEN TAHUN - MATRIKS
# ==========================================

@app.route("/tambah-tahun-matriks", methods=['POST'])
@login_required
def tambah_tahun_matriks():
    if current_user.email != 'anonymush84@gmail.com': 
        return "Akses Ditolak", 403
        
    tahun = request.form.get('tahun')
    if tahun:
        conn = get_db_connection()
        # INSERT OR IGNORE untuk tabel daftar_tahun (Matriks)
        conn.execute("INSERT OR IGNORE INTO daftar_tahun (tahun) VALUES (?)", (tahun,))
        conn.commit()
        conn.close()
        flash(f"Tahun {tahun} berhasil ditambahkan ke Matriks!", "success")
    return redirect(url_for('admin_approval'))

@app.route("/hapus-tahun-matriks/<int:tahun>")
@login_required
def hapus_tahun_matriks(tahun):
    if current_user.email != 'anonymush84@gmail.com': 
        return "Akses Ditolak", 403
        
    conn = get_db_connection()
    try:
        # 1. Hapus dari tabel utama daftar tahun
        conn.execute("DELETE FROM daftar_tahun WHERE tahun = ?", (tahun,))
        
        # 2. CARI OTOMATIS TABEL YANG PUNYA DATA TAHUN INI
        # Ambil semua nama tabel di database
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        
        for t in tables:
            t_name = t['name']
            # Abaikan tabel sistem atau tabel user
            if t_name in ['users', 'daftar_tahun', 'daftar_tahun_3s', 'app_settings', 'sqlite_sequence']:
                continue
                
            try:
                # Cek apakah tabel ini punya kolom 'tahun'
                cursor = conn.execute(f"PRAGMA table_info({t_name})")
                columns = [info[1] for info in cursor.fetchall()]
                
                if 'tahun' in columns:
                    # Hapus data di tabel ini yang tahunnya cocok (baik integer maupun string)
                    conn.execute(f"DELETE FROM {t_name} WHERE tahun = ? OR tahun = ?", (tahun, str(tahun)))
                    print(f"✅ Data di tabel {t_name} berhasil dibersihkan.")
            except:
                continue
        
        conn.commit()
        flash(f"Tahun {tahun} dan semua data terkait di semua tabel berhasil dibersihkan!", "warning")
        
    except Exception as e:
        conn.rollback()
        flash(f"Gagal menghapus: {e}", "danger")
    finally:
        conn.close()
        
    return redirect(url_for('admin_approval'))

# --- FUNGSI BARU KHUSUS APPROVAL LINK (DATABASE LOKAL) ---

@app.route("/approve-link-request/<email>/<requested_key>")
@login_required
def approve_link_request(email, requested_key):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    
    conn = get_db_connection()
    # Update status jadi approved
    conn.execute("UPDATE link_requests SET status = 'approved' WHERE email = ? AND requested_key = ?", 
                 (email, requested_key))
    conn.commit()
    conn.close()
    
    flash(f"Akses link {requested_key} untuk {email} AKTIF!", "success")
    return redirect(url_for('admin_approval'))

@app.route("/revoke-link-request/<email>/<requested_key>")
@login_required
def revoke_link_request(email, requested_key):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    
    conn = get_db_connection()
    # Balikin ke pending supaya link tersembunyi lagi
    conn.execute("UPDATE link_requests SET status = 'pending' WHERE email = ? AND requested_key = ?", 
                 (email, requested_key))
    conn.commit()
    conn.close()
    
    flash(f"Akses link untuk {email} telah DIKUNCI.", "warning")
    return redirect(url_for('admin_approval'))

@app.route("/request-access/<requested_key>")
@login_required
def request_link_access(requested_key):
    conn = get_db_connection()
    cek = conn.execute("SELECT * FROM link_requests WHERE email = ? AND requested_key = ?", 
                       (current_user.email, requested_key)).fetchone()
    
    if not cek:
        conn.execute("INSERT INTO link_requests (nama, email, requested_key, status) VALUES (?, ?, ?, 'pending')",
                     (current_user.nama, current_user.email, requested_key))
        conn.commit()
        # PESAN POP-UP DISINI
        flash("Link asli sedang diminta persetujuan oleh admin", "success")
    else:
        flash("Permintaan sudah ada dalam antrean.", "warning")
        
    conn.close()
    return redirect(request.referrer)

# --- ADMIN DELETE RECORD ---
@app.route("/delete-akses-link/<email>/<requested_key>")
@login_required
def delete_akses_link(email, requested_key):
    conn = get_db_connection()
    conn.execute("DELETE FROM link_requests WHERE email = ? AND requested_key = ?", (email, requested_key))
    conn.commit()
    conn.close()
    
    flash("Riwayat request berhasil dihapus.", "danger")
    return redirect(url_for('admin_approval'))

# --- TAMPILAN HALAMAN AKSES EDIT MATRIKS ---
@app.route("/admin/manage-edit-access")
@login_required
def admin_edit_access():
    # Proteksi admin
    if current_user.email != 'anonymush84@gmail.com': 
        return "Akses Ditolak", 403
    
    conn = get_db_connection()

    # --- PAKSA TAMBAH KOLOM ROLE ---
    try:
        conn.execute("ALTER TABLE user_edit_permissions ADD COLUMN role TEXT DEFAULT 'reader'")
        conn.commit()
        print("Kolom role berhasil ditambahkan!")
    except:
        # Jika kolom sudah ada, abaikan saja (biar tidak error)
        pass
    # ------------------------------
    
    # 1. Pastikan Tabel User Permissions Lengkap (Termasuk ROLE)
    conn.execute('''CREATE TABLE IF NOT EXISTS user_edit_permissions 
                    (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                     email TEXT, 
                     sheet_key TEXT,
                     role TEXT DEFAULT 'reader')''')
    
    # 2. Pastikan Tabel Link Requests Ada (Mencegah error 'no such table')
    conn.execute('''CREATE TABLE IF NOT EXISTS link_requests
                    (id INTEGER PRIMARY KEY AUTOINCREMENT,
                     button_label TEXT,
                     sheet_id TEXT,
                     status TEXT DEFAULT 'pending',
                     requested_by TEXT,
                     timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)''')
    
    conn.commit()

    # Ambil Data Dasar
    users = conn.execute("SELECT nama, email FROM users").fetchall()
    links = conn.execute("SELECT * FROM matriks_links ORDER BY key_id DESC").fetchall()
    
    # 3. Query JOIN untuk mendapatkan detail akses user
    akses_raw = conn.execute('''
        SELECT p.email, p.sheet_key, p.role, l.key_id 
        FROM user_edit_permissions p
        LEFT JOIN matriks_links l ON p.sheet_key = l.sheet_id
    ''').fetchall()
    
    # Mapping data agar mudah dibaca di template
    access_data = {}
    for a in akses_raw:
        email = a['email']
        if email not in access_data:
            access_data[email] = []
        
        access_data[email].append({
            'sheet_id': a['sheet_key'],
            'role': a['role'] if a['role'] else 'reader',
            'label': a['key_id'] if a['key_id'] else (a['sheet_key'][:15] if a['sheet_key'] else "N/A")
        })
    
    conn.close()
    
    return render_template("admin_edit_access.html", 
                           users=users, 
                           links=links, 
                           access_data=access_data)

# --- PROSES TOMBOL "AKTIFKAN AKSES" ---
@app.route("/process-grant-access", methods=['POST'])
@login_required
def process_grant_access():
    from admin_edit_manager import process_grant_logic 
    
    email = request.form.get('email')
    peran = request.form.get('peran')
    # Gunakan getlist karena sekarang user kirim banyak checkbox
    list_sheet_id = request.form.getlist('sheet_keys') 

    if not list_sheet_id:
        flash("Pilih minimal satu database!", "warning")
        return redirect(url_for('admin_edit_access'))
    
    conn = get_db_connection()
    success_count = 0
    
    # Looping untuk memberikan akses satu per satu secara otomatis
    for s_id in list_sheet_id:
        success, message = process_grant_logic(conn, email, s_id, peran)
        if success:
            success_count += 1
    
    conn.close()
    
    flash(f"Berhasil mengaktifkan {success_count} akses untuk {email}!", "success")
    return redirect(url_for('admin_edit_access'))

# --- PROSES TOMBOL "CABUT AKSES" ---
@app.route("/revoke-access/<email>/<path:sheet_id>")
@login_required
def revoke_akses_link(email, sheet_id):
    from admin_edit_manager import process_revoke_logic
    conn = get_db_connection()
    success, message = process_revoke_logic(conn, email, sheet_id)
    conn.close()
    
    flash(message, "info")
    return redirect(url_for('admin_edit_access'))

import re
from datetime import datetime

# --- PERBAIKAN: Fungsi Manage Links (Sudah Disesuaikan) ---
@app.route("/manage-links", methods=['GET', 'POST'])
@login_required
def manage_links():
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    
    conn = get_db_connection()

    # PROSES SIMPAN LINK (POST)
    if request.method == 'POST':
        tahun = request.form.get('tahun')
        kategori = request.form.get('kategori', '').replace(' ', '_').upper()
        bulan = request.form.get('bulan', '').upper()
        sheet_id = request.form.get('sheet_id', '').strip()
        key_id = f"{tahun}_{kategori}_{bulan}"

        if sheet_id:
            conn.execute("INSERT OR REPLACE INTO matriks_links (key_id, sheet_id) VALUES (?, ?)", 
                         (key_id, sheet_id))
            conn.commit()
            flash(f'Link {key_id} Berhasil Disimpan!', 'success')
        return redirect(url_for('manage_links'))

    # --- AMBIL TAHUN DARI TABEL 'daftar_tahun' (BIAR SINKRON!) ---
    links = conn.execute("SELECT * FROM matriks_links ORDER BY key_id DESC").fetchall()
    
    try:
        # Kita tembak ke tabel 'daftar_tahun' sesuai fungsi asli kamu
        res_tahun = conn.execute("SELECT tahun FROM daftar_tahun ORDER BY tahun DESC").fetchall()
        tahun_list = [row['tahun'] for row in res_tahun]
    except Exception as e:
        print(f"Error baca daftar_tahun: {e}")
        tahun_list = [2025, 2026] # Fallback jika tabel belum ada

    kategori_list = ['QCFG J1', 'QCFG BUMIL', 'QC BULK', 'ST BR']
    bulan_list = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']
    
    conn.close()
    return render_template("manage_links.html", 
                           links=links, 
                           tahun_list=tahun_list, 
                           kategori_list=kategori_list, 
                           bulan_list=bulan_list)

# --- FUNGSI HAPUS LINK ---
@app.route("/delete-link/<path:key_id>")
@login_required
def delete_link(key_id):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    conn = get_db_connection()
    conn.execute("DELETE FROM matriks_links WHERE key_id = ?", (key_id,))
    conn.commit()
    conn.close()
    flash('Data Link Dihapus', 'info')
    return redirect(url_for('manage_links'))

# --- ROUTE MANAGE DASHBOARD (PUSAT KONTROL ADMIN) ---
@app.route("/manage-dashboard/<module_name>/<tahun>", methods=['GET', 'POST'])
@login_required
def manage_dashboard(module_name, tahun):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    conn = get_db_connection()
    
    # PERBAIKAN: Tambahkan WHERE tahun = ? agar data tidak bercampur
    buttons = conn.execute(
        "SELECT * FROM dashboard_buttons WHERE tahun = ? ORDER BY module_name ASC", 
        (tahun,)
    ).fetchall()
    
    conn.close()
    return render_template("manage_dashboard.html", 
                           buttons=buttons, 
                           module_name=module_name, 
                           tahun=tahun)

@app.route("/approve-user/<email>")
@login_required
def approve_user(email):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    conn = get_db_connection()
    conn.execute("UPDATE users SET status = 'active' WHERE email = ?", (email,))
    conn.commit()
    conn.close()
    flash(f'User {email} berhasil di-approve!')
    return redirect(url_for('admin_approval'))

@app.route("/reject-user/<email>")
@login_required
def reject_user(email):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    conn = get_db_connection()
    conn.execute("DELETE FROM users WHERE email = ?", (email,))
    conn.commit()
    conn.close()
    flash(f'User {email} telah ditolak.')
    return redirect(url_for('admin_approval'))

@app.route("/user-list")
@login_required
def user_list():
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak!", 403
    conn = get_db_connection()
    all_users = conn.execute("SELECT * FROM users").fetchall()
    conn.close()
    return render_template("user_list.html", users=all_users)

@app.route("/delete-active-user/<email>")
@login_required
def delete_active_user(email):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    conn = get_db_connection()
    conn.execute("DELETE FROM users WHERE email = ?", (email,))
    conn.commit()
    conn.close()
    add_log(current_user.email, current_user.nama, f"DELETE USER: {email}")
    flash(f'User {email} telah dihapus.')
    return redirect(url_for('user_list'))

@app.route("/reset-device/<email>")
@login_required
def reset_device(email):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    conn = get_db_connection()
    conn.execute("UPDATE users SET device_id = NULL WHERE email = ?", (email,))
    conn.commit()
    conn.close()
    add_log(current_user.email, current_user.nama, f"RESET DEVICE: {email}")
    flash(f'Perangkat untuk {email} berhasil di-reset!')
    return redirect(url_for('user_list'))

@app.route("/toggle-multi-device/<email>")
@login_required
def toggle_multi_device(email):
    # Pastikan cuma admin utama yang bisa
    if current_user.email != 'anonymush84@gmail.com': 
        return "Akses Ditolak", 403
    
    conn = get_db_connection()
    # Kita ambil kolom is_multi_device secara spesifik
    user = conn.execute("SELECT is_multi_device FROM users WHERE email = ?", (email,)).fetchone()
    
    if user:
        # Toggle: kalau 1 jadi 0, kalau 0 jadi 1
        new_status = 1 if user['is_multi_device'] == 0 else 0
        
        conn.execute("UPDATE users SET is_multi_device = ? WHERE email = ?", (new_status, email))
        conn.commit()
        
        mode = "Multi-Device" if new_status == 1 else "Single-Device"
        flash(f'User {email} sekarang dalam mode {mode}')
    
    conn.close()
    return redirect(url_for('user_list'))

@app.route("/set-device-limit/<email>", methods=['POST'])
@login_required
def set_device_limit(email):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    
    new_limit = request.form.get('limit', 1)
    conn = get_db_connection()
    conn.execute("UPDATE users SET device_limit = ? WHERE email = ?", (new_limit, email))
    conn.commit()
    conn.close()
    
    flash(f"Limit perangkat untuk {email} diubah menjadi {new_limit}")
    return redirect(url_for('user_list'))

@app.route("/activity-logs")
@login_required
def activity_logs():
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    conn = get_db_connection()
    logs_data = conn.execute("SELECT * FROM logs ORDER BY waktu DESC").fetchall()
    conn.close()
    return render_template("activity_logs.html", logs=logs_data)

# ---------------------------------------------------------
# SECURE DEEP LINK (REDIRECT KE APLIKASI SPREADSHEET)
# ---------------------------------------------------------
@app.route("/open-app/<sheet_id>")
@login_required
def open_in_app(sheet_id):
    app_link = f"googlesheets://docs.google.com/spreadsheets/d/{sheet_id}/edit"
    return f"""
    <html>
        <head><title>Opening...</title></head>
        <body style="background:#020d08; color:#6dffb2; display:flex; justify-content:center; align-items:center; height:100vh; font-family:sans-serif;">
            <div style="text-align:center;">
                <h3>Sedang mengalihkan ke Aplikasi...</h3>
                <script>
                    window.location.href = "{app_link}";
                    setTimeout(function() {{
                        window.location.href = "/view-editor/{sheet_id}";
                    }}, 2500);
                </script>
            </div>
        </body>
    </html>
    """

# ---------------------------------------------------------
# DASHBOARD & MODUL
# ---------------------------------------------------------

@app.route("/gateway/<kategori>/<bulan>")
@login_required
def gateway_link(kategori, bulan):
    conn = get_db_connection()
    search_term = f"%{kategori}%{bulan}%".upper()
    row_link = conn.execute("SELECT key_id FROM matriks_links WHERE key_id LIKE ?", (search_term,)).fetchone()
    if not row_link:
        conn.close()
        flash("Link untuk periode ini belum tersedia.", "warning")
        return redirect(request.referrer)
    key = row_link['key_id']
    row_akses = conn.execute("SELECT status FROM request_akses WHERE email = ? AND requested_key = ?", 
                              (current_user.email, key)).fetchone()
    conn.close()
    status_akses = row_akses['status'] if row_akses else None
    return render_template("gateway.html", kategori=kategori, bulan=bulan, key=key, status_akses=status_akses)

@app.route("/pilih-powder")
@login_required
def pilih_powder():
    conn = get_db_connection()
    conn.row_factory = sqlite3.Row 
    cursor = conn.cursor()

    # 1. Ambil list User tetap sama
    cursor.execute("SELECT nama, email FROM users ORDER BY nama ASC")
    all_users = cursor.fetchall()

    # 2. SEKARANG KITA AMBIL SEMUA DASHBOARD DARI SEMUA TAHUN
    # Hapus bagian 'WHERE tahun = ?' agar 2025, 2026, dan 2027 keluar semua
    cursor.execute("SELECT * FROM dashboard_buttons ORDER BY tahun DESC, module_name ASC")
    dashboards_3s = cursor.fetchall()

    conn.close()

    # Kita tidak perlu lagi kirim satu 'tahun' spesifik karena sudah ada di dalam list buttons
    return render_template("before-index.html", 
                           users=all_users, 
                           buttons=dashboards_3s)

@app.route("/proses_akses_3s", methods=['POST'])
@login_required
def proses_akses_3s():
    # Keamanan admin
    if current_user.email != 'anonymush84@gmail.com':
        flash("Akses ditolak!", "danger")
        return redirect(url_for('pilih_powder'))

    # 1. Ambil data dari form
    email_tujuan = request.form.get('email_user')
    list_s_id = request.form.getlist('id_terpilih') 
    peran = request.form.get('peran') 

    # Label untuk Flash Message
    peran_label = "VIEWER (Read Only)" if peran == 'reader' else "EDITOR (Full Access)"

    # 2. QC Validasi Input
    if not email_tujuan:
        flash("Pilih User terlebih dahulu!", "warning")
        return redirect(request.referrer)

    if not list_s_id:
        flash("Pilih minimal satu dashboard 3S!", "warning")
        return redirect(request.referrer)
    
    if not peran:
        flash("Tentukan level akses (Viewer/Editor)!", "warning")
        return redirect(request.referrer)

    from admin_edit_manager import process_grant_logic
    conn = get_db_connection()
    
    # 3. PROSES SEMUA LINK YANG DICENTANG (Looping)
    success_count = 0
    fail_count = 0
    
    for s_id in list_s_id:
        sukses, pesan = process_grant_logic(conn, email_tujuan, s_id, peran)
        if sukses:
            success_count += 1
        else:
            print(f"Gagal memproses {s_id}: {pesan}")
            fail_count += 1

    conn.close()

    # 4. Pesan Ringkasan
    if success_count > 0:
        flash(f"BERHASIL: {success_count} akses {peran_label} aktif untuk {email_tujuan}.", "success")
    
    if fail_count > 0:
        flash(f"GAGAL: {fail_count} item tidak dapat diproses.", "danger")

    return redirect(request.referrer)

@app.route("/admin_monitor_akses")
@login_required
def admin_monitor_akses():
    if current_user.email != 'anonymush84@gmail.com':
        return redirect(url_for('pilih_powder'))

    conn = get_db_connection()
    conn.row_factory = sqlite3.Row # Tambahkan ini agar aman saat panggil key
    
    # 1. Ambil data izin
    akses_raw = conn.execute("SELECT email, sheet_key, role FROM user_edit_permissions").fetchall()
    
    # 2. CARI TABEL OTOMATIS
    master_buttons = []
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    
    for t in tables:
        t_name = t['name']
        try:
            # TAMBAHKAN KOLOM 'tahun' di SELECT ini
            data = conn.execute(f"SELECT sheet_id, button_label, module_name, tahun FROM {t_name}").fetchall()
            if data:
                # Kita kumpulkan semua, jangan di-break biar kalau ada beda tabel ketarik semua
                master_buttons.extend(data) 
        except:
            continue

    conn.close()

    # 3. Gabungkan data (Tambahkan 'tahun' ke dalam map)
    button_map = {
        b['sheet_id']: {
            'label': b['button_label'], 
            'module': b['module_name'],
            'tahun': b['tahun'] # <--- Ambil tahunnya
        } for b in master_buttons
    }
    
    akses_list = []
    for a in akses_raw:
        s_id = a['sheet_key']
        # Default jika tidak ditemukan di master_buttons
        info = button_map.get(s_id, {'label': None, 'module': None, 'tahun': None})
        
        akses_list.append({
            'email': a['email'],
            'sheet_key': s_id,
            'role': a['role'],
            'button_label': info['label'],
            'module_name': info['module'],
            'tahun': info['tahun'] # <--- Masukkan ke list akhir
        })

    return render_template("admin_monitor.html", akses_list=akses_list)

@app.route("/proses_revoke_3s", methods=['POST'])
@login_required
def proses_revoke_3s():
    if current_user.email != 'anonymush84@gmail.com':
        return redirect(url_for('pilih_powder'))

    email_target = request.form.get('email')
    sheet_id = request.form.get('sheet_id')

    from admin_edit_manager import process_revoke_logic
    conn = get_db_connection()
    
    # Memanggil logika hapus (Google API + DB Delete)
    sukses, pesan = process_revoke_logic(conn, email_target, sheet_id)
    conn.close()

    if sukses:
        flash(f"Akses {email_target} berhasil dicabut!", "success")
    else:
        flash(f"Gagal mencabut akses: {pesan}", "danger")

    return redirect(url_for('admin_monitor_akses'))

@app.route("/submit-request-dropdown", methods=['POST'])
@login_required
def submit_request_dropdown():
    requested_key = request.form.get('requested_key')
    if not requested_key:
        flash("Silakan pilih link terlebih dahulu!", "warning")
        return redirect(request.referrer)
    conn = get_db_connection()
    try:
        conn.execute("INSERT OR IGNORE INTO request_akses (email, nama, requested_key, status) VALUES (?, ?, ?, 'pending')", 
                      (current_user.email, current_user.nama, requested_key))
        conn.commit()
        add_log(current_user.email, current_user.nama, f"MINTA AKSES: {requested_key}")
        flash(f"Permintaan akses untuk {requested_key.upper()} terkirim!", "success")
    except Exception as e:
        flash(f"Gagal: {e}", "danger")
    finally:
        conn.close()
    return redirect(request.referrer)

@app.route("/before-module/<module_name>")
@login_required
def before_module_page(module_name):
    conn = get_db_connection()
    tahun_data = conn.execute("SELECT * FROM daftar_tahun_3s ORDER BY tahun ASC").fetchall()
    conn.close()
    return render_template("before-module.html", module_name=module_name, tahun_list=tahun_data)

@app.route("/module/<module_name>/<tahun>")
@login_required
def module_page(module_name, tahun):
    conn = get_db_connection()
    # Ambil tombol/kartu menu
    buttons = conn.execute(
    "SELECT * FROM dashboard_buttons WHERE module_name = ? AND tahun = ?", 
    (module_name, tahun)
).fetchall()
    
    # Ambil data personel & kolom
    custom_names = conn.execute("SELECT * FROM module_custom_inputs WHERE module_name = ? AND tahun = ? AND tipe = 'nama'", 
                                (module_name, tahun)).fetchall()
    custom_columns = conn.execute("SELECT * FROM module_custom_inputs WHERE module_name = ? AND tahun = ? AND tipe = 'kolom'", 
                                  (module_name, tahun)).fetchall()
    
    conn.close()
    
    # Cek apakah yang login adalah admin
    is_admin = (current_user.email == 'anonymush84@gmail.com')
    
    return render_template("module.html", 
                           module_name=module_name, 
                           tahun=tahun, 
                           buttons=buttons,
                           custom_names=custom_names,
                           custom_columns=custom_columns,
                           is_admin=is_admin)

# --- 1. TAMBAH DATA MASSAL ---
@app.route("/add-module-input", methods=['POST'])
@login_required
def add_module_input():
    if current_user.email != 'anonymush84@gmail.com':
        return "Akses Ditolak", 403
    
    label = request.form.get('label')
    tahun = request.form.get('tahun')
    tipe_link = request.form.get('tipe_link') # Ambil dari radio button (spreadsheet/looker)
    selected_modules = request.form.getlist('module_names')
    
    conn = get_db_connection()
    try:
        for module_name in selected_modules:
            raw_id = request.form.get(f'id_{module_name}')
            
            # LOGIC: Jika Looker, tambahkan prefix LS_ di depan ID agar tersembunyi & teridentifikasi
            if tipe_link == 'looker':
                sheet_id = f"LS_{raw_id}"
            else:
                sheet_id = raw_id
            
            # Cek duplikat header kolom per tahun
            existing_col = conn.execute(
                "SELECT id FROM module_custom_inputs WHERE module_name = ? AND label = ? AND tahun = ?",
                (module_name, label, tahun)
            ).fetchone()
            
            if not existing_col:
                conn.execute(
                    "INSERT INTO module_custom_inputs (module_name, label, tahun, tipe) VALUES (?, ?, ?, ?)",
                    (module_name, label, tahun, 'text')
                )

            # Cek duplikat tombol dashboard per tahun
            existing_btn = conn.execute(
                "SELECT id FROM dashboard_buttons WHERE module_name = ? AND button_label = ? AND tahun = ?",
                (module_name, label, tahun)
            ).fetchone()
            
            if not existing_btn:
                conn.execute(
                    "INSERT INTO dashboard_buttons (module_name, button_label, sheet_id, tahun) VALUES (?, ?, ?, ?)",
                    (module_name, label, sheet_id, tahun)
                )
        conn.commit()
        flash(f"Berhasil menambahkan '{label}' ({tipe_link.upper()}) ke tahun {tahun}", "success")
    except Exception as e:
        conn.rollback()
        flash(f"Error: {str(e)}", "danger")
    finally:
        conn.close()
    return redirect(request.referrer)

# --- 2. EDIT TOMBOL (Handle Bocor Antar Tahun) ---
@app.route("/edit-button/<int:id>", methods=['POST'])
@login_required
def edit_button(id):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    
    new_label = request.form.get('button_label')
    new_sheet = request.form.get('sheet_id') # Ini akan menyimpan ID yang diedit (termasuk LS_ jika ada)
    tahun_aktif = request.form.get('tahun')

    conn = get_db_connection()
    conn.execute("""
        UPDATE dashboard_buttons 
        SET button_label = ?, sheet_id = ? 
        WHERE id = ? AND tahun = ?
    """, (new_label, new_sheet, id, tahun_aktif))
    conn.commit()
    conn.close()
    flash(f"Update Berhasil untuk tahun {tahun_aktif}", "success")
    return redirect(request.referrer)

# --- 3. HAPUS TOMBOL (Handle Bocor Antar Tahun) ---
@app.route("/delete-button/<int:id>")
@login_required
def delete_button(id):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    
    tahun = request.args.get('tahun') 
    
    conn = get_db_connection()
    target = conn.execute("SELECT button_label, module_name FROM dashboard_buttons WHERE id = ? AND tahun = ?", (id, tahun)).fetchone()
    
    if target:
        conn.execute("DELETE FROM dashboard_buttons WHERE id = ? AND tahun = ?", (id, tahun))
        conn.execute("DELETE FROM module_custom_inputs WHERE label = ? AND module_name = ? AND tahun = ?", 
                     (target['button_label'], target['module_name'], tahun))
        conn.commit()
        flash(f"Data di tahun {tahun} berhasil dihapus", "success")
    
    conn.close()
    return redirect(request.referrer)

### FITUR BARU: ROUTE UNTUK MENGHAPUS NAMA/KOLOM DI MODULE ###
@app.route("/delete-module-input/<int:id>")
@login_required
def delete_module_input(id):
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    conn = get_db_connection()
    conn.execute("DELETE FROM module_custom_inputs WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    flash("Input berhasil dihapus.")
    return redirect(request.referrer)

@app.route("/view-looker/<looker_id>")
@login_required
def view_looker(looker_id):
    # Bersihkan ID dari prefix LS_
    clean_id = looker_id.replace("LS_", "")
    
    # Tampilkan ke file baru, bukan ke view_editor
    return render_template("view_looker.html", clean_id=clean_id)

@app.route("/index")
@login_required
def index():
    return render_template("index.html")

@app.route("/dashboard")
@login_required
def dashboard():
    return redirect(url_for('pilih_powder'))

@app.route("/matriks-tahun")
@login_required
def matriks_tahun():
    conn = get_db_connection()
    tahun_data = conn.execute("SELECT * FROM daftar_tahun ORDER BY tahun ASC").fetchall()
    conn.close()
    return render_template("pilih-tahun-matriks.html", tahun_list=tahun_data)

@app.route("/matriks-pilihan/<int:tahun>") # Pastikan alamat route sesuai punyamu
@login_required
def matriks_pilihan(tahun):
    conn = get_db_connection()
    
    # 1. Ambil kunci yang aktif (yang datanya memang ada)
    active_keys_raw = conn.execute("SELECT key_id FROM matriks_links").fetchall()
    active_keys = [k['key_id'].upper() for k in active_keys_raw]
    
    # 2. Ambil semua request dari user yang sedang login
    user_requests = conn.execute("SELECT requested_key, status FROM link_requests WHERE email = ?", 
                                 (current_user.email,)).fetchall()
    
    # Pisahkan mana yang sudah disetujui, mana yang masih menunggu
    approved_keys = [r['requested_key'].upper() for r in user_requests if r['status'] == 'approved']
    pending_keys = [r['requested_key'].upper() for r in user_requests if r['status'] == 'pending']
    
    conn.close()
    
    return render_template("index_pilihan_matriks.html", 
                           tahun=tahun, 
                           active_keys=active_keys, 
                           approved_keys=approved_keys, 
                           pending_keys=pending_keys)

@app.route("/buka-matriks/<kategori>/<bulan>")
@login_required
def buka_matriks(kategori, bulan):
    # Ambil tahun dari parameter URL atau set default 2026
    tahun_aktif = request.args.get('tahun', '2026') 
    
    conn = get_db_connection()
    search_term = f"%{kategori}%{bulan}%".upper()
    row_link = conn.execute("SELECT sheet_id FROM matriks_links WHERE key_id LIKE ?", (search_term,)).fetchone()
    conn.close()
    
    if row_link and row_link['sheet_id']:
        # WAJIB: Kirim source='matriks' agar tombol kembali tidak salah arah
        return redirect(url_for('view_editor', 
                                sheet_id=row_link['sheet_id'], 
                                source='matriks', 
                                module_name='DATABASE', 
                                tahun=tahun_aktif))
    else:
        flash("Data belum tersedia.", "warning")
        return redirect(request.referrer)

@app.route("/buka-link-asli/<kategori>/<bulan>")
@login_required
def buka_link_asli(kategori, bulan):
    conn = get_db_connection()
    
    # 1. Samakan cara mencari key (Harus UPPEERCASE agar sinkron)
    search_term = f"%{kategori}%{bulan}%".upper()
    row_link = conn.execute("SELECT key_id, sheet_id FROM matriks_links WHERE key_id LIKE ?", (search_term,)).fetchone()
    
    if not row_link:
        conn.close()
        flash("Data link tidak ditemukan.")
        return redirect(request.referrer)
        
    target_key = row_link['key_id'].upper() # Contoh: 2026_QC_BULK_JAN

    # 2. CEK SINKRONISASI: Tanya ke tabel 'link_requests' (bukan request_akses)
    row_akses = conn.execute(
        "SELECT status FROM link_requests WHERE email = ? AND requested_key = ?", 
        (current_user.email, target_key)
    ).fetchone()
    
    conn.close()
    
    # 3. Eksekusi
    if current_user.email == 'anonymush84@gmail.com' or (row_akses and row_akses['status'] == 'approved'):
        return redirect(f"https://docs.google.com/spreadsheets/d/{row_link['sheet_id']}/edit")
        
    flash("Akses Link Asli Ditolak! Status Anda belum 'approved' di sistem kami.")
    return redirect(request.referrer)

@app.route('/view-editor/<sheet_id>/<source>/<module_name>/<tahun>')
@login_required
def view_editor(sheet_id, source, module_name, tahun):
    return render_template('view_editor.html', 
                           sheet_id=sheet_id, 
                           source=source, 
                           module_name=module_name, 
                           tahun=tahun)
# ---------------------------------------------------------
# RECOVERY PASSWORD SYSTEM (OTP)
# ---------------------------------------------------------

from flask import Flask, render_template, request, redirect, url_for, flash
# Import library security jika kamu pakai hashing (disarankan)
# from werkzeug.security import generate_password_hash, check_password_hash

@app.route('/change-password', methods=['GET', 'POST'])
def change_password():
    if request.method == 'POST':
        email = request.form.get('email')
        old_password = request.form.get('old_password')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')

        # 1. Validasi kecocokan password baru
        if new_password != confirm_password:
            flash("Password baru dan konfirmasi tidak cocok!")
            return redirect(url_for('change_password'))

        # 2. LOGIKA DATABASE (Contoh sederhana)
        # Cari user berdasarkan email
        # user = User.query.filter_by(email=email).first()
        
        # if user and user.password == old_password: # Gunakan check_password_hash jika di-hash
        #     user.password = new_password # Gunakan generate_password_hash
        #     db.session.commit()
        #     flash("Security Update Successful! Please Login.")
        #     return redirect(url_for('login'))
        # else:
        #     flash("Email atau Password Lama salah!")
        
        # Note: Ganti baris di bawah ini dengan logika database aslimu
        print(f"Mengubah password untuk {email}") 
        flash("Password berhasil diperbarui! Silakan login.")
        return redirect(url_for('login'))

    return render_template('change_password.html')

@app.route("/forgot-password", methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email')
        conn = get_db_connection()
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()
        if user:
            otp = str(random.randint(100000, 999999))
            otp_storage[email] = {'otp': otp, 'time': datetime.now()}
            try:
                msg = Message("OTP Reset Password", sender=app.config['MAIL_USERNAME'], recipients=[email])
                msg.body = f"Kode OTP Anda: {otp}"
                mail.send(msg)
                flash("OTP terkirim ke email Anda!")
                return render_template("verify_otp.html", email=email) 
            except: 
                flash("Gagal mengirim email OTP.")
        else: 
            flash("Email tidak terdaftar!")
    return render_template("forgot_password.html")

@app.route("/reset-password", methods=['POST'])
def reset_password():
    email = request.form.get('email')
    otp_input = request.form.get('otp')
    new_password = request.form.get('new_password')
    confirm_password = request.form.get('confirm_password')
    if new_password != confirm_password:
        flash("Konfirmasi password tidak cocok!")
        return render_template("verify_otp.html", email=email)
    if email in otp_storage:
        stored_otp = otp_storage[email]['otp']
        if otp_input == stored_otp:
            conn = get_db_connection()
            conn.execute("UPDATE users SET password = ? WHERE email = ?", (new_password, email))
            conn.commit()
            conn.close()
            otp_storage.pop(email)
            flash("Password berhasil diperbarui!")
            return redirect(url_for('login'))
        else:
            flash("OTP salah!")
    else:
        flash("Sesi OTP kadaluarsa.")
    return render_template("verify_otp.html", email=email)

@app.route("/clear-logs")
@login_required
def clear_logs():
    if current_user.email != 'anonymush84@gmail.com': return "Akses Ditolak", 403
    conn = get_db_connection()
    conn.execute("DELETE FROM logs")
    conn.commit()
    conn.close()
    return redirect(url_for('activity_logs'))


if __name__ == "__main__":
    with app.app_context():
        # 1. Jalankan inisialisasi tabel
        init_db()
        
        # 2. Update kolom secara aman
        conn = get_db_connection()
        try:
            # Pastikan kolom 'tahun' ada di tabel dashboard_buttons
            cursor = conn.execute("PRAGMA table_info(dashboard_buttons)")
            columns = [info[1] for info in cursor.fetchall()]
            
            if 'tahun' not in columns:
                conn.execute("ALTER TABLE dashboard_buttons ADD COLUMN tahun TEXT")
                conn.commit()
                print(">>> KOLOM TAHUN BERHASIL DITAMBAHKAN!")
            
            # --- CATATAN PENTING ---
            # Pastikan di dalam fungsi init_db() tidak ada perintah INSERT tahun.
            # Jika bos mau menghapus total 2025 & 2026, lakukan lewat web admin,
            # Bukan lewat codingan di sini.
            
        except Exception as e:
            print(f">>> Log Update: {e}")
        finally:
            conn.close()

    # Jalankan App
    app.run(debug=True, host="0.0.0.0", port=5000)