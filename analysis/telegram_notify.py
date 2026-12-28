"""Telegram messages for the proposed-dams watch (tab 6).

Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from the environment (GitHub Secrets).
Without them nothing is sent and the run goes on. Every message says it is an automatic alert.
  send_alerts(alerts, initial, page): one photo message per alert; on the first run one summary message.
  python3 analysis/telegram_notify.py --test   sends one test message.
"""
import os, sys, json

API = "https://api.telegram.org/bot{token}/{method}"
HEAD = "تنبيه آلي – منصة رصد الأنهار الإثيوبية"
TYPE_AR = {"bare ground or built": "أرض اتعرّت أو مباني", "trees cleared": "شجر اتشال",
           "new water": "مية جديدة", "radar change": "تغير في الرادار (يراجع بالعين)"}


def _creds():
    t, c = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    return (t, c) if t and c else (None, None)


def _post(method, data, files=None):
    import requests
    token, _ = _creds()
    r = requests.post(API.format(token=token, method=method), data=data, files=files, timeout=60)
    ok = r.status_code == 200 and r.json().get("ok")
    if not ok:   # never print the token or the full URL
        print(f"   telegram {method}: HTTP {r.status_code} {r.text[:200]}")
    return ok


def caption(a, page):
    lines = [HEAD, "",
             f"السد المقترح: {a['dam']} ({a['basin']})",
             f"نوع التغير: {TYPE_AR.get(a['type'], a['type'])}" + (" – المساحة اتضاعفت" if a.get("grown") else ""),
             f"المساحة: {a['area_ha']:.1f} هكتار · على بعد {a['dist_km']:.1f} كم من نقطة السد",
             f"أول رصد: {a['first_seen']} · اتأكد: {a['confirmed']}",
             f"قبل: {a['baseline'][0]} إلى {a['baseline'][1]}",
             f"المصدر: {a.get('source', 'Google Earth Engine')}",
             f"https://www.google.com/maps/search/?api=1&query={a['lat']},{a['lon']}",
             f"{page}#{a['id']}"]
    return "\n".join(lines)[:1024]


def send_alerts(alerts, initial, page, first_dams=0, source=None):
    """initial: one summary for the dams on their first run (first_dams of them), sent even when nothing was
    found, so that the start of the watch is visible; otherwise one photo message per alert, none if no alert."""
    token, chat = _creds()
    if not token:
        print("   telegram: no TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID secret, nothing sent"); return
    if not alerts and not (initial and first_dams):
        return
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if initial:   # first run: one summary, not one message per old change
        by = {}
        for a in alerts:
            by.setdefault(a["dam"], []).append(a)
        src = source or (alerts[0].get("source") if alerts else "Google Earth Engine")
        txt = [HEAD, "", f"أول تشغيل ({src}) على {first_dams} سد مقترح: {len(alerts)} تغير مؤكد في آخر 90 يوم"
                         + (f" حوالين {len(by)} سد." if alerts else "، يعني مفيش تغير اتأكد بمشاهدتين."), ""]
        for dam, L in sorted(by.items(), key=lambda x: -len(x[1])):
            txt.append(f"• {dam}: {len(L)} ({sum(a['area_ha'] for a in L):.1f} هكتار)")
        txt += ["", page]
        if _post("sendMessage", {"chat_id": chat, "text": "\n".join(txt)[:4000], "disable_web_page_preview": "true"}):
            for a in alerts:
                a["sent"] = True
        return
    for a in alerts:
        cap = caption(a, page)
        if a.get("img") and os.path.exists(os.path.join(root, a["img"])):
            with open(os.path.join(root, a["img"]), "rb") as f:
                ok = _post("sendPhoto", {"chat_id": chat, "caption": cap}, {"photo": f})
        else:
            ok = _post("sendMessage", {"chat_id": chat, "text": cap, "disable_web_page_preview": "true"})
        a["sent"] = bool(ok)


if __name__ == "__main__":
    if "--test" in sys.argv:
        token, chat = _creds()
        if not token:
            print("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set"); sys.exit(1)
        ok = _post("sendMessage", {"chat_id": chat, "text": HEAD + "\n\nرسالة تجريبية: البوت متوصل والرصد الليلي هيبعت هنا."})
        print("test message sent" if ok else "test message failed")
        if not ok:   # show which chats have messaged this bot, so the right TELEGRAM_CHAT_ID can be set
            import requests
            r = requests.get(API.format(token=token, method="getMe"), timeout=30).json()
            print("bot:", "@" + r.get("result", {}).get("username", "?"))
            u = requests.get(API.format(token=token, method="getUpdates"), timeout=30).json()
            seen = {}
            for x in u.get("result", []):
                m = x.get("message") or x.get("my_chat_member") or {}
                c = m.get("chat") or {}
                if c.get("id") is not None:
                    seen[c["id"]] = c.get("type")
            print("chats that wrote to this bot:", seen or "none yet (press Start in the bot and send a message)")
            print("TELEGRAM_CHAT_ID length:", len(chat.strip()), "digits ok:", chat.strip().lstrip("-").isdigit())
        sys.exit(0 if ok else 1)
