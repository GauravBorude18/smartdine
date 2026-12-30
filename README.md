# SmartDine – QR-Based Restaurant Ordering & Management System

Full-stack restaurant ordering, kitchen display (KDS), customer loyalty & repeat-order discount, and GST billing platform built with **Django + DRF + Django Channels + MySQL + Redis + JWT** and **React.js + Vite + Tailwind CSS**.

---

## Local Windows Setup (Phase 1)

### Option A: Docker Compose (Recommended for MySQL + Redis)
1. Start **MySQL 8.0** and **Redis 7** from `C:\Users\borud\.gemini\antigravity\scratch\smartdine`:
   ```powershell
   docker compose up -d
   ```
2. Set up the Django backend in a Python virtual environment:
   ```powershell
   cd backend
   copy .env.example .env
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python manage.py makemigrations
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py runserver
   ```
3. Set up the React frontend (requires Node.js 18+):
   ```powershell
   cd ..\frontend
   copy .env.example .env
   npm install
   npm run dev
   ```

### Option B: Non-Docker Windows Alternative
- **MySQL:** Install MySQL Community Server 8.0 (or Laragon/XAMPP), then create the database:
  ```sql
  CREATE DATABASE smartdine_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  CREATE USER 'smartdine_user'@'localhost' IDENTIFIED BY 'smartdine_pass';
  GRANT ALL PRIVILEGES ON smartdine_db.* TO 'smartdine_user'@'localhost';
  FLUSH PRIVILEGES;
  ```
- **Redis:** Install **Memurai** (native Windows Redis-compatible service) or run Redis inside **WSL2** (`sudo service redis-server start`) on port `6379`. (For quick single-process smoke tests only, you can set `USE_IN_MEMORY_CHANNELS=True` in `backend/.env`.)

---

## Running Backend Unit Tests (Isolated)
```powershell
cd backend
.\venv\Scripts\Activate.ps1
python manage.py test --settings=config.settings.test
```
