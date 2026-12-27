"""One session-local snapshot for the WinForms tray, without polling a CLI."""
import json
import mmap
import struct
import time
from pulse_runtime import thread_url


class TrayBridge:
    # WinForms reads an even revision at 0 before and after copying the JSON.
    # Offset 4 is the length. Byte 8 requests a refresh, byte 9 echoes the
    # low revision byte once the tray has installed its icon. Byte 10 is
    # a one-shot show (1) or hide (2) command, independent of refresh.
    SIZE = 1024

    def __init__(self, stop_name):
        self.buffer = mmap.mmap(-1, self.SIZE, tagname=stop_name+"-Quota")
        self.revision = 0
        self.last_request = 0

    def refresh_requested(self):
        count = self.buffer[8]
        if self.last_request == count:
            return False
        self.last_request = count
        return True

    def visibility_request(self):
        command = self.buffer[10]
        if command:
            self.buffer[10] = 0
        return {1: True, 2: False}.get(command)

    def publish(self, status):
        # No account identifiers, reset-card details or raw service responses.
        data = status or {}
        fields = ("five_hour", "weekly", "five_hour_reset", "weekly_reset",
                  "weekly_unlimited", "weekly_present", "error", "observed", "plan_type", "logo", "theme")
        payload = {key: data.get(key) for key in fields}
        payload["pet_visible"] = data.get("pet_visible", True)
        if data.get("context_notice"):
            notice = data["context_notice"]
            payload["context_notice"] = {k:notice[k] for k in
                ("at","count","chat","left","usage","estimate") if k in notice}
            # Only a validated local Codex thread may be a click destination.
            try:
                payload["context_notice"]["target"] = thread_url(notice.get("thread_id", ""))
            except (ValueError, TypeError):
                pass
        raw = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode("ascii")
        if len(raw)>self.SIZE-12 and "context_notice" in payload:
            payload["context_notice"].pop("chat",None)
            raw = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode("ascii")
        if len(raw) > self.SIZE-12:
            raise ValueError("Invalid quota snapshot size")
        struct.pack_into("<I", self.buffer, 0, self.revision+1)
        struct.pack_into("<I", self.buffer, 4, len(raw))
        self.buffer[12:12+len(raw)] = raw
        self.revision += 2
        struct.pack_into("<I", self.buffer, 0, self.revision)


def displayed(status, manual=False, now=None):
    """Mask expired readings; the weekly preference never changes stored data."""
    now = time.time() if now is None else now
    values = dict(status or {})
    for key in ("five_hour","weekly"):
        reset = values.get(key+"_reset")
        if reset and reset <= now:
            values[key] = values[key+"_reset"] = None
    if manual and values.get("weekly_present") is False and values.get("five_hour") is not None:
        values["weekly_unlimited"] = True
    return values
