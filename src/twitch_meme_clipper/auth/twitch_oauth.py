import base64
import hashlib
import secrets

import httpx
from pydantic import BaseModel, Field


def generate_pkce_pair() -> tuple[str, str]:
    verifier_bytes = secrets.token_bytes(32)
    code_verifier = base64.urlsafe_b64encode(verifier_bytes).rstrip(b"=").decode("ascii")
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return code_verifier, code_challenge


def build_authorize_url(client_id: str, redirect_uri: str, state: str, code_challenge: str, scopes: list[str] | None = None) -> str:
    if scopes is None:
        scopes = ["editor:manage:clips"]
    scope_str = "+".join(scopes)
    return (
        f"https://id.twitch.tv/oauth2/authorize"
        f"?client_id={client_id}"
        f"&redirect_uri={redirect_uri}"
        f"&response_type=code"
        f"&scope={scope_str}"
        f"&state={state}"
        f"&code_challenge={code_challenge}"
        f"&code_challenge_method=S256"
    )


class TokenInfo(BaseModel):
    access_token: str
    refresh_token: str | None = None
    expires_in: int = 0
    scope: list[str] = Field(default_factory=list)
    user_id: str = ""
    client_id: str = ""


def exchange_code_for_token(
    client_id: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    client_secret: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> TokenInfo:
    data = {
        "client_id": client_id,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
    }
    if client_secret:
        data["client_secret"] = client_secret

    client = httpx.Client(transport=transport) if transport else httpx.Client()
    try:
        resp = client.post("https://id.twitch.tv/oauth2/token", data=data)
        if resp.is_error:
            raise httpx.HTTPStatusError(
                f"Twitch OAuth token error ({resp.status_code}): {resp.text}",
                request=resp.request,
                response=resp,
            )
        res_json = resp.json()
        return TokenInfo(
            access_token=res_json.get("access_token", ""),
            refresh_token=res_json.get("refresh_token"),
            expires_in=res_json.get("expires_in", 0),
            scope=res_json.get("scope", []),
        )
    finally:
        client.close()


def validate_token(access_token: str, transport: httpx.BaseTransport | None = None) -> dict:
    headers = {"Authorization": f"OAuth {access_token}"}
    client = httpx.Client(transport=transport) if transport else httpx.Client()
    try:
        resp = client.get("https://id.twitch.tv/oauth2/validate", headers=headers)
        resp.raise_for_status()
        return resp.json()
    finally:
        client.close()


def refresh_access_token(
    client_id: str,
    refresh_token: str,
    client_secret: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> TokenInfo:
    data = {
        "client_id": client_id,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    if client_secret:
        data["client_secret"] = client_secret

    client = httpx.Client(transport=transport) if transport else httpx.Client()
    try:
        resp = client.post("https://id.twitch.tv/oauth2/token", data=data)
        if resp.is_error:
            raise httpx.HTTPStatusError(
                f"Twitch OAuth token error ({resp.status_code}): {resp.text}",
                request=resp.request,
                response=resp,
            )
        res_json = resp.json()
        return TokenInfo(
            access_token=res_json.get("access_token", ""),
            refresh_token=res_json.get("refresh_token", refresh_token),
            expires_in=res_json.get("expires_in", 0),
            scope=res_json.get("scope", []),
        )
    finally:
        client.close()
