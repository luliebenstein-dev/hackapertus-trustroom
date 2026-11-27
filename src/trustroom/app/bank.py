"""Reads everything the TrustRoom needs from the banking API, as the logged-in customer."""

from __future__ import annotations

import asyncio
import os

import httpx

# The API as seen from this server. In Docker: http://banking-api:8000/api (service name), not localhost.
BANKING_API_URL = os.getenv("BANKING_API_URL", "http://localhost:8000/api").rstrip("/")


class BankError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


async def _get(http: httpx.AsyncClient, path: str, token: str) -> dict:
    response = await http.get(f"{BANKING_API_URL}{path}", headers={"Authorization": f"Bearer {token}"})
    if response.status_code == 401:
        raise BankError(401, "The banking API rejected the access token.")
    response.raise_for_status()
    return response.json()


async def customer_of(token: str) -> dict:
    async with httpx.AsyncClient(timeout=15) as http:
        return await _get(http, "/customer", token)


async def fetch_all(token: str) -> dict:
    """All raw data for one customer. The bookings are paged (max 1000 per call)."""
    async with httpx.AsyncClient(timeout=30) as http:
        keys = ["customer", "accounts", "upcoming", "portfolio", "performance", "performance_3y", "positions",
                "portfolio_transactions", "loans", "system"]
        paths = ["/customer", "/accounts", "/upcoming-payments", "/portfolio", "/portfolio/performance?period=1y",
                 "/portfolio/performance?period=3y", "/portfolio/positions", "/portfolio/transactions", "/loans",
                 "/system/info"]
        results = await asyncio.gather(*[_get(http, p, token) for p in paths])
        raw = dict(zip(keys, results))

        bookings, offset = [], 0
        while True:
            page = await _get(http, f"/bookings?limit=1000&offset={offset}", token)
            bookings += page["items"]
            if len(page["items"]) < 1000:
                break
            offset += 1000
        raw["bookings"] = bookings
    return raw
