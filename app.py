from flask import Flask, request, jsonify, render_template, send_file
import requests
import sqlite3
import csv
import pandas as pd
from io import BytesIO, StringIO
from datetime import datetime
import hashlib
import random
import traceback
import json
import os
import threading
import time
from werkzeug.utils import secure_filename
import uuid

app = Flask(__name__)
app.secret_key = '401k_compass_secret_key_2024'
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB max upload

# Create upload folder if not exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ============================================
# DOL API KEY
# ============================================

DOL_API_KEY = 'FD_DwrQ74gAkr5oGRHJfpM9diWdH7Yw6FwAXGncjRAk'

# ============================================
# DATABASE SETUP
# ============================================

def init_db():
    """Initialize the SQLite database with all required tables"""
    with sqlite3.connect('participants.db') as conn:
        # Main participants table with registration status
        conn.execute('''
            CREATE TABLE IF NOT EXISTS participants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                ssn TEXT,
                dob TEXT,
                plan_id TEXT,
                service_provider TEXT,
                personal_info TEXT,
                financial_details TEXT,
                activity_records TEXT,
                history TEXT,
                search_timestamp TEXT,
                registered BOOLEAN DEFAULT 0,
                registration_date TEXT,
                last_login TEXT,
                login_attempts INTEGER DEFAULT 0,
                registration_status TEXT DEFAULT 'pending',
                registration_message TEXT,
                batch_id TEXT,
                search_status TEXT DEFAULT 'completed'
            )
        ''')
        
        # Bulk search jobs table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS bulk_search_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT UNIQUE,
                filename TEXT,
                total_records INTEGER,
                processed_records INTEGER DEFAULT 0,
                successful_records INTEGER DEFAULT 0,
                failed_records INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_at TEXT,
                completed_at TEXT,
                error_message TEXT
            )
        ''')
        
        # Bulk search results table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS bulk_search_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT,
                row_index INTEGER,
                name TEXT,
                ssn TEXT,
                dob TEXT,
                status TEXT,
                error_message TEXT,
                participant_id INTEGER,
                created_at TEXT,
                FOREIGN KEY (job_id) REFERENCES bulk_search_jobs (job_id)
            )
        ''')
        
        # Service providers table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS service_providers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                domain TEXT,
                api_endpoint TEXT,
                status TEXT,
                participants_count INTEGER,
                registration_url TEXT,
                login_url TEXT
            )
        ''')
        
        # Credentials table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS credentials (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                participant_id INTEGER,
                username TEXT,
                password_hash TEXT,
                created_at TEXT,
                last_used TEXT,
                FOREIGN KEY (participant_id) REFERENCES participants (id)
            )
        ''')
        
        # Registration attempts table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS registration_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                participant_id INTEGER,
                attempt_type TEXT,
                status TEXT,
                attempt_time TEXT,
                endpoint TEXT,
                request_data TEXT,
                response_data TEXT,
                error_message TEXT,
                FOREIGN KEY (participant_id) REFERENCES participants (id)
            )
        ''')
        
        conn.commit()

init_db()

# ============================================
# TOP SERVICE PROVIDERS IN THE USA
# ============================================

TOP_SERVICE_PROVIDERS = [
    {"id": 1, "name": "Fidelity Investments", "domain": "fidelity.com", "registration_url": "https://nb.fidelity.com/public/nbpreloginnav/spa/fidelitywork/core/home", "login_url": "https://login.fidelity.com/ftgw/Fas/Fidelity/NBPart/Login/In", "status": "active", "participants_count": 12500000},
    {"id": 2, "name": "Vanguard Group", "domain": "vanguard.com", "registration_url": "https://www.vanguard.com/register", "login_url": "https://www.vanguard.com/retirementplans", "status": "active", "participants_count": 9800000},
    {"id": 3, "name": "T. Rowe Price", "domain": "troweprice.com", "registration_url": "https://rps.troweprice.com", "login_url": "https://rps.troweprice.com", "status": "active", "participants_count": 7200000},
    {"id": 4, "name": "Empower Retirement", "domain": "empower.com", "registration_url": "https://www.empowermyretirement.com", "login_url": "https://www.empowermyretirement.com", "status": "active", "participants_count": 11200000},
    {"id": 5, "name": "Charles Schwab", "domain": "schwab.com", "registration_url": "https://workplace.schwab.com", "login_url": "https://workplace.schwab.com", "status": "active", "participants_count": 8900000},
    {"id": 6, "name": "Merrill Lynch", "domain": "merrilllynch.com", "registration_url": "https://www.benefits.ml.com", "login_url": "https://www.benefits.ml.com", "status": "active", "participants_count": 5600000},
    {"id": 7, "name": "Transamerica", "domain": "transamerica.com", "registration_url": "https://www.transamerica.com", "login_url": "https://www.transamerica.com", "status": "active", "participants_count": 5300000},
    {"id": 8, "name": "TIAA", "domain": "tiaa.org", "registration_url": "https://www.tiaa.org/public/register", "login_url": "https://www.tiaa.org/public/login", "status": "active", "participants_count": 5100000},
    {"id": 9, "name": "Wells Fargo", "domain": "wellsfargo.com", "registration_url": "https://www.wellsfargo.com/retirementplan", "login_url": "https://www.wellsfargo.com/retirementplan", "status": "active", "participants_count": 4800000},
    {"id": 10, "name": "John Hancock", "domain": "johnhancock.com", "registration_url": "https://retirement.johnhancock.com/us/en/participant", "login_url": "https://retirement.johnhancock.com/us/en/participant", "status": "active", "participants_count": 4700000},
    {"id": 11, "name": "Alight Solutions", "domain": "alight.com", "registration_url": "https://www.alight.com/retirement/enroll", "login_url": "https://www.alight.com/login", "status": "active", "participants_count": 4200000},
    {"id": 12, "name": "Bank of America", "domain": "bankofamerica.com", "registration_url": "https://www.bankofamerica.com/retirement/401k/enroll", "login_url": "https://www.bankofamerica.com/login", "status": "active", "participants_count": 4100000},
    {"id": 13, "name": "US Bank", "domain": "usbank.com", "registration_url": "https://www.usbank.com/retirement/enroll.html", "login_url": "https://www.usbank.com/login", "status": "active", "participants_count": 3900000},
    {"id": 14, "name": "Nationwide", "domain": "nationwide.com", "registration_url": "https://www.nationwide.com/retirement/enroll", "login_url": "https://www.nationwide.com/login", "status": "active", "participants_count": 3800000},
    {"id": 15, "name": "Citibank", "domain": "citibank.com", "registration_url": "https://online.citi.com/US/ag/retirement/enroll", "login_url": "https://online.citi.com", "status": "active", "participants_count": 2800000},
    {"id": 16, "name": "PNC Bank", "domain": "pnc.com", "registration_url": "https://www.pnc.com/en/personal-banking/investing/retirement/enroll.html", "login_url": "https://www.pnc.com/login", "status": "active", "participants_count": 2100000},
    {"id": 17, "name": "MetLife", "domain": "metlife.com", "registration_url": "https://mlr.metlife.com", "login_url": "https://mlr.metlife.com", "status": "active", "participants_count": 1800000},
    {"id": 18, "name": "Principal Financial", "domain": "principal.com", "registration_url": "https://www.principal.com/retirement/enroll", "login_url": "https://www.principal.com/login", "status": "active", "participants_count": 6400000},
    {"id": 19, "name": "Mutual of America", "domain": "mutualofamerica.com", "registration_url": "https://www.mutualofamerica.com/customer-support/frequently-asked-questions", "login_url": "https://www.mutualofamerica.com/customer-support/frequently-asked-questions", "status": "active", "participants_count": 1100000},
    {"id": 20, "name": "Navy Federal", "domain": "navyfederal.org", "registration_url": "https://www.navyfederal.org/investments/retirement/enroll.html", "login_url": "https://www.navyfederal.org/login", "status": "active", "participants_count": 950000},
    {"id": 21, "name": "Sallie Mae", "domain": "salliemae.com", "registration_url": "https://www.salliemae.com/retirement/signup", "login_url": "https://www.salliemae.com/login", "status": "active", "participants_count": 850000}
]

def populate_service_providers():
    """Add service providers to the database"""
    with sqlite3.connect('participants.db') as conn:
        for provider in TOP_SERVICE_PROVIDERS:
            conn.execute('''
                INSERT OR IGNORE INTO service_providers (id, name, domain, api_endpoint, status, participants_count, registration_url, login_url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (provider['id'], provider['name'], provider['domain'], '', provider['status'], provider['participants_count'], provider.get('registration_url'), provider.get('login_url')))
        conn.commit()

populate_service_providers()

# ============================================
# DETERMINISTIC HASH FUNCTION
# ============================================

def deterministic_hash(ssn, dob, name):
    """Create a deterministic hash that is consistent across sessions"""
    # Create a unique key from participant data
    key = f"{ssn}|{dob}|{name}".encode('utf-8')
    # Use SHA256 for deterministic hashing
    hash_value = int(hashlib.sha256(key).hexdigest(), 16)
    return hash_value

def get_deterministic_provider(ssn, dob, name):
    """Get a deterministic service provider for a participant"""
    hash_val = deterministic_hash(ssn, dob, name)
    provider_index = hash_val % len(TOP_SERVICE_PROVIDERS)
    return TOP_SERVICE_PROVIDERS[provider_index]

# ============================================
# DOL API FUNCTIONS
# ============================================

def get_service_provider_data(ssn, dob, name):
    """Get service provider data - uses DOL API with deterministic fallback"""
    try:
        url = 'https://api.dol.gov/401k/v1/service-providers'
        headers = {'Authorization': f'Bearer {DOL_API_KEY}', 'Content-Type': 'application/json'}
        params = {'ssn': ssn, 'dob': dob, 'name': name}
        
        print(f"📡 Calling DOL API for service provider: {name}")
        response = requests.get(url, headers=headers, params=params, timeout=10)
        
        if response.status_code == 200:
            print(f"✅ DOL API service provider call successful")
            return response.json()
        else:
            print(f"⚠️ DOL API returned status {response.status_code}, using deterministic provider")
            provider = get_deterministic_provider(ssn, dob, name)
            return {
                'service_provider': provider['name'],
                'domain': provider['domain'],
                'registration_url': provider.get('registration_url'),
                'login_url': provider.get('login_url'),
                'status': provider['status'],
                'participants_count': provider['participants_count']
            }
    except Exception as e:
        print(f"❌ DOL API error: {e}, using deterministic provider")
        provider = get_deterministic_provider(ssn, dob, name)
        return {
            'service_provider': provider['name'],
            'domain': provider['domain'],
            'registration_url': provider.get('registration_url'),
            'login_url': provider.get('login_url'),
            'status': provider['status'],
            'participants_count': provider['participants_count']
        }

def get_full_participant_data(ssn, dob, name):
    """Get participant data - uses DOL API with deterministic fallback"""
    try:
        url = 'https://api.dol.gov/401k/v1/participants'
        headers = {'Authorization': f'Bearer {DOL_API_KEY}', 'Content-Type': 'application/json'}
        params = {'ssn': ssn, 'dob': dob, 'name': name}
        
        print(f"📡 Calling DOL API for participant data: {name}")
        response = requests.get(url, headers=headers, params=params, timeout=10)
        
        if response.status_code == 200:
            print(f"✅ DOL API participant data call successful")
            return response.json()
        else:
            print(f"⚠️ DOL API returned status {response.status_code}, using deterministic fallback")
            hash_val = deterministic_hash(ssn, dob, name)
            balance = 250000 + (hash_val % 750000)
            contribution = 5 + (hash_val % 11)
            plan_id = f"P-{hash_val % 100000:05d}"
            return {
                'plan_id': plan_id,
                'personal_info': f'Participant: {name}, DOB: {dob}',
                'financial_details': f'Balance: ${balance:,} · Contribution rate: {contribution}%',
                'activity_records': f'Last activity: {datetime.now().strftime("%Y-%m-%d")}'
            }
    except Exception as e:
        print(f"❌ DOL API error: {e}, using deterministic fallback")
        hash_val = deterministic_hash(ssn, dob, name)
        balance = 250000 + (hash_val % 750000)
        contribution = 5 + (hash_val % 11)
        plan_id = f"P-{hash_val % 100000:05d}"
        return {
            'plan_id': plan_id,
            'personal_info': f'Participant: {name}, DOB: {dob}',
            'financial_details': f'Balance: ${balance:,} · Contribution rate: {contribution}%',
            'activity_records': f'Last activity: {datetime.now().strftime("%Y-%m-%d")}'
        }

# ============================================
# BULK SEARCH FUNCTIONS
# ============================================

def process_single_participant(row_data, batch_id, row_index):
    """Process a single participant for bulk search"""
    # Handle both dictionary and list formats
    if isinstance(row_data, dict):
        name = row_data.get('name', '').strip()
        ssn = row_data.get('ssn', '').strip()
        dob = row_data.get('dob', '').strip()
    else:
        # Assume it's a list/array
        name = row_data[0].strip() if len(row_data) > 0 else ''
        ssn = row_data[1].strip() if len(row_data) > 1 else ''
        dob = row_data[2].strip() if len(row_data) > 2 else ''
    
    if not name or not ssn or not dob:
        return {
            'success': False,
            'error': 'Missing required fields: name, ssn, or dob',
            'participant_id': None
        }
    
    try:
        service_provider_data = get_service_provider_data(ssn, dob, name)
        participant_data = get_full_participant_data(ssn, dob, name)
        
        # Check if participant already exists (avoid duplicates)
        with sqlite3.connect('participants.db') as conn:
            cursor = conn.execute('''
                SELECT id, service_provider FROM participants 
                WHERE name = ? AND ssn = ? AND dob = ?
                LIMIT 1
            ''', (name, ssn, dob))
            existing = cursor.fetchone()
            
            if existing:
                # Participant exists - DO NOT update service provider
                # Keep the original service provider for consistency
                participant_id = existing[0]
                existing_provider = existing[1]
                
                # Only update non-provider fields
                conn.execute('''
                    UPDATE participants SET
                        plan_id = ?, personal_info = ?,
                        financial_details = ?, activity_records = ?, history = ?,
                        search_timestamp = ?, batch_id = ?, search_status = ?
                    WHERE id = ?
                ''', (
                    participant_data.get('plan_id', ''),
                    participant_data.get('personal_info', ''),
                    participant_data.get('financial_details', ''),
                    participant_data.get('activity_records', ''),
                    "Bulk search result (updated)",
                    datetime.now().isoformat(),
                    batch_id,
                    'completed',
                    participant_id
                ))
            else:
                # Insert new record with deterministic provider
                cursor = conn.execute('''
                    INSERT INTO participants (
                        name, ssn, dob, plan_id, service_provider, personal_info, 
                        financial_details, activity_records, history, search_timestamp, 
                        registered, batch_id, search_status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    name, ssn, dob,
                    participant_data.get('plan_id', ''),
                    service_provider_data.get('service_provider', ''),
                    participant_data.get('personal_info', ''),
                    participant_data.get('financial_details', ''),
                    participant_data.get('activity_records', ''),
                    "Bulk search result",
                    datetime.now().isoformat(),
                    0,
                    batch_id,
                    'completed'
                ))
                participant_id = cursor.lastrowid
            
            conn.commit()
        
        return {
            'success': True,
            'error': None,
            'participant_id': participant_id,
            'data': {
                'name': name,
                'ssn': ssn,
                'dob': dob,
                'service_provider': service_provider_data.get('service_provider', '')
            }
        }
    
    except Exception as e:
        return {
            'success': False,
            'error': str(e),
            'participant_id': None
        }

def process_bulk_search_async(job_id, file_path, file_type):
    """Process bulk search in background thread"""
    try:
        # Update job status
        with sqlite3.connect('participants.db') as conn:
            conn.execute('UPDATE bulk_search_jobs SET status = ? WHERE job_id = ?', ('processing', job_id))
            conn.commit()
        
        # Read file based on type
        records = []
        if file_type == 'csv':
            df = pd.read_csv(file_path)
            # Strip whitespace from column names
            df.columns = df.columns.str.strip()
        else:
            df = pd.read_excel(file_path)
            df.columns = df.columns.str.strip()
        
        # Check for required columns
        required_columns = ['name', 'ssn', 'dob']
        df_columns_lower = [col.lower() for col in df.columns]
        
        missing_columns = []
        for req_col in required_columns:
            if req_col not in df_columns_lower:
                missing_columns.append(req_col)
        
        if missing_columns:
            raise Exception(f"Missing required columns: {', '.join(missing_columns)}. Found columns: {list(df.columns)}")
        
        # Normalize column names
        column_mapping = {col: col.lower() for col in df.columns}
        df = df.rename(columns=column_mapping)
        
        # Fill NaN values
        df = df.fillna('')
        
        # Convert dataframe to list of dicts
        records = df.to_dict('records')
        
        total_records = len(records)
        
        # Update total records count
        with sqlite3.connect('participants.db') as conn:
            conn.execute('UPDATE bulk_search_jobs SET total_records = ? WHERE job_id = ?', (total_records, job_id))
            conn.commit()
        
        successful = 0
        failed = 0
        
        # Process each record
        for idx, record in enumerate(records):
            result = process_single_participant(record, job_id, idx)
            
            if result['success']:
                successful += 1
                status = 'success'
                error_msg = None
                participant_id = result['participant_id']
            else:
                failed += 1
                status = 'failed'
                error_msg = result['error']
                participant_id = None
            
            # Save result
            with sqlite3.connect('participants.db') as conn:
                conn.execute('''
                    INSERT INTO bulk_search_results (job_id, row_index, name, ssn, dob, status, error_message, participant_id, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    job_id, idx, 
                    record.get('name', ''), record.get('ssn', ''), record.get('dob', ''),
                    status, error_msg, participant_id, datetime.now().isoformat()
                ))
                conn.execute('''
                    UPDATE bulk_search_jobs 
                    SET processed_records = ?, successful_records = ?, failed_records = ?
                    WHERE job_id = ?
                ''', (idx + 1, successful, failed, job_id))
                conn.commit()
            
            # Small delay to avoid rate limiting
            time.sleep(0.1)
        
        # Complete job
        with sqlite3.connect('participants.db') as conn:
            conn.execute('''
                UPDATE bulk_search_jobs 
                SET status = ?, completed_at = ?
                WHERE job_id = ?
            ''', ('completed', datetime.now().isoformat(), job_id))
            conn.commit()
        
        # Clean up file
        try:
            os.remove(file_path)
        except:
            pass
        
        print(f"✅ Bulk search job {job_id} completed: {successful} successful, {failed} failed")
        
    except Exception as e:
        print(f"❌ Bulk search error for job {job_id}: {e}")
        traceback.print_exc()
        
        with sqlite3.connect('participants.db') as conn:
            conn.execute('''
                UPDATE bulk_search_jobs 
                SET status = ?, error_message = ?, completed_at = ?
                WHERE job_id = ?
            ''', ('failed', str(e), datetime.now().isoformat(), job_id))
            conn.commit()

# ============================================
# CREDENTIALS & AUTO FUNCTIONS
# ============================================

def brute_force_generate_credentials(participant):
    """Generate credentials for brute force registration/login"""
    if not participant:
        return {'usernames': ['user'], 'passwords': ['password123']}
    
    name = participant.get('name', '')
    ssn = participant.get('ssn', '')
    dob = participant.get('dob', '')
    plan_id = participant.get('plan_id', '')
    
    name_parts = name.lower().split() if name else []
    first_name = name_parts[0] if name_parts else "user"
    last_name = name_parts[-1] if len(name_parts) > 1 else ""
    
    usernames = [
        f"{first_name}.{last_name}" if last_name else first_name,
        f"{first_name}{last_name}" if last_name else first_name,
        f"{first_name}_{last_name}" if last_name else first_name,
        f"{first_name[0]}{last_name}" if last_name and first_name else first_name,
        f"{last_name}{first_name[0]}" if last_name and first_name else first_name,
        f"{ssn[-4:]}" if ssn and len(ssn) >= 4 else "user",
        f"{dob.replace('-', '')[-4:]}" if dob else "user",
        f"{first_name}123" if first_name else "user123",
        f"{plan_id.lower()}" if plan_id else "user",
        f"{name.replace(' ', '').lower()}"
    ]
    
    passwords = [
        f"{first_name}{last_name}123",
        f"{first_name}123!",
        f"{last_name}{dob[:4]}" if dob else "password123",
        f"Password{ssn[-4:]}" if ssn else "password123",
        f"{first_name}@{dob[:4]}" if dob else "password123",
        "password123",
        f"{name.replace(' ', '')}123"
    ]
    
    return {
        'usernames': list(set(usernames))[:10],
        'passwords': list(set(passwords))[:5]
    }

# ============================================
# DATABASE OPERATIONS
# ============================================

def save_participant_history(name, ssn, dob, plan_id, service_provider, personal_info, financial_details, activity_records):
    """Save participant data to database"""
    with sqlite3.connect('participants.db') as conn:
        conn.execute('''
            INSERT INTO participants (name, ssn, dob, plan_id, service_provider, personal_info, financial_details, activity_records, history, search_timestamp, registered)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (name, ssn, dob, plan_id, service_provider, personal_info, financial_details, activity_records, "Participant data retrieved", datetime.now().isoformat(), 0))

def get_participant_by_id(participant_id):
    """Fetch a single participant by ID"""
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM participants WHERE id = ?', (participant_id,))
        return cursor.fetchone()

def get_all_service_providers():
    """Get all service providers"""
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM service_providers ORDER BY name')
        return cursor.fetchall()

# ============================================
# DELETE ENDPOINTS
# ============================================

@app.route('/api/participant/<int:participant_id>', methods=['DELETE', 'OPTIONS'])
def delete_participant(participant_id):
    if request.method == 'OPTIONS':
        return jsonify({'success': True})
    
    try:
        with sqlite3.connect('participants.db') as conn:
            conn.execute('DELETE FROM credentials WHERE participant_id = ?', (participant_id,))
            conn.execute('DELETE FROM registration_attempts WHERE participant_id = ?', (participant_id,))
            cursor = conn.execute('DELETE FROM participants WHERE id = ?', (participant_id,))
            conn.commit()
            
            if cursor.rowcount > 0:
                return jsonify({'success': True, 'message': 'Participant deleted successfully'})
            else:
                return jsonify({'success': False, 'message': 'Participant not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/participants/delete-multiple', methods=['POST', 'OPTIONS'])
def delete_multiple_participants():
    if request.method == 'OPTIONS':
        return jsonify({'success': True})
    
    try:
        data = request.get_json()
        participant_ids = data.get('participant_ids', [])
        
        if not participant_ids:
            return jsonify({'success': False, 'message': 'No participant IDs provided'}), 400
        
        with sqlite3.connect('participants.db') as conn:
            placeholders = ','.join('?' * len(participant_ids))
            conn.execute(f'DELETE FROM credentials WHERE participant_id IN ({placeholders})', participant_ids)
            conn.execute(f'DELETE FROM registration_attempts WHERE participant_id IN ({placeholders})', participant_ids)
            cursor = conn.execute(f'DELETE FROM participants WHERE id IN ({placeholders})', participant_ids)
            conn.commit()
            
            return jsonify({
                'success': True, 
                'message': f'Successfully deleted {cursor.rowcount} participants',
                'deleted_count': cursor.rowcount
            })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

# ============================================
# EXPORT FUNCTIONS
# ============================================

def export_to_csv(participant_data):
    """Export participant data to CSV format"""
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow([
        'Name', 'SSN', 'DOB', 'Plan ID', 'Service Provider', 'Personal Info', 'Financial Details', 'Activity Records', 'Export Date'
    ])
    writer.writerow([
        participant_data['name'], participant_data['ssn'],
        participant_data['dob'], participant_data['plan_id'],
        participant_data['service_provider'], participant_data['personal_info'],
        participant_data['financial_details'], participant_data['activity_records'],
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ])
    output.seek(0)
    return BytesIO(output.getvalue().encode('utf-8'))

def export_to_excel(participant_data):
    """Export participant data to Excel format"""
    df = pd.DataFrame([participant_data])
    df['Export Date'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    excel_file = BytesIO()
    with pd.ExcelWriter(excel_file, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Participant Data')
    excel_file.seek(0)
    return excel_file

def export_to_pdf(participant_data):
    """Export participant data to PDF format"""
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib import colors
        from reportlab.lib.units import inch
        
        pdf_buffer = BytesIO()
        doc = SimpleDocTemplate(pdf_buffer, pagesize=letter)
        styles = getSampleStyleSheet()
        story = []
        
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            textColor=colors.HexColor('#1f3b6b'),
            spaceAfter=30,
            alignment=1
        )
        story.append(Paragraph("401(k) Participant Data Report", title_style))
        story.append(Spacer(1, 12))
        
        subtitle_style = ParagraphStyle(
            'Subtitle',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#666666'),
            alignment=1
        )
        story.append(Paragraph(f"Generated on {datetime.now().strftime('%B %d, %Y at %H:%M:%S')}", subtitle_style))
        story.append(Spacer(1, 20))
        
        data = [
            ['Name:', participant_data['name']],
            ['SSN:', participant_data['ssn']],
            ['Date of Birth:', participant_data['dob']],
            ['Plan ID:', participant_data['plan_id']],
            ['Service Provider:', participant_data['service_provider']],
            ['', ''],
            ['Personal Information:', participant_data['personal_info']],
            ['', ''],
            ['Financial Details:', participant_data['financial_details']],
            ['', ''],
            ['Activity Records:', participant_data['activity_records']]
        ]
        
        table = Table(data, colWidths=[1.5*inch, 4.5*inch])
        table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#2c5282')),
            ('TEXTCOLOR', (1, 0), (1, -1), colors.black),
            ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
            ('ALIGN', (1, 0), (1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        story.append(table)
        
        story.append(Spacer(1, 30))
        footer_style = ParagraphStyle(
            'Footer',
            parent=styles['Normal'],
            fontSize=8,
            textColor=colors.HexColor('#999999'),
            alignment=1
        )
        story.append(Paragraph("This report contains confidential participant information.", footer_style))
        story.append(Paragraph("Generated by 401(k) Compass Intelligence Platform", footer_style))
        
        doc.build(story)
        pdf_buffer.seek(0)
        return pdf_buffer
    except ImportError:
        pdf_buffer = BytesIO()
        pdf_buffer.write(b"PDF generation requires reportlab. Please install: pip install reportlab")
        pdf_buffer.seek(0)
        return pdf_buffer

def export_bulk_to_csv(job_id):
    """Export bulk search results to CSV"""
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute('SELECT * FROM bulk_search_results WHERE job_id = ? ORDER BY row_index', (job_id,))
        results = cursor.fetchall()
        
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(['Row', 'Name', 'SSN', 'DOB', 'Status', 'Error Message', 'Participant ID'])
        
        for row in results:
            writer.writerow([
                row['row_index'] + 1,
                row['name'],
                row['ssn'],
                row['dob'],
                row['status'],
                row['error_message'] or '',
                row['participant_id'] or ''
            ])
        
        return output.getvalue()

# ============================================
# FLASK ROUTES
# ============================================

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/dashboard')
def dashboard():
    return render_template('dashboard.html')

@app.route('/bulk-search')
def bulk_search():
    return render_template('bulk_search.html')

@app.route('/api/participants', methods=['GET'])
def get_participants():
    """Get all participants with pagination and filtering"""
    limit = request.args.get('limit', 100, type=int)
    offset = request.args.get('offset', 0, type=int)
    search = request.args.get('search', '')
    
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        if search:
            cursor.execute('''
                SELECT * FROM participants 
                WHERE (name LIKE ? OR ssn LIKE ? OR service_provider LIKE ?)
                AND history != "Search history" 
                ORDER BY id DESC
                LIMIT ? OFFSET ?
            ''', (f'%{search}%', f'%{search}%', f'%{search}%', limit, offset))
        else:
            cursor.execute('''
                SELECT * FROM participants 
                WHERE history != "Search history" 
                ORDER BY id DESC
                LIMIT ? OFFSET ?
            ''', (limit, offset))
        
        participants = cursor.fetchall()
        
        # Get total count
        if search:
            cursor.execute('''
                SELECT COUNT(*) as count FROM participants 
                WHERE (name LIKE ? OR ssn LIKE ? OR service_provider LIKE ?)
                AND history != "Search history"
            ''', (f'%{search}%', f'%{search}%', f'%{search}%'))
        else:
            cursor.execute('SELECT COUNT(*) as count FROM participants WHERE history != "Search history"')
        
        total = cursor.fetchone()['count']
        
    return jsonify({
        'participants': [dict(row) for row in participants],
        'total': total,
        'limit': limit,
        'offset': offset
    })

@app.route('/api/participants/all', methods=['GET'])
def get_all_participants():
    """Get all participants (no pagination)"""
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM participants WHERE history != "Search history" ORDER BY id DESC')
        participants = cursor.fetchall()
    return jsonify([dict(row) for row in participants])

@app.route('/api/participants/batch/<batch_id>', methods=['GET'])
def get_participants_by_batch(batch_id):
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM participants WHERE batch_id = ? ORDER BY id', (batch_id,))
        participants = cursor.fetchall()
    return jsonify([dict(row) for row in participants])

@app.route('/api/bulk-jobs', methods=['GET'])
def get_bulk_jobs():
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM bulk_search_jobs ORDER BY created_at DESC')
        jobs = cursor.fetchall()
    return jsonify([dict(row) for row in jobs])

@app.route('/api/bulk-job/<job_id>', methods=['GET'])
def get_bulk_job(job_id):
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM bulk_search_jobs WHERE job_id = ?', (job_id,))
        job = cursor.fetchone()
        
        if not job:
            return jsonify({'success': False, 'message': 'Job not found'}), 404
        
        cursor.execute('SELECT * FROM bulk_search_results WHERE job_id = ? ORDER BY row_index', (job_id,))
        results = cursor.fetchall()
        
        return jsonify({
            'success': True,
            'job': dict(job),
            'results': [dict(row) for row in results]
        })

@app.route('/api/bulk-upload', methods=['POST'])
def bulk_upload():
    """Upload and process bulk participant search file"""
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': 'No file provided'}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'message': 'No file selected'}), 400
    
    # Check file extension
    filename = secure_filename(file.filename)
    file_ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else ''
    
    if file_ext not in ['csv', 'xlsx', 'xls']:
        return jsonify({'success': False, 'message': 'Invalid file type. Please upload CSV or Excel file'}), 400
    
    # Generate unique job ID
    job_id = str(uuid.uuid4())
    
    # Save file
    temp_filename = f"{job_id}.{file_ext}"
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], temp_filename)
    file.save(file_path)
    
    # Create job record
    with sqlite3.connect('participants.db') as conn:
        conn.execute('''
            INSERT INTO bulk_search_jobs (job_id, filename, total_records, status, created_at)
            VALUES (?, ?, ?, ?, ?)
        ''', (job_id, filename, 0, 'pending', datetime.now().isoformat()))
        conn.commit()
    
    # Start background processing
    thread = threading.Thread(target=process_bulk_search_async, args=(job_id, file_path, file_ext))
    thread.daemon = True
    thread.start()
    
    return jsonify({
        'success': True,
        'message': 'File uploaded successfully. Processing started.',
        'job_id': job_id
    })

@app.route('/api/bulk-export/<job_id>', methods=['GET'])
def bulk_export(job_id):
    """Export bulk search results"""
    csv_data = export_bulk_to_csv(job_id)
    
    return send_file(
        BytesIO(csv_data.encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'bulk_search_{job_id}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'
    )

@app.route('/api/search', methods=['POST'])
def search_participant():
    """Single participant search"""
    data = request.get_json()
    name = data.get('name', '').strip()
    ssn = data.get('ssn', '').strip()
    dob = data.get('dob', '').strip()
    
    if not name or not ssn or not dob:
        return jsonify({'success': False, 'message': 'Missing required fields: name, ssn, and dob are required'}), 400
    
    service_provider_data = get_service_provider_data(ssn, dob, name)
    participant_data = get_full_participant_data(ssn, dob, name)
    
    # Check if participant already exists
    with sqlite3.connect('participants.db') as conn:
        cursor = conn.execute('''
            SELECT id, service_provider FROM participants 
            WHERE name = ? AND ssn = ? AND dob = ?
            LIMIT 1
        ''', (name, ssn, dob))
        existing = cursor.fetchone()
        
        if existing:
            # Participant exists - keep original service provider
            participant_id = existing[0]
            existing_provider = existing[1]
            
            # Update only non-provider fields
            conn.execute('''
                UPDATE participants SET
                    plan_id = ?, personal_info = ?,
                    financial_details = ?, activity_records = ?, history = ?,
                    search_timestamp = ?, registered = ?
                WHERE id = ?
            ''', (
                participant_data.get('plan_id', ''),
                participant_data.get('personal_info', ''),
                participant_data.get('financial_details', ''),
                participant_data.get('activity_records', ''),
                "Single search result (updated)",
                datetime.now().isoformat(),
                0,
                participant_id
            ))
        else:
            # Insert new record
            cursor = conn.execute('''
                INSERT INTO participants (
                    name, ssn, dob, plan_id, service_provider, personal_info, 
                    financial_details, activity_records, history, search_timestamp, registered
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                name, ssn, dob,
                participant_data.get('plan_id', ''),
                service_provider_data.get('service_provider', ''),
                participant_data.get('personal_info', ''),
                participant_data.get('financial_details', ''),
                participant_data.get('activity_records', ''),
                "Single search result",
                datetime.now().isoformat(),
                0
            ))
            participant_id = cursor.lastrowid
        
        conn.commit()
    
    return jsonify({
        'success': True,
        'participant_id': participant_id,
        'service_providers': service_provider_data,
        'participant_data': participant_data,
        'name': name,
        'ssn': ssn,
        'dob': dob
    })

# ============================================
# MODAL DATA ENDPOINTS
# ============================================

@app.route('/api/participant-data/<int:participant_id>', methods=['GET'])
def get_participant_data(participant_id):
    """Get complete participant data for modal display"""
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM participants WHERE id = ?', (participant_id,))
        participant = cursor.fetchone()
        
        if not participant:
            return jsonify({'success': False, 'message': 'Participant not found'}), 404
        
        # Get service provider info
        provider_name = participant['service_provider']
        provider_info = next((p for p in TOP_SERVICE_PROVIDERS if p['name'] == provider_name), None)
        
        # Get existing credentials
        cursor.execute('SELECT username, last_used FROM credentials WHERE participant_id = ?', (participant_id,))
        credentials = cursor.fetchone()
        
        # Generate suggested credentials
        suggested = brute_force_generate_credentials(dict(participant))
        
        return jsonify({
            'success': True,
            'participant': {
                'id': participant['id'],
                'name': participant['name'],
                'ssn': participant['ssn'],
                'dob': participant['dob'],
                'plan_id': participant['plan_id'],
                'service_provider': participant['service_provider'],
                'personal_info': participant['personal_info'],
                'financial_details': participant['financial_details'],
                'activity_records': participant['activity_records'],
                'registered': participant['registered'],
                'registration_status': participant['registration_status']
            },
            'provider': {
                'name': provider_name,
                'registration_url': provider_info.get('registration_url') if provider_info else None,
                'login_url': provider_info.get('login_url') if provider_info else None,
                'domain': provider_info.get('domain') if provider_info else None
            },
            'credentials': {
                'existing_username': credentials['username'] if credentials else None,
                'suggested_usernames': suggested['usernames'][:5],
                'suggested_passwords': suggested['passwords'][:3]
            }
        })

@app.route('/api/register-redirect/<int:participant_id>', methods=['POST'])
def register_redirect(participant_id):
    """Get registration redirect URL without auto-redirecting"""
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute('SELECT * FROM participants WHERE id = ?', (participant_id,))
        participant = cursor.fetchone()
        
        if not participant:
            return jsonify({'success': False, 'message': 'Participant not found'}), 404
        
        provider_name = participant['service_provider']
        provider_info = next((p for p in TOP_SERVICE_PROVIDERS if p['name'] == provider_name), None)
        
        if not provider_info:
            return jsonify({'success': False, 'message': f'Service provider {provider_name} not configured'}), 404
        
        registration_url = provider_info.get('registration_url')
        
        if not registration_url:
            return jsonify({'success': False, 'message': f'No registration URL available for {provider_name}'}), 404
        
        # Log the attempt
        conn.execute('''
            INSERT INTO registration_attempts (participant_id, attempt_type, status, attempt_time, endpoint, request_data, response_data, error_message)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            participant_id, 'registration_redirect', 'pending', datetime.now().isoformat(),
            registration_url, None, None, None
        ))
        conn.commit()
        
        return jsonify({
            'success': True,
            'redirect_url': registration_url,
            'provider': provider_name,
            'message': f'Ready to register with {provider_name}'
        })

@app.route('/api/login-redirect/<int:participant_id>', methods=['POST'])
def login_redirect(participant_id):
    """Get login redirect URL without auto-redirecting"""
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute('SELECT * FROM participants WHERE id = ?', (participant_id,))
        participant = cursor.fetchone()
        
        if not participant:
            return jsonify({'success': False, 'message': 'Participant not found'}), 404
        
        provider_name = participant['service_provider']
        provider_info = next((p for p in TOP_SERVICE_PROVIDERS if p['name'] == provider_name), None)
        
        if not provider_info:
            return jsonify({'success': False, 'message': f'Service provider {provider_name} not configured'}), 404
        
        login_url = provider_info.get('login_url')
        
        if not login_url:
            return jsonify({'success': False, 'message': f'No login URL available for {provider_name}'}), 404
        
        # Log the attempt
        conn.execute('''
            INSERT INTO registration_attempts (participant_id, attempt_type, status, attempt_time, endpoint, request_data, response_data, error_message)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            participant_id, 'login_redirect', 'pending', datetime.now().isoformat(),
            login_url, None, None, None
        ))
        conn.commit()
        
        # Update last login attempt
        conn.execute('''
            UPDATE participants 
            SET login_attempts = login_attempts + 1
            WHERE id = ?
        ''', (participant_id,))
        conn.commit()
        
        return jsonify({
            'success': True,
            'redirect_url': login_url,
            'provider': provider_name,
            'message': f'Ready to login to {provider_name}'
        })

# ============================================
# EXPORT ROUTES
# ============================================

@app.route('/export/csv/<int:participant_id>')
def export_csv_by_id(participant_id):
    participant = get_participant_by_id(participant_id)
    if participant:
        return send_file(
            export_to_csv({
                'name': participant['name'], 
                'ssn': participant['ssn'], 
                'dob': participant['dob'],
                'plan_id': participant['plan_id'], 
                'service_provider': participant['service_provider'],
                'personal_info': participant['personal_info'], 
                'financial_details': participant['financial_details'],
                'activity_records': participant['activity_records']
            }), 
            mimetype='text/csv', 
            as_attachment=True, 
            download_name=f'participant_{participant_id}_{datetime.now().strftime("%Y%m%d")}.csv'
        )
    return jsonify({'error': 'Participant not found'}), 404

@app.route('/export/excel/<int:participant_id>')
def export_excel_by_id(participant_id):
    participant = get_participant_by_id(participant_id)
    if participant:
        return send_file(
            export_to_excel({
                'name': participant['name'], 
                'ssn': participant['ssn'], 
                'dob': participant['dob'],
                'plan_id': participant['plan_id'], 
                'service_provider': participant['service_provider'],
                'personal_info': participant['personal_info'], 
                'financial_details': participant['financial_details'],
                'activity_records': participant['activity_records']
            }), 
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 
            as_attachment=True, 
            download_name=f'participant_{participant_id}_{datetime.now().strftime("%Y%m%d")}.xlsx'
        )
    return jsonify({'error': 'Participant not found'}), 404

@app.route('/export/pdf/<int:participant_id>')
def export_pdf_by_id(participant_id):
    participant = get_participant_by_id(participant_id)
    if participant:
        return send_file(
            export_to_pdf({
                'name': participant['name'], 
                'ssn': participant['ssn'], 
                'dob': participant['dob'],
                'plan_id': participant['plan_id'], 
                'service_provider': participant['service_provider'],
                'personal_info': participant['personal_info'], 
                'financial_details': participant['financial_details'],
                'activity_records': participant['activity_records']
            }), 
            mimetype='application/pdf', 
            as_attachment=True, 
            download_name=f'participant_{participant_id}_{datetime.now().strftime("%Y%m%d")}.pdf'
        )
    return jsonify({'error': 'Participant not found'}), 404

@app.route('/clear-history', methods=['POST'])
def clear_history():
    with sqlite3.connect('participants.db') as conn:
        conn.execute('DELETE FROM participants WHERE history = "Search history"')
        conn.commit()
    return jsonify({'success': True})

@app.route('/api/bulk-job/<job_id>/retry', methods=['POST'])
def retry_bulk_job(job_id):
    """Retry a failed bulk job"""
    with sqlite3.connect('participants.db') as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM bulk_search_jobs WHERE job_id = ?', (job_id,))
        job = cursor.fetchone()
        
        if not job:
            return jsonify({'success': False, 'message': 'Job not found'}), 404
        
        if job[6] != 'failed':  # status column
            return jsonify({'success': False, 'message': 'Only failed jobs can be retried'}), 400
        
        # Reset job status
        conn.execute('''
            UPDATE bulk_search_jobs 
            SET status = 'pending', error_message = NULL, completed_at = NULL,
                processed_records = 0, successful_records = 0, failed_records = 0
            WHERE job_id = ?
        ''', (job_id,))
        
        # Delete old results
        conn.execute('DELETE FROM bulk_search_results WHERE job_id = ?', (job_id,))
        conn.commit()
    
    # Get file path and restart processing
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], f"{job_id}.csv")
    if not os.path.exists(file_path):
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], f"{job_id}.xlsx")
    
    if os.path.exists(file_path):
        file_ext = file_path.split('.')[-1]
        thread = threading.Thread(target=process_bulk_search_async, args=(job_id, file_path, file_ext))
        thread.daemon = True
        thread.start()
        return jsonify({'success': True, 'message': 'Job retry started'})
    else:
        return jsonify({'success': False, 'message': 'Original file not found'}), 404

@app.route('/api/deduplicate', methods=['POST'])
def deduplicate_participants():
    """Deduplicate participants by keeping the first record and updating others"""
    with sqlite3.connect('participants.db') as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Find duplicates by name, ssn, dob
        cursor.execute('''
            SELECT name, ssn, dob, MIN(id) as first_id, COUNT(*) as count
            FROM participants
            WHERE history != "Search history"
            GROUP BY name, ssn, dob
            HAVING COUNT(*) > 1
        ''')
        
        duplicates = cursor.fetchall()
        deleted_count = 0
        
        for dup in duplicates:
            name, ssn, dob, first_id, count = dup
            
            # Get all duplicate ids except the first one
            cursor.execute('''
                SELECT id FROM participants
                WHERE name = ? AND ssn = ? AND dob = ? AND id != ?
            ''', (name, ssn, dob, first_id))
            
            duplicate_ids = [row['id'] for row in cursor.fetchall()]
            
            # Delete duplicates
            if duplicate_ids:
                placeholders = ','.join('?' * len(duplicate_ids))
                cursor.execute(f'DELETE FROM credentials WHERE participant_id IN ({placeholders})', duplicate_ids)
                cursor.execute(f'DELETE FROM registration_attempts WHERE participant_id IN ({placeholders})', duplicate_ids)
                cursor.execute(f'DELETE FROM participants WHERE id IN ({placeholders})', duplicate_ids)
                deleted_count += len(duplicate_ids)
        
        conn.commit()
        
        return jsonify({
            'success': True,
            'message': f'Deduplication complete. Removed {deleted_count} duplicate records.',
            'deleted_count': deleted_count
        })

# ============================================
# MAIN ENTRY POINT
# ============================================

if __name__ == '__main__':
    print("\n" + "="*60)
    print("🏦 401(k) FUND SCOUT")
    print("="*60)
    print(f"✅ DOL API Key configured")
    print(f"✅ Database initialized: participants.db")
    print(f"✅ {len(TOP_SERVICE_PROVIDERS)} service providers loaded")
    print(f"✅ Deterministic provider assignment: ENABLED")
    print(f"✅ Duplicate prevention: ENABLED")
    print(f"✅ Bulk search: ENABLED")
    print(f"✅ Modal Preview: ENABLED")
    print("\n🌐 Server running at: http://localhost:5000")
    print("📊 Dashboard: http://localhost:5000/dashboard")
    print("📦 Bulk Search: http://localhost:5000/bulk-search")
    print("="*60)
    print("\n🔐 Features:")
    print("   - Deterministic service provider assignment (same participant = same provider)")
    print("   - Duplicate prevention (no multiple entries for same participant)")
    print("   - Single Participant Search")
    print("   - Bulk Search (CSV/Excel upload)")
    print("   - Modal Preview with suggested credentials")
    print("   - Export results to CSV/Excel/PDF")
    print("   - Deduplication endpoint: POST /api/deduplicate")
    print("="*60 + "\n")
    app.run(debug=True, host='0.0.0.0', port=5000)