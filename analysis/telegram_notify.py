"""Telegram messages for the proposed-dams watch (tab 6).

Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from the environment (GitHub Secrets). TELEGRAM_CHAT_ID may hold
several chats separated by commas (a person, a group, a channel such as @name or -100...); each gets every message.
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


def _chats():
    _, c = _creds()
    return [x.strip() for x in (c or "").split(",") if x.strip()]


def _post(method, data, files=None):
    import requests
    token, _ = _creds()
    r = requests.post(API.format(token=token, method=method), data=data, files=files, timeout=60)
    ok = r.status_code == 200 and r.json().get("ok")
    if not ok:   # never print the token or the full URL
        print(f"   telegram {method} to chat {str(data.get('chat_id'))[-4:]}: HTTP {r.status_code} {r.text[:200]}")
    return ok


def _send(method, data, photo_path=None):
    """Send to every chat in TELEGRAM_CHAT_ID; True if at least one got it."""
    ok_any = False
    for chat in _chats():
        d = dict(data, chat_id=chat)
        if photo_path:
            with open(photo_path, "rb") as f:
                ok = _post(method, d, {"photo": f})
        else:
            ok = _post(method, d)
        ok_any = ok_any or bool(ok)
    return ok_any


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
        if _send("sendMessage", {"text": "\n".join(txt)[:4000], "disable_web_page_preview": "true"}):
            for a in alerts:
                a["sent"] = True
        return
    for a in alerts:
        cap = caption(a, page)
        if a.get("img") and os.path.exists(os.path.join(root, a["img"])):
            ok = _send("sendPhoto", {"caption": cap}, os.path.join(root, a["img"]))
        else:
            ok = _send("sendMessage", {"text": cap, "disable_web_page_preview": "true"})
        a["sent"] = bool(ok)


if __name__ == "__main__":
    if "--test" in sys.argv:
        token, chat = _creds()
        if not token:
            print("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set"); sys.exit(1)
        allok = True
        for c in _chats():
            ok = _post("sendMessage", {"chat_id": c, "text": HEAD + "\n\nرسالة تجريبية: البوت متوصل والرصد الليلي هيبعت هنا."})
            print(f"test message to chat ...{c[-4:]}:", "sent" if ok else "failed"); allok = allok and ok
        # list the chats this bot can see (people who pressed Start, groups and channels it was added to),
        # so that the right TELEGRAM_CHAT_ID can be set
        import requests
        r = requests.get(API.format(token=token, method="getMe"), timeout=30).json()
        print("bot:", "@" + r.get("result", {}).get("username", "?"))
        u = requests.get(API.format(token=token, method="getUpdates"), timeout=30).json()
        seen = {}
        for x in u.get("result", []):
            for k in ("message", "channel_post", "my_chat_member", "edited_message"):
                c = (x.get(k) or {}).get("chat") or {}
                if c.get("id") is not None:
                    seen[c["id"]] = f"{c.get('type')}: {c.get('title') or 'private chat'}"
        print("chats this bot has seen:", seen or "none yet (press Start in the bot, or add it to the group/channel and post there)")
        # tell the people already receiving alerts which groups and channels the bot was added to,
        # with the number to add to the TELEGRAM_CHAT_ID secret (so nobody has to open the run log)
        known = set(_chats())
        new = {k: v for k, v in seen.items() if str(k) not in known and not v.startswith("private")}
        if new:
            lines = "\n".join(f"• {v.split(': ', 1)[1]} ({v.split(':')[0]}): {k}" for k, v in new.items())
            msg = ("البوت اتضاف للجروبات أو القنوات دي، ولسه مش بيبعت لها:\n" + lines +
                   "\n\nعشان يبعت لها، ضيف رقمها في الـ Secret اسمه TELEGRAM_CHAT_ID بعد فاصلة، مثلاً:\n"
                   + ",".join(sorted(known)) + "," + str(next(iter(new))))
        else:
            msg = ("ملقيتش أي جروب أو قناة جديدة البوت اتضاف لها في آخر 24 ساعة.\n"
                   "اكتب في الجروب: /start@ETHDAMBot وبعدين اطلب الاختبار تاني.")
        for c in known:
            _post("sendMessage", {"chat_id": c, "text": HEAD + "\n\n" + msg})
        sys.exit(0 if allok else 1)
