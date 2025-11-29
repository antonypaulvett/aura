import zmq
import json
import os
import time
import traceback
import hmac
import hashlib

from gemini_handler import ask_gemini
from voice_processor import run_command_if_present, speak

ZMQ_BIND = "tcp://127.0.0.1:5555"
MAX_SKEW_SECONDS = 30

IPC_SECRET = os.environ.get("AURA_IPC_SECRET")
IPC_SECRET_BYTES = IPC_SECRET.encode() if IPC_SECRET else None

def canonicalize(payload):
    return json.dumps(payload, separators=(",", ":"), sort_keys=True)

def verify_message(msg_text):
    try:
        obj = json.loads(msg_text)
    except Exception as e:
        return None, f"invalid_json:{e}"
    payload = obj.get("payload")
    ts = obj.get("ts")
    mac = obj.get("mac")
    if payload is None or ts is None or mac is None:
        return None, "missing_fields"
    try:
        ts_int = int(ts)
    except Exception:
        return None, "invalid_ts"
    now = int(time.time())
    if abs(now - ts_int) > MAX_SKEW_SECONDS:
        return None, "ts_out_of_range"
    if not IPC_SECRET_BYTES:
        return None, "no_ipc_secret"
    try:
        canonical = canonicalize(payload)
        data_for_mac = (canonical + "|" + str(ts_int)).encode()
    except Exception as e:
        return None, f"canonicalize_failed:{e}"
    expected = hmac.new(IPC_SECRET_BYTES, data_for_mac, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, mac):
        return None, "mac_mismatch"
    return payload, None

def main():
    ctx = zmq.Context()
    sock = ctx.socket(zmq.REP)
    sock.bind(ZMQ_BIND)
    print(f"Python service started, ZMQ bound to {ZMQ_BIND}")

    while True:
        try:
            msg = sock.recv_string()
            print("Received (trunc):", msg[:400])
            payload, err = verify_message(msg)
            if err:
                sock.send_string(json.dumps({"error": "auth_failed", "detail": err}))
                continue
            typ = payload.get("type")
            if typ == "chat":
                user_text = payload.get("text", "")
                try:
                    reply_text, command = ask_gemini(user_text)
                except Exception as e:
                    print("ask_gemini error:", e)
                    traceback.print_exc()
                    reply_text, command = ("(assistant error)", None)
                try:
                    speak(reply_text)
                except Exception:
                    pass
                resp = {"reply": reply_text, "command": command}
                sock.send_string(json.dumps(resp))

            elif typ == "execute":
                cmd = payload.get("command")
                try:
                    result = run_command_if_present(cmd)
                except Exception as e:
                    result = {"status": "failed", "reason": str(e)}
                sock.send_string(json.dumps({"executed": result}))
            else:
                sock.send_string(json.dumps({"error": "unknown_type", "type": typ}))
        except KeyboardInterrupt:
            break
        except Exception as e:
            print("Service loop exception:", e)
            traceback.print_exc()
            try:
                sock.send_string(json.dumps({"error": "exception", "detail": str(e)}))
            except Exception:
                pass
            time.sleep(0.1)

if __name__ == "__main__":
    main()
