# admin_edit_manager.py
from google_service import grant_spreadsheet_access, remove_spreadsheet_access, get_drive_service

def process_grant_logic(db_conn, email, sheet_id, role):
    # 1. Deteksi apakah ini Looker Studio atau Spreadsheet biasa
    is_looker = sheet_id.startswith('LS_')
    
    # Bersihkan ID dari prefix 'LS_' untuk dikirim ke Google API
    clean_id = sheet_id.replace('LS_', '') if is_looker else sheet_id

    # 2. Coba beri akses menggunakan Drive API (Universal untuk Sheets & Looker)
    try:
        # Kita panggil drive service (Pastikan fungsi ini ada di google_service.py)
        service = get_drive_service() 
        
        permission_body = {
            'type': 'user',
            'role': role, # 'reader' atau 'writer'
            'emailAddress': email
        }
        
        service.permissions().create(
            fileId=clean_id,
            body=permission_body,
            fields='id'
        ).execute()

        # 3. Jika berhasil di Google, baru update database
        db_conn.execute(
            """
            INSERT OR REPLACE INTO user_edit_permissions (email, sheet_key, role) 
            VALUES (?, ?, ?)
            """,
            (email, sheet_id, role)
        )
        db_conn.commit()
        
        file_type = "Looker Studio" if is_looker else "Spreadsheet"
        return True, f"Akses {role} {file_type} berhasil diperbarui!"

    except Exception as e:
        return False, f"Google API Error: {str(e)}"

def process_revoke_logic(db_conn, email, sheet_id):
    # 1. Cabut di Google (Sama seperti grant, gunakan ID bersih)
    clean_id = sheet_id.replace('LS_', '')
    
    try:
        service = get_drive_service()
        # Cari ID Permission berdasarkan email untuk dihapus
        permissions = service.permissions().list(fileId=clean_id, fields="permissions(id, emailAddress)").execute()
        for p in permissions.get('permissions', []):
            if p.get('emailAddress') == email:
                service.permissions().delete(fileId=clean_id, permissionId=p.get('id')).execute()
        
        # 2. Hapus di database
        db_conn.execute(
            "DELETE FROM user_edit_permissions WHERE email = ? AND sheet_key = ?",
            (email, sheet_id)
        )
        db_conn.commit()
        return True, "Akses berhasil dicabut."
        
    except Exception as e:
        return False, f"Gagal mencabut akses: {str(e)}"