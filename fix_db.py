import sqlite3

# PASTIKAN nama file ini sama dengan yang ada di get_db_connection() app.py
DB_NAME = 'users.db' 

def update_database():
    conn = None
    try:
        conn = sqlite3.connect(DB_NAME)
        # Baris ini penting supaya kita bisa baca nama kolom
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        print(f"--- Menghubungkan ke database: {DB_NAME} ---")

        # 1. CEK TABEL USERS & TAMBAH KOLOM MULTI DEVICE
        cursor.execute("PRAGMA table_info(users)")
        columns = [info[1] for info in cursor.fetchall()]
        
        if 'is_multi_device' not in columns:
            print("🔧 Kolom 'is_multi_device' belum ada. Menambahkan sekarang...")
            cursor.execute("ALTER TABLE users ADD COLUMN is_multi_device INTEGER DEFAULT 0")
            print("✅ BERHASIL: Kolom 'is_multi_device' ditambahkan.")
        else:
            print("ℹ️ Kolom 'is_multi_device' sudah ada, aman.")

        # 2. CEK TABEL PERMISSIONS & TAMBAH ROLE (Kodingan lama kamu)
        try:
            cursor.execute("PRAGMA table_info(user_edit_permissions)")
            perm_columns = [info[1] for info in cursor.fetchall()]
            if 'role' not in perm_columns:
                cursor.execute("ALTER TABLE user_edit_permissions ADD COLUMN role TEXT DEFAULT 'reader'")
                print("✅ BERHASIL: Kolom 'role' ditambahkan.")
            else:
                print("ℹ️ Kolom 'role' sudah ada, aman.")
        except sqlite3.OperationalError:
            print("⚠️ Tabel 'user_edit_permissions' tidak ditemukan, dilewati.")

        conn.commit()
        print("\n--- UPDATE SELESAI. Silakan jalankan app.py ---")

    except Exception as e:
        print(f"❌ ERROR: {e}")
    finally:
        if conn:
            conn.close()

if __name__ == "__main__":
    update_database()