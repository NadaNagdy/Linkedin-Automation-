"""Access token for the LinkedIn poster.

A LinkedIn access token lives 60 days, so a hard coded token always breaks the
automation eventually. When the app's refresh credentials are present we mint a
fresh access token on every run instead, and fall back to the stored token only
when that is not possible.

Secrets used, all optional except one of them:
    LINKEDIN_REFRESH_TOKEN, LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET  -> mint a new token
    LINKEDIN_ACCESS_TOKEN                                               -> a token passed in
    LINKEDIN_TOKEN                                                      -> the older secret name
"""

import os

import requests

TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"


def _refresh_access_token():
    refresh_token = (os.getenv("LINKEDIN_REFRESH_TOKEN") or "").strip()
    client_id = (os.getenv("LINKEDIN_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("LINKEDIN_CLIENT_SECRET") or "").strip()
    if not (refresh_token and client_id and client_secret):
        return None
    try:
        response = requests.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": client_id,
                "client_secret": client_secret,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=30,
        )
        if response.status_code == 200:
            payload = response.json()
            token = (payload.get("access_token") or "").strip()
            if token:
                print(f"🔄 Minted a fresh access token ({payload.get('expires_in')}s).")
                if payload.get("refresh_token") and payload["refresh_token"] != refresh_token:
                    print("ℹ️ LinkedIn returned a new refresh token: update LINKEDIN_REFRESH_TOKEN.")
                return token
        print(f"⚠️ Refresh failed: {response.status_code} {response.text[:200]}")
    except Exception as e:
        print(f"⚠️ Refresh error: {e}")
    return None


def get_access_token():
    """A usable access token, or None."""
    token = _refresh_access_token()
    if token:
        return token
    for name in ("LINKEDIN_ACCESS_TOKEN", "LINKEDIN_TOKEN"):
        value = (os.getenv(name) or "").strip()
        if value:
            return value
    return None
