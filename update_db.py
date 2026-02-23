import sqlite3

def update_database_sekarang():
    # Menggunakan nama database yang sudah pasti benar: users.db
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    
    try:
        print("Sedang memproses database...")
        
        # 1. Buat tabel link_requests untuk fitur 'Minta Akses'
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS link_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nama TEXT NOT NULL,
            email TEXT NOT NULL,
            requested_key TEXT NOT NULL,
            status TEXT DEFAULT 'pending'
        )
        ''')
        
        # 2. Tambahkan kolom device_id ke tabel users (jika belum ada)
        try:
            cursor.execute("ALTER TABLE users ADD COLUMN device_id TEXT")
            print("Kolom 'device_id' berhasil ditambahkan.")
        except sqlite3.OperationalError:
            print("Info: Kolom 'device_id' sudah ada sebelumnya.")
            
        conn.commit()
        print("--- SEMUA SUKSES: Database users.db sudah siap digunakan! ---")
        
    except Exception as e:
        print(f"TERJADI ERROR: {e}")
        
    finally:
        conn.close()

if __name__ == "__main__":
    update_database_sekarang()