"""Local quota namespaces. No credentials or raw account identifiers are persisted."""
import base64
import hashlib
import json
import os
from pathlib import Path


def _scope(account, user="", plan=""):
    if not isinstance(account, str) or not account.strip():
        return None
    if not isinstance(user, str) or not isinstance(plan, str):
        return None
    key = json.dumps(["quota-pulse-v1", account, user, plan.casefold()]).encode()
    return hashlib.sha256(key).hexdigest()


def snapshot_scope(snapshot):
    """Only import records explicitly attributed to the same identity and plan."""
    return snapshot.get("scope") or _scope(snapshot.get("account_id"),
                                            snapshot.get("user_id", ""),
                                            snapshot.get("plan_type", ""))


def login_state(*, owner=False):
    """Include the file generation to detect A → B → A during a live request."""
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    try:
        with (home / "auth.json").open(encoding="utf-8-sig") as stream:
            stat = os.fstat(stream.fileno())
            auth = json.load(stream)
        if auth.get("auth_mode") == "apikey":
            return None, None
        tokens = auth["tokens"]
        account = tokens["account_id"]
        user = plan = ""
        # These local ID-token hints partition shared workspaces and plans.
        # They are never used for authentication or to infer unlimited quota.
        if tokens.get("id_token"):
            _, payload, _ = tokens["id_token"].split(".")
            claims = json.loads(base64.urlsafe_b64decode(payload+"="*(-len(payload)%4)))
            info = claims.get("https://api.openai.com/auth") or {}
            if info.get("chatgpt_account_id", account) != account:
                return None, None
            user = info.get("chatgpt_user_id") or info.get("user_id") or claims.get("sub", "")
            plan = info.get("chatgpt_plan_type") or ""
        if owner:
            return (account, user) if user and _scope(account, user, plan) else (None, None)
        return _scope(account, user, plan), (stat.st_ino, stat.st_mtime_ns, stat.st_size)
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        return None, None


def current_scope() -> str | None:
    return login_state()[0]
