import os
from googleapiclient.discovery import build
from google.oauth2 import service_account

# Konfigurasi Global
SCOPES = ['https://www.googleapis.com/auth/drive']
SERVICE_ACCOUNT_FILE = 'credentials.json'

def get_drive_service():
    """Inisialisasi koneksi ke Google Drive API"""
    if not os.path.exists(SERVICE_ACCOUNT_FILE):
        print(f"ERROR: File {SERVICE_ACCOUNT_FILE} tidak ditemukan!")
        return None
    try:
        creds = service_account.Credentials.from_service_account_file(
            SERVICE_ACCOUNT_FILE, scopes=SCOPES)
        return build('drive', 'v3', credentials=creds)
    except Exception as e:
        print(f"ERROR Inisialisasi Service: {e}")
        return None

def share_sheets_access(email_user, sheet_id, role='writer'):
    """Memberikan akses (Edit/View) ke Google Sheets atau Looker Studio"""
    try:
        service = get_drive_service()
        if not service:
            return False, "Service API tidak tersedia"

        # --- QUALITY CONTROL LOOKER ---
        # Buang prefix 'LS_' jika ada sebelum dikirim ke Google API
        clean_id = sheet_id.replace('LS_', '') 
        
        print(f"DEBUG: Mencoba memberi akses ke: {email_user} pada File: {clean_id} dengan Role: {role}")

        user_permission = {
            'type': 'user',
            'role': role,
            'emailAddress': email_user
        }
        
        response = service.permissions().create(
            fileId=clean_id, # Menggunakan ID yang sudah bersih
            body=user_permission,
            fields='id'
        ).execute()
        
        print(f"API SUCCESS! Permission ID: {response.get('id')}")
        return True, "Sukses"

    except Exception as e:
        print(f"API ERROR DETECTED: {str(e)}")
        return False, str(e)

def remove_spreadsheet_access(sheet_id, email_user):
    """Mencabut total akses email tertentu dari Google Sheets atau Looker Studio"""
    try:
        service = get_drive_service()
        if not service: 
            return False

        # Buang prefix 'LS_' jika ada
        clean_id = sheet_id.replace('LS_', '')

        # 1. Cari dulu Permission ID berdasarkan email user
        results = service.permissions().list(
            fileId=clean_id, 
            fields="permissions(id, emailAddress)"
        ).execute()
        
        permissions = results.get('permissions', [])
        permission_id = None
        
        for p in permissions:
            if p.get('emailAddress') == email_user:
                permission_id = p.get('id')
                break
        
        # 2. Jika ID ditemukan, hapus aksesnya
        if permission_id:
            service.permissions().delete(
                fileId=clean_id, 
                permissionId=permission_id
            ).execute()
            print(f"REVOKE SUCCESS: Akses {email_user} pada {clean_id} dicabut.")
            return True
        
        return False 

    except Exception as e:
        print(f"Error Google API saat Revoke: {e}")
        return False

def grant_spreadsheet_access(sheet_id, email_user, role='writer'):
    """Fungsi alias agar tetap sinkron dengan admin_edit_manager.py"""
    success, msg = share_sheets_access(email_user, sheet_id, role=role)
    return success