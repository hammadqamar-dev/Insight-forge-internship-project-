from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional
from uuid import uuid4

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
SEED_DIR = BASE_DIR / "seed_data"

app = FastAPI(
    title="Global Pay Wallet API",
    description="Complete FastAPI Backend connected to Wallet API Seed Data Package (5,000 Users, 5,773 Wallets, 50,000 Transactions).",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Pydantic Request Schemas ---
class WalletCreate(BaseModel):
    user_id: int = Field(..., gt=0, examples=[1])
    currency: str = Field(default="USD", min_length=3, max_length=10, examples=["USD"])
    wallet_type: str = Field(default="Primary", examples=["Primary"])
    initial_balance: float = Field(default=0.0, ge=0, examples=[250.0])


class AmountRequest(BaseModel):
    amount: float = Field(..., gt=0, examples=[100.0])
    idempotency_key: Optional[str] = Field(default=None)


class TransferRequest(BaseModel):
    sender_wallet_id: int = Field(..., gt=0, examples=[1])
    receiver_wallet_id: int = Field(..., gt=0, examples=[3])
    amount: float = Field(..., gt=0, examples=[50.0])
    idempotency_key: Optional[str] = Field(default=None)


# --- In-Memory Connected Data Stores ---
users: Dict[int, dict] = {}
wallets: Dict[int, dict] = {}
transactions: List[dict] = []
seen_idempotency_keys: set = set()
next_wallet_id = 1


def utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def load_seed_data() -> None:
    global users, wallets, transactions, seen_idempotency_keys, next_wallet_id
    users = {}
    wallets = {}
    transactions = []
    seen_idempotency_keys = set()

    users_path = SEED_DIR / "seed_users.csv"
    wallets_path = SEED_DIR / "seed_wallets.csv"
    txns_path = SEED_DIR / "seed_transactions.csv"

    if users_path.exists():
        df_users = pd.read_csv(users_path)
        for row in df_users.to_dict(orient="records"):
            uid = int(row["user_id"])
            users[uid] = {
                "user_id": uid,
                "full_name": str(row["full_name"]),
                "email": str(row["email"]),
                "phone_number": None if pd.isna(row.get("phone_number")) else str(row["phone_number"]),
                "country": str(row["country"]),
                "is_verified": bool(row.get("is_verified", False)),
                "created_at": str(row.get("created_at", "")),
            }

    if wallets_path.exists():
        df_wallets = pd.read_csv(wallets_path)
        max_wid = 0
        for row in df_wallets.to_dict(orient="records"):
            wid = int(row["wallet_id"])
            max_wid = max(max_wid, wid)
            wallets[wid] = {
                "wallet_id": wid,
                "user_id": int(row["user_id"]),
                "currency": str(row["currency"]).upper(),
                "balance": round(float(row["balance"]), 2),
                "wallet_type": str(row.get("wallet_type", "Primary")),
                "created_at": str(row.get("created_at", "")),
            }
        next_wallet_id = max_wid + 1

    if txns_path.exists():
        df_txns = pd.read_csv(txns_path)
        for row in df_txns.to_dict(orient="records"):
            idem = str(row["idempotency_key"])
            seen_idempotency_keys.add(idem)
            transactions.append(
                {
                    "transaction_id": str(row["transaction_id"]),
                    "idempotency_key": idem,
                    "sender_wallet_id": None if pd.isna(row.get("sender_wallet_id")) else int(row["sender_wallet_id"]),
                    "receiver_wallet_id": None if pd.isna(row.get("receiver_wallet_id")) else int(row["receiver_wallet_id"]),
                    "transaction_type": str(row["transaction_type"]),
                    "amount": round(float(row["amount"]), 2),
                    "status": str(row["status"]),
                    "created_at": str(row.get("created_at", "")),
                }
            )


load_seed_data()


def get_wallet_or_404(wallet_id: int) -> dict:
    wallet = wallets.get(wallet_id)
    if not wallet:
        raise HTTPException(status_code=404, detail=f"Wallet {wallet_id} not found")
    return wallet


def check_idempotency(key: Optional[str]) -> str:
    idem = key.strip() if key else str(uuid4())
    if idem in seen_idempotency_keys:
        raise HTTPException(status_code=409, detail=f"Duplicate idempotency_key: {idem}")
    seen_idempotency_keys.add(idem)
    return idem


# --- API Endpoints ---
@app.get("/", tags=["Health"])
def home():
    return {
        "status": "running",
        "app": "Global Pay Wallet",
        "dataset_connected": True,
        "loaded_counts": {
            "users": len(users),
            "wallets": len(wallets),
            "transactions": len(transactions),
        },
        "docs": "/docs",
    }


@app.post("/seed/reload", tags=["Seed Data"])
def reload_seed():
    load_seed_data()
    return {
        "message": "Seed dataset reloaded successfully",
        "loaded_counts": {
            "users": len(users),
            "wallets": len(wallets),
            "transactions": len(transactions),
        },
    }


@app.get("/users", tags=["Users"])
def list_users(
    country: Optional[str] = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    items = list(users.values())
    if country:
        items = [u for u in items if u["country"].lower() == country.lower()]
    return {"total": len(items), "limit": limit, "offset": offset, "users": items[offset : offset + limit]}


@app.get("/users/{user_id}", tags=["Users"])
def get_user(user_id: int):
    user = users.get(user_id)
    if not user:
        raise HTTPException(status_code=404, detail=f"User {user_id} not found")
    user_wallets = [w for w in wallets.values() if w["user_id"] == user_id]
    return {"user": user, "wallets": user_wallets}


@app.get("/wallets", tags=["Wallets"])
def list_wallets(
    currency: Optional[str] = None,
    user_id: Optional[int] = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    items = list(wallets.values())
    if currency:
        items = [w for w in items if w["currency"].upper() == currency.upper()]
    if user_id is not None:
        items = [w for w in items if w["user_id"] == user_id]
    return {"total": len(items), "limit": limit, "offset": offset, "wallets": items[offset : offset + limit]}


@app.get("/wallets/{wallet_id}", tags=["Wallets"])
def get_wallet(wallet_id: int):
    return get_wallet_or_404(wallet_id)


@app.post("/wallets", status_code=201, tags=["Wallets"])
def create_wallet(payload: WalletCreate):
    global next_wallet_id
    if payload.user_id not in users:
        raise HTTPException(status_code=404, detail=f"User {payload.user_id} not found")

    wid = next_wallet_id
    next_wallet_id += 1
    wallet = {
        "wallet_id": wid,
        "user_id": payload.user_id,
        "currency": payload.currency.upper(),
        "balance": round(payload.initial_balance, 2),
        "wallet_type": payload.wallet_type,
        "created_at": utc_now_str(),
    }
    wallets[wid] = wallet
    return {"message": "Wallet created successfully", "wallet": wallet}


@app.post("/wallets/{wallet_id}/deposit", tags=["Transactions"])
def deposit_funds(wallet_id: int, payload: AmountRequest):
    wallet = get_wallet_or_404(wallet_id)
    idem = check_idempotency(payload.idempotency_key)
    wallet["balance"] = round(wallet["balance"] + payload.amount, 2)
    tx = {
        "transaction_id": str(uuid4()),
        "idempotency_key": idem,
        "sender_wallet_id": None,
        "receiver_wallet_id": wallet_id,
        "transaction_type": "Deposit",
        "amount": round(payload.amount, 2),
        "status": "Completed",
        "created_at": utc_now_str(),
    }
    transactions.insert(0, tx)
    return {"message": "Deposit completed", "wallet": wallet, "transaction": tx}


@app.post("/wallets/{wallet_id}/withdraw", tags=["Transactions"])
def withdraw_funds(wallet_id: int, payload: AmountRequest):
    wallet = get_wallet_or_404(wallet_id)
    if wallet["balance"] < payload.amount:
        raise HTTPException(status_code=400, detail="Insufficient balance")
    idem = check_idempotency(payload.idempotency_key)
    wallet["balance"] = round(wallet["balance"] - payload.amount, 2)
    tx = {
        "transaction_id": str(uuid4()),
        "idempotency_key": idem,
        "sender_wallet_id": wallet_id,
        "receiver_wallet_id": None,
        "transaction_type": "Withdrawal",
        "amount": round(payload.amount, 2),
        "status": "Completed",
        "created_at": utc_now_str(),
    }
    transactions.insert(0, tx)
    return {"message": "Withdrawal completed", "wallet": wallet, "transaction": tx}


@app.post("/transfers", tags=["Transactions"])
def transfer_funds(payload: TransferRequest):
    if payload.sender_wallet_id == payload.receiver_wallet_id:
        raise HTTPException(status_code=400, detail="Sender and receiver wallet IDs must be different")
    sender = get_wallet_or_404(payload.sender_wallet_id)
    receiver = get_wallet_or_404(payload.receiver_wallet_id)
    if sender["currency"] != receiver["currency"]:
        raise HTTPException(
            status_code=400,
            detail=f"Currency mismatch ({sender['currency']} vs {receiver['currency']})",
        )
    if sender["balance"] < payload.amount:
        raise HTTPException(status_code=400, detail="Insufficient sender balance")
    idem = check_idempotency(payload.idempotency_key)
    sender["balance"] = round(sender["balance"] - payload.amount, 2)
    receiver["balance"] = round(receiver["balance"] + payload.amount, 2)
    tx = {
        "transaction_id": str(uuid4()),
        "idempotency_key": idem,
        "sender_wallet_id": payload.sender_wallet_id,
        "receiver_wallet_id": payload.receiver_wallet_id,
        "transaction_type": "Transfer",
        "amount": round(payload.amount, 2),
        "status": "Completed",
        "created_at": utc_now_str(),
    }
    transactions.insert(0, tx)
    return {
        "message": "Transfer completed",
        "sender_balance": sender["balance"],
        "receiver_balance": receiver["balance"],
        "transaction": tx,
    }


@app.get("/transactions", tags=["Transactions"])
def list_transactions(
    wallet_id: Optional[int] = None,
    transaction_type: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    items = transactions
    if wallet_id is not None:
        items = [
            t
            for t in items
            if t.get("sender_wallet_id") == wallet_id or t.get("receiver_wallet_id") == wallet_id
        ]
    if transaction_type:
        items = [t for t in items if t["transaction_type"].lower() == transaction_type.lower()]
    if status:
        items = [t for t in items if t["status"].lower() == status.lower()]
    return {
        "total": len(items),
        "limit": limit,
        "offset": offset,
        "transactions": items[offset : offset + limit],
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
