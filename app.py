import os
import json
import asyncio
import threading
from flask import Flask, render_template, request, jsonify
from telethon import TelegramClient, functions, types
from datetime import datetime, timedelta, timezone

app = Flask(__name__)

# --- Configuration ---
API_ID = "22925867"
API_HASH = "e13dec18446665a4490e710994a69adf"
SESSION_PATH = 'data/web_session'
ACCOUNTS_FILE = 'data/accounts.json'
TARGET_GROUP = "https://t.me/MEXCVN_Community" # Cố định theo yêu cầu

# --- Async Helpers ---
loop = asyncio.new_event_loop()

def start_background_loop(loop):
    asyncio.set_event_loop(loop)
    loop.run_forever()

# Chạy loop trong thread riêng
threading.Thread(target=start_background_loop, args=(loop,), daemon=True).start()

def run_async(coro):
    future = asyncio.run_coroutine_threadsafe(coro, loop)
    return future.result()

# --- Telethon Client ---
client = None

def get_client():
    global client
    if client is None:
        if not API_ID or not API_HASH:
            raise Exception("Thiếu API_ID hoặc API_HASH.")
        client = TelegramClient(SESSION_PATH, int(API_ID), API_HASH, loop=loop)
    return client

async def run_audit_logic(target_usernames, start_date_str, start_hour, end_date_str, end_hour):
    c = get_client()
    if not c.is_connected():
        await c.connect()
    
    # Chuyển đổi thời gian sang UTC
    start_dt = datetime.strptime(start_date_str, "%Y-%m-%d").replace(hour=start_hour, minute=0, second=0, tzinfo=timezone.utc) - timedelta(hours=7)
    end_dt = datetime.strptime(end_date_str, "%Y-%m-%d").replace(hour=end_hour, minute=0, second=0, tzinfo=timezone.utc) - timedelta(hours=7)

    results = {u.lower(): 0 for u in target_usernames}
    print(f"[*] Bat dau quet nhom: {TARGET_GROUP}")
    print(f"[*] Khoang thoi gian (UTC): {start_dt} den {end_dt}")
    print(f"[*] Danh sach account: {target_usernames}")
    
    try:
        entity = await c.get_entity(TARGET_GROUP)
        count = 0
        async for message in c.iter_messages(entity, offset_date=end_dt + timedelta(seconds=1), limit=5000):
            count += 1
            if message.date < start_dt:
                print(f"[!] Da den tin nhan cu hon start_dt ({message.date}). Dung quet.")
                break
            if message.date > end_dt:
                continue
            
            sender = await message.get_sender()
            if not sender: continue
            
            uname = (sender.username or "").lower()
            if uname in results:
                results[uname] += 1
                print(f"[+] Tim thay tin nhan tu @{uname} luc {message.date}")
        
        print(f"[*] Da quet xong {count} tin nhan. Ket qua: {results}")
        return {"results": results}
    except Exception as e:
        return {"error": str(e)}

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/accounts')
def get_accounts():
    if os.path.exists(ACCOUNTS_FILE):
        with open(ACCOUNTS_FILE, 'r', encoding='utf-8') as f:
            return jsonify(json.load(f))
    return jsonify([])

@app.route('/api/check_auth')
def check_auth():
    c = get_client()
    async def task():
        if not c.is_connected(): await c.connect()
        return await c.is_user_authorized()
    authorized = run_async(task())
    return jsonify({"authorized": authorized})

@app.route('/api/send_code', methods=['POST'])
def send_code():
    phone = request.json.get('phone')
    if not phone:
        return jsonify({"error": "Vui lòng nhập số điện thoại"}), 400
    
    c = get_client()
    async def task():
        try:
            if not c.is_connected():
                await c.connect()
            result = await c.send_code_request(phone)
            return {"phone_code_hash": result.phone_code_hash}
        except Exception as e:
            print(f"[LOI] send_code fail: {str(e)}")
            return {"error": str(e)}
            
    res = run_async(task())
    if "error" in res:
        return jsonify(res), 500
    return jsonify(res)

@app.route('/api/login', methods=['POST'])
def login():
    phone = request.json.get('phone')
    code = request.json.get('code')
    code_hash = request.json.get('phone_code_hash')
    password = request.json.get('password')
    
    c = get_client()
    async def task():
        try:
            if password:
                await c.sign_in(password=password)
            else:
                await c.sign_in(phone, code, phone_code_hash=code_hash)
            return {"success": True}
        except Exception as e:
            err_str = str(e)
            if "password is required" in err_str.lower() or "SessionPasswordNeededError" in err_str:
                return {"success": False, "error": "PASSWORD_REQUIRED"}
            return {"success": False, "error": err_str}
    res = run_async(task())
    return jsonify(res)

@app.route('/api/audit', methods=['POST'])
def audit():
    req = request.json
    res = run_async(run_audit_logic(
        req.get('usernames', []),
        req.get('start_date'),
        int(req.get('start_hour', 0)),
        req.get('end_date'),
        int(req.get('end_hour', 23))
    ))
    return jsonify(res)

if __name__ == '__main__':
    # Đảm bảo thư mục data tồn tại
    os.makedirs('data', exist_ok=True)
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=True, host='0.0.0.0', port=port)
