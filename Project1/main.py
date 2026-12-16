# Global Pay Wallet API (Connected to Seed Dataset)

Complete FastAPI project connected to the Wallet API Seed Data Package (`seed_users.csv`, `seed_wallets.csv`, `seed_transactions.csv`) and `schema.sql`.

## How to Run in VS Code

1. Extract this ZIP folder and open the `Global_Pay_Wallet_Project` folder in VS Code (`File > Open Folder`).
2. Open Terminal (`Ctrl + ~`) and run:
   ```powershell
   pip install -r requirements.txt
   uvicorn main:app --reload
   ```
   *(Or double-click `run_server.bat` on Windows).*
3. Open `http://127.0.0.1:8000/docs` in your browser to test all APIs.
