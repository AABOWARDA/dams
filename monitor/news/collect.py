#!/usr/bin/env python3
"""Collect multilingual news about dams in Ethiopia, classify it, and register the sites it names.

Sources (all free, no key): GDELT GKG raw files (65 machine-translated languages, with place
coordinates), the GDELT DOC API, and the RSS feeds listed in feeds.json.
Only headlines, links and extracted names are stored, never article text.

  python monitor/news/collect.py [--hours N]     normal run (continues from the last one)
  python monitor/news/collect.py --selftest      checks the logic offline
"""
import argparse, collections, concurrent.futures as cf, csv, datetime as dt, hashlib, html, io, json
import os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request, urllib.robotparser, zipfile
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "data", "news")
UA = "Mozilla/5.0 (compatible; ethiopia-dams-news/1.0; +https://github.com/AABOWARDA/dams)"
KEEP_MAIN, KEEP_MENTION, MAX_CATCHUP_H = 400, 21, 96   # main news kept for more than a year
UTC = dt.timezone.utc


# ---------------------------------------------------------------- text
def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("ـ", "")
    s = re.sub("[أإآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    s = s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    return re.sub(r"\s+", " ", re.sub(r"[-‐-–_'’`\"“”]", " ", s)).strip().lower()


CJK = re.compile(r"[一-鿿]")


def term(t):
    """Regex for one term: whole word, with Arabic/Amharic/Hebrew one-letter prefixes allowed."""
    n = norm(t)
    e = re.escape(n)
    if CJK.search(n):
        return e
    if re.match(r"[؀-ۿ]", n):
        return r"(?<!\w)(?:[وفبلك]|ال|وال|بال|لل|فال){0,1}" + e + r"(?!\w)"
    if re.match(r"[ሀ-፿]", n):
        return r"(?<!\w)[የበለከ]?" + e
    return r"(?<!\w)" + e + r"(?!\w)"


def rx(terms):
    return re.compile("|".join(term(t) for t in sorted(terms, key=len, reverse=True))) if terms else None


def stems(*words):
    """Regex matching words by prefix."""
    return re.compile("|".join((re.escape(norm(w)) if CJK.search(w) else
                                r"(?<!\w)(?:[وفبلك]|ال|وال|بال|لل|[የበለከ])?" + re.escape(norm(w)))
                               for w in words))


DAMWORD = (r"(?:dams?|hydro(?:power|electric\w*|électri\w*|elektri\w*)?|reservoirs?|barrages?|presas?|embalses?|diga|dighe|staudamm\w*|damm|baraj\w*|"
           r"barragem|bendungan|plotin\w*|irrigation project)")
DAM_T = re.compile(r"(?<!\w)" + DAMWORD + r"(?!\w)|(?<!\w)(?:ال|ل|ب|و|بال|لل|وال)?(?:سد|سدود|سدا|السدود)(?!\w)|"
                   r"ግድብ|ግድቦች|大坝|水坝|水电站|水库|大壩|плотин|гэс(?!\w)|(?<!\w)סכר|ダム|댐|बांध|(?<!\w)hidhaa?(?!\w)")
ETH_T = stems("ethiopia", "éthiopi", "etiopi", "äthiopi", "etiyopya", "эфиопи", "إثيوبيا", "الإثيوبي", "إثيوبي",
              "ኢትዮጵያ", "埃塞俄比亚", "埃塞", "衣索比亞", "אתיופיה", "اتیوپی", "itoophiyaa", "itoobiya", "addis ababa",
              "اديس ابابا", "አዲስ አበባ", "エチオピア", "에티오피아", "इथियोपिया")
EGY_T = stems("egypt", "sudan", "cairo", "مصر", "السودان", "القاهرة", "egipt", "égypte", "ägypt", "mısır", "ግብፅ", "埃及", "египе", "египт")
NILE_T = stems("nile", "nilo", "nil bleu", "nil", "النيل", "ዓባይ", "አባይ", "abay", "尼罗河", "нил")

CATS = [  # id, words tried on the headline, GDELT themes used only as a fallback
    ("safety", stems("flood", "collaps", "breach", "safety", "earthquake", "landslide", "overflow", "crack", "inondation",
                     "effondrement", "inund", "alluvion", "terremoto", "deprem", "überschwemm", "فيضان", "انهيار", "زلزال",
                     "زلازل", "غرق", "سيول", "تصدع", "امان السد", "ጎርፍ", "የመሬት መንቀጥቀጥ", "洪水", "地震", "наводнен"),
     ()),
    ("new", stems("new dam", "new dams", "more dams", "three dams", "three new", "three more", "ten dams", "plans to build",
                  "plan to build", "to build", "feasibility", "proposed dam", "planned dam", "nouveaux barrages",
                  "nouveau barrage", "nuevas presas", "nuove dighe", "yeni baraj", "سدود جديدة", "سد جديد", "سدود اخري",
                  "سدود اضافية", "ثلاثة سدود", "3 سدود", "سدا جديدا", "بناء سد جديد", "السدود الجديدة", "السد الجديد", "سد اثيوبيا الجديد", "next nile dams", "next move on the nile", "build dams", "سدود اثيوبيا الجديده", "بناء السدود", "اي سد اخر", "construire des barrages", "construction de barrages", "prochaine initiative", "دراسة جدوي", "تخطط لبناء", "اعتزام", "አዲስ ግድብ",
                  "አዳዲስ ግድቦች", "新大坝", "新水坝", "новые плотин", "новых плотин"), ()),
    ("finance", stems("loan", "fund", "financ", "contract", "tender", "invest", "bond", "credit",
                      "award", "prêt", "financement", "préstamo", "prestito", "kredi", "قرض", "تمويل", "عقد", "مناقص", "استثمار", "ብድር", "贷款", "融资", "合同", "кредит"),
     ("ECON_DEBT", "ECON_FOREIGNINVEST")),
    ("construction", stems("construction", "complet", "progress", "percent", "per cent", "contractor", "inaugurat", "built",
                           "concrete", "achèvement", "travaux", "avanza", "avanzamento", "inşaat", "fertigstell",
                           "انشاء", "تشييد", "اكتمال", "افتتاح", "تدشين", "نسبة انجاز", "بناء", "ግንባታ", "ተመረቀ",
                           "በመቶ", "建设", "竣工", "落成", "строительств"), ("INFRASTRUCTURE",)),
    ("politics", stems("egypt", "sudan", "cairo", "trump", "negotiat", "talks", "agreement", "dispute", "tension", "threat",
                       "warn", "mediat", "diploma", "security council", "minister", "sisi", "abiy", "water security", "war", "wars", "conflict", "rights", "sovereign", "müzakere", "savaş", "guerre",
                       "egipt", "egitto", "égypte", "ägypt", "mısır", "trilater", "treaty", "legal", "مصر", "السودان",
                       "القاهرة", "مفاوضات", "تفاوض", "اتفاق", "ازمة", "نزاع", "توتر", "تهديد", "تحذير", "وساطة",
                       "مجلس الامن", "وزير", "السيسي", "ابي احمد", "ترامب", "الامن المائي", "احادي", "عبد العاطي",
                       "سويلم", "ግብፅ", "ግብጽ", "ሱዳን", "ድርድር", "埃及", "苏丹", "谈判", "争端", "египет", "египт", "судан",
                       "переговор"), ("NEGOTIAT", "DIPLOMA", "TREATY", "ULTIMATUM")),
    ("operation", stems("filling", "fill", "turbine", "generat", "electric", "power", "megawatt", "mw", "export", "water level",
                        "discharge", "spillway", "gates", "remplissage", "électric", "energ", "énerg", "elektrik", "strom",
                        "ملء", "توربين", "كهرباء", "الكهرباء", "توليد", "ميجاوات", "تصدير", "بوابات", "منسوب", "المفيض", "تدفق", "تصرفات",
                        "تصريف", "تشغيل", "مفيض", "بحيرة السد", "التخزين", "ኤሌክትሪክ", "ኃይል", "ሜጋ ዋት", "ሙሌት", "发电", "蓄水",
                        "电力", "электро"), ("FUELPRICES", "ENERGY")),
    ("impact", stems("environment", "climate", "resettle", "displac", "farm", "irrigat", "fish", "community", "drought",
                     "tourism", "lake turkana", "environnement", "irrigu", "بيئة", "بيئي", "مناخ", "تهجير", "زراع",
                     "جفاف", "سياحة", "መስኖ", "አካባቢ", "环境", "灌溉", "орошени"), ("ENV_", "DISPLACE")),
]


def classify(title, themes=""):
    """Category from the headline; GDELT themes only when the headline says nothing."""
    t = norm(title)
    order = [c[0] for c in CATS]
    score = {cid: len(set(r.findall(t))) for cid, r, _ in CATS}
    score["new"] *= 3                      # a headline about new dams stays there even if it names Egypt
    score["safety"] *= 1.5
    best = max(order, key=lambda c: (score[c], -order.index(c)))
    if score[best]:
        return best, "title"
    for cid, _, th in CATS:
        if any(x in themes for x in th if x not in ("ENV_", "ENERGY", "INFRASTRUCTURE")):
            return cid, "themes"
    return "other", "none"


# ---------------------------------------------------------------- dams
GAZ = json.load(open(os.path.join(HERE, "gazetteer.json"), encoding="utf-8"))
for g in GAZ:
    g["_s"] = rx([x for x in g["strong"] if x != "GERD"])
    if g["ctx"]:
        names = "|".join(re.escape(norm(x)) for x in sorted(g["ctx"], key=len, reverse=True))
        g["_c"] = re.compile(rf"(?<!\w)(?:{names}) (?:\d |river |multipurpose |hydro\w* |irrigation |power )*{DAMWORD}(?!\w)|"
                             rf"(?<!\w){DAMWORD} (?:of |on |at |de |di )?(?:the )?(?:{names})(?!\w)|"
                             rf"(?<!\w)(?:ال|ل|ب)?سد (?:نهر )?(?:ال)?(?:{names})(?!\w)|(?:{names}) (?:ወንዝ )?ግድብ")
    else:
        g["_c"] = None
BYID = {g["id"]: g for g in GAZ}
GIBE_EXACT = re.compile(r"gibe (iii|iv|ii|i|1|2|3|4)(?!\w)")


def find_dams(text):
    n, hits = norm(text), []
    for g in GAZ:
        if (g["_s"] and g["_s"].search(n)) or (g["_c"] and g["_c"].search(n)):
            hits.append(g["id"])
    if "GERD" in (text or "") and "gerd" not in hits:
        hits.append("gerd")
    if "genale6" in hits and "genale3" in hits and not re.search(r"genale dawa (iii|3)(?!\w)", n):
        hits.remove("genale3")
    return hits


CAND = re.compile(r"\b((?:[A-Z][\w'’-]+\s+){1,3}?)((?:(?:Multi-?[Pp]urpose|Hydro\w*|Irrigation|Water|Supply|Electric|Power|"
                  r"Earth|Rockfill|River)\s+)*)(Dam|Reservoir|Hydropower (?:Project|Plant|Station)|"
                  r"Hydroelectric (?:Project|Plant|Station|Power Station)|Irrigation Project)\b")
GENERIC = set(norm(x) for x in """the a an this that new old big large great grand mega giant huge nile blue white river upper
lower ethiopia ethiopian ethiopias africa african egypt egyptian sudan sudanese its his our their first second third largest
hydropower hydroelectric renaissance addis ababa construction national government state federal region regional ministry water
energy irrigation electric power project projects small mini micro multipurpose proposed planned controversial disputed
massive east west north south northern southern eastern western central and of on for with from after before in at to by is
are world china chinese turkey turkish italian italy kenya kenyan somalia tigray amhara oromia afar sidama gambella
benishangul gumuz african-built biggest historic contested another other many more three two ten four key major iconic
maize post pre grand flagship abay abbay near existing completed self funded news video photo photos opinion analysis""".split())
FOREIGN = re.compile(r"(?<!\w)(high|aswan|merowe|meroe|roseires|rosaires|sennar|jebel awlia|jebel aulia|gebel aulia|setit|"
                     r"upper atbara|khashm el girba|kajbar|dal|hoover|three gorges|kariba|cahora bassa|inga|akosombo|kainji|"
                     r"bujagali|karuma|owen falls|nalubaale|isimba|nyerere|stiegler\w*|rufiji|mosul|haditha|ataturk|ilisu|"
                     r"mekedatu|cauvery|thwake|masinga|kiambere|high grand falls|rusumo|nakba|toshka|esna|naga hammadi|assiut|kakhovka|medog|"
                     r"motuo|farakka|tarbela|bhakra|itaipu|derna|mekin|lom pangar|souapiti|zungeru|mambilla|lagdo|"
                     r"kafue|batoka|lauca|fula|bedden|shukoli|lakki|epupa|polihali|katse|mohale|vaal|volta|bagre|manantali|oroville|glen canyon)(?!\w)")


COMMON = set(x.strip() for x in open(os.path.join(HERE, "common_en.txt"), encoding="utf-8") if not x.startswith("#"))


def find_candidates(text):
    """Dam-like proper names that are not in the gazetteer."""
    out = []
    for m in CAND.finditer(text or ""):
        words = re.sub(r"['’]s\b", "", m.group(1)).split()
        while words and norm(words[0]) in GENERIC:
            words.pop(0)
        while words and norm(words[-1]) in GENERIC:
            words.pop()
        name = " ".join(words)
        if len(name) < 3 or any(x in GENERIC or x in COMMON for w in words for x in norm(w).split()) or FOREIGN.search(norm(name)):
            continue
        if find_dams(f"{name} Dam") or find_dams(name):
            continue
        out.append((name, m.group(3)))
    return out


def slug(name):
    return "c_" + re.sub(r"[^a-z0-9]+", "_", norm(name)).strip("_")


# ---------------------------------------------------------------- GKG
def parse_locs(field):
    out = []
    for b in field.split(";"):
        p = b.split("#")
        if len(p) < 9:
            continue
        try:
            out.append((int(p[0]), p[1], p[2], float(p[5]) if p[5] else None, float(p[6]) if p[6] else None, int(p[8])))
        except ValueError:
            pass
    return out


SKIP_PLACE = re.compile(r"^(addis ababa|ethiopia$|(oromiya|oromia|amhara|tigray|afar|somali|abay|nile|blue nile)\b)", re.I)
PRE = re.compile(rb"#ET#")
PRE2 = re.compile(rb"(?i)\bdams?\b|hydro|reservoir|renaissance|GERD|irrigation|barrage|presa|_DAM")


def parse_gkg_line(raw, translated):
    if not PRE.search(raw) or not PRE2.search(raw):
        return None
    f = raw.decode("utf-8", "replace").rstrip("\n").split("\t")
    if len(f) < 27 or not f[4].lower().startswith(("http://", "https://")):
        return None
    m = re.search(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", f[26], re.S)
    title = re.sub(r"\s+", " ", html.unescape(html.unescape(m.group(1)))).strip() if m else ""
    if not title:
        return None
    lang = (re.search(r"srclc:(\w+)", f[25]) or [None, "eng"])[1] if translated else "eng"
    locs = parse_locs(f[10])
    names = []
    for b in f[23].split(";"):
        n, _, o = b.rpartition(",")
        if n and o.isdigit():
            names.append((n, int(o)))
    return dict(url=f[4], domain=f[3], title=title, lang=lang, locs=locs, names=names, themes=f[7],
                ts=dt.datetime.strptime(f[1][:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC).isoformat(timespec="minutes"))


def tidy(t):
    """GDELT puts spaces around punctuation; remove them."""
    t = re.sub(r"\s+([,.:;!?،؛؟»)])(?=\s|$)", r"\1", t)
    return re.sub(r"([«(])\s+", r"\1", t).strip()


def analyse(a):
    """Article dict -> news item dict, or None if it is not about dams in Ethiopia."""
    title, names, locs = a["title"], a.get("names", []), a.get("locs", [])
    summary = a.get("summary", "")
    slugtxt = re.sub(r"[-_/+]|%20", " ", urllib.parse.urlsplit(a["url"]).path)
    t_dams, t_cands = find_dams(title), find_candidates(title)
    dams, cands, hits = collections.Counter(t_dams), {}, []
    for d in find_dams(slugtxt) + find_dams(summary):
        dams[d] += 1
    for n, off in names:
        for d in find_dams(n):
            dams[d] += 1
            hits.append((d, off))
        for c, _ in find_candidates(n):
            cands.setdefault(c, []).append(off)
    nt = norm(title)
    cc = collections.Counter(l[2] for l in locs)
    et_share = cc["ET"] / max(1, sum(cc.values()))
    top_et = bool(cc) and cc["ET"] == max(cc.values())
    if a.get("src") == "doc" and not (t_dams or t_cands or DAM_T.search(nt)):
        # DOC API also matches sidebars and "related" links, so the headline has to be on topic
        if not ((ETH_T.search(nt) or NILE_T.search(nt)) and a.get("dam_query")):
            return None
    if FOREIGN.search(nt) and not (ETH_T.search(nt) or t_dams):
        return None
    t_eth, t_dam = bool(ETH_T.search(nt)), bool(DAM_T.search(nt)) and "dam tot dam" not in nt
    eth = t_eth or cc["ET"] > 0 or bool(ETH_T.search(norm(summary))) or bool(NILE_T.search(nt)) or a.get("eth_query", False)
    if not eth:
        return None
    # unknown names only count when the nearest place in the text is in Ethiopia
    good = {}
    for c, offs in cands.items():
        o = offs[0]
        near = sorted((abs(l[5] - o), l) for l in locs) if locs else []
        if near and near[0][0] <= 800 and near[0][1][2] == "ET" and et_share >= 0.3:
            good[c] = offs
    for c, _ in t_cands + find_candidates(summary):
        if t_eth or (top_et and et_share >= 0.4):
            good.setdefault(c, [])
    if not dams and not good and not (t_dam and (t_eth or top_et)) and not a.get("dam_query"):
        return None
    main = (bool(t_dams) or (t_dam and (t_eth or (top_et and et_share >= 0.3)))
                                 or (t_dam and bool(EGY_T.search(nt)) and dams["gerd"] + a.get("dam_query", 0) > 0)) or (bool(t_cands) and bool(good)) \
        or (sum(dams.values()) >= 6 and (t_eth or top_et)) or (bool(find_dams(summary)) and a.get("src") in ("rss", "wp"))
    cat, basis = classify(title, a.get("themes", ""))
    # places named close to a dam name
    places, offs = {}, {}
    for d, o in hits + [(slug(c), o) for c, v in good.items() for o in v]:
        for typ, full, ctry, la, lo, lo_off in locs:
            if ctry == "ET" and typ >= 3 and la is not None and abs(lo_off - o) <= 300 and not SKIP_PLACE.search(full):
                key = full.split(",")[0].strip()
                if norm(key) in GENERIC or find_dams(key) or DAM_T.search(norm(key)):
                    continue
                places[key] = (round(la, 4), round(lo, 4))
                k = offs.setdefault(d, {})
                k[key] = min(k.get(key, 9999), abs(lo_off - o))
    return dict(id=hashlib.sha1(a["url"].encode()).hexdigest()[:12], t=tidy(title)[:300], u=a["url"], d=a["domain"],
                l=a["lang"], ts=a["ts"], c=cat, cb=basis, m=int(main), s=[d for d, _ in dams.most_common()] + [slug(c) for c in good],
                src=a.get("src", "gkg"), _cand={slug(c): c for c in good}, _places=places, _near=offs)


def get(url, timeout=60):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout).read()


BASES = ["https://storage.googleapis.com/data.gdeltproject.org/gdeltv2/", "http://data.gdeltproject.org/gdeltv2/"]


def gkg_file(job):
    stamp, translated = job
    name = stamp + (".translation" if translated else "") + ".gkg.csv.zip"
    err = None
    for base in BASES:
        for k in range(2):
            try:
                blob = get(base + name, 90)
                z = zipfile.ZipFile(io.BytesIO(blob))
                items, n = [], 0
                for raw in z.open(z.namelist()[0]):
                    n += 1
                    a = parse_gkg_line(raw, translated)
                    it = analyse(a) if a else None
                    if it:
                        items.append(it)
                return stamp, n, items, None
            except urllib.error.HTTPError as e:
                err = f"HTTP {e.code}"
                if e.code in (403, 404):
                    break
            except Exception as e:  # network hiccup or truncated zip
                err = f"{type(e).__name__}: {e}"
            time.sleep(2)
    return stamp, 0, [], err


def run_gkg(start, end):
    t, jobs = start.replace(minute=start.minute // 15 * 15, second=0, microsecond=0) + dt.timedelta(minutes=15), []
    while t <= end:
        s = t.strftime("%Y%m%d%H%M00")
        jobs += [(s, False), (s, True)]
        t += dt.timedelta(minutes=15)
    items, ok, rows, errs = [], 0, 0, collections.Counter()
    with cf.ProcessPoolExecutor(max_workers=8) as ex:
        for _, n, its, err in ex.map(gkg_file, jobs):
            items += its
            rows += n
            ok += err is None
            if err:
                errs[err[:60]] += 1
    note = f"{ok}/{len(jobs)} ملف، {rows} خبر مفحوص" + (f"، أخطاء: {dict(errs)}" if errs else "")
    return items, dict(name="GDELT GKG (65 لغة)", ok=ok > 0 or not jobs, n=len(items), note=note)


# ---------------------------------------------------------------- DOC API and RSS
DOC_Q = [('"renaissance dam"', True), ("(ethiopia OR ethiopian) (dam OR dams OR hydropower)", False),
         ('(koysha OR karadobi OR mandaya OR "beko abo" OR megech OR tekeze)', False)]
LANG3 = dict(english="eng", arabic="ara", french="fra", spanish="spa", german="deu", italian="ita", turkish="tur",
             chinese="zho", russian="rus", portuguese="por", amharic="amh", somali="som", persian="fas", hebrew="heb",
             indonesian="ind", japanese="jpn", korean="kor", hindi="hin", swahili="swa", dutch="nld", polish="pol",
             greek="ell", romanian="ron", ukrainian="ukr", vietnamese="vie", urdu="urd", bengali="ben", hungarian="hun",
             czech="ces", swedish="swe", norwegian="nor", danish="dan", finnish="fin", bulgarian="bul", serbian="srp",
             croatian="hrv", thai="tha", tamil="tam", albanian="sqi", azerbaijani="aze", catalan="cat")
LANG2 = dict(en="eng", ar="ara", am="amh", om="orm", ti="tir", fr="fra")


def run_doc(span):
    items, notes = [], []
    for q, strong in DOC_Q:
        u = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode(
            dict(query=q, mode="artlist", format="json", maxrecords=250, timespan=span, sort="datedesc"))
        for k in range(2):
            time.sleep(8 + 20 * k)
            try:
                body = get(u, 60).decode("utf-8", "replace")
                arts = json.loads(body, strict=False).get("articles", []) if body.lstrip().startswith("{") else None
                if arts is None:
                    raise ValueError(body[:80])
                for x in arts:
                    if not x.get("title") or not str(x.get("url", "")).startswith("http"):
                        continue
                    it = analyse(dict(url=x["url"], domain=x.get("domain", ""), title=re.sub(r"\s+", " ", x["title"]).strip(),
                                      lang=LANG3.get(x.get("language", "").lower(), x.get("language", "")[:3].lower()),
                                      ts=dt.datetime.strptime(x["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).isoformat(timespec="minutes"),
                                      src="doc", eth_query=strong, dam_query=strong))
                    if it:
                        if strong and "gerd" not in it["s"]:
                            it["s"].insert(0, "gerd")
                        items.append(it)
                notes.append(f"{len(arts)}")
                break
            except Exception as e:
                last = f"{type(e).__name__} {e}"[:70]
        else:
            notes.append("تعذر: " + last)
    return items, dict(name="GDELT DOC API", ok=any(n.isdigit() for n in notes), n=len(items), note="نتائج الاستعلامات: " + " / ".join(notes))


def tag(e):
    return e.tag.rsplit("}", 1)[-1].lower()


def parse_feed(blob, feed):
    blob = blob.lstrip()
    if b"<!ENTITY" in blob[:2000]:
        raise ValueError("entity declarations refused")
    out = []
    for e in ET.fromstring(blob).iter():
        if tag(e) not in ("item", "entry"):
            continue
        v = {}
        for c in e:
            v.setdefault(tag(c), (c.text or "").strip() or c.get("href", ""))
        url = v.get("link", "")
        if not url.startswith("http") or not v.get("title"):
            continue
        ts = None
        for k in ("pubdate", "published", "updated", "date"):
            if v.get(k):
                try:
                    ts = parsedate_to_datetime(v[k])
                except Exception:
                    try:
                        ts = dt.datetime.fromisoformat(v[k].replace("Z", "+00:00"))
                    except ValueError:
                        continue
                break
        ts = ts or dt.datetime.now(UTC)
        ts = ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)
        ts = min(ts, dt.datetime.now(UTC))
        clean = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or "")))).strip()
        out.append(dict(url=url, domain=urllib.parse.urlsplit(url).netloc.removeprefix("www."), title=clean(v["title"]),
                        summary=clean(v.get("description") or v.get("summary"))[:1500], lang=LANG2.get(feed["lang"], feed["lang"]),
                        ts=ts.isoformat(timespec="minutes"), src="rss"))
    return out


def run_feeds():
    def one(feed):
        try:
            arts = parse_feed(get(feed["url"], 30), feed)
            its = [i for i in map(analyse, arts) if i]
            return its, dict(name=feed["name"], ok=True, n=len(its), note=f"{len(arts)} خبر في الخلاصة")
        except Exception as e:
            return [], dict(name=feed["name"], ok=False, n=0, note=f"{type(e).__name__}: {e}"[:90])
    feeds = json.load(open(os.path.join(HERE, "feeds.json"), encoding="utf-8"))
    items, st = [], []
    with cf.ThreadPoolExecutor(6) as ex:
        for i, s in ex.map(one, feeds):
            items += i
            st.append(s)
    return items, st


# ---------------------------------------------------------------- site search on Ethiopian outlets (WordPress)
WP_TERMS = dict(en=["dam", "hydropower", "hydroelectric", "irrigation"], am=["ግድብ", "ኃይል ማመንጫ", "መስኖ"], ar=["سد", "الطاقة الكهرومائية"])


def clean_html(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or "")))).strip()


def run_wp(done):
    """Search the outlets in wp_sites.json through their WordPress API (a feed only holds the last few posts):
    a whole year for an outlet not yet in `done`, else the last 10 days."""
    sites = json.load(open(os.path.join(HERE, "wp_sites.json"), encoding="utf-8"))

    def one(site):
        days = 10 if site["name"] in done else 365
        after = (dt.datetime.now(UTC) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
        arts, seen, pages, err = [], set(), 0, None
        for q in WP_TERMS.get(site["lang"], WP_TERMS["en"]):
            for p in range(1, 11):
                url = site["url"].rstrip("/") + "/wp-json/wp/v2/posts?" + urllib.parse.urlencode(
                    dict(search=q, after=after, per_page=100, page=p, orderby="date", _fields="date_gmt,link,title,excerpt"))
                try:
                    data = json.loads(get(url, 45))
                except urllib.error.HTTPError as e:
                    if e.code == 400 and p > 1:   # asked past the last page
                        break
                    err = f"HTTPError {e.code}"
                    break
                except Exception as e:
                    err = f"{type(e).__name__}: {e}"[:80]
                    break
                if not isinstance(data, list):
                    err = "لا يوجد بحث WordPress"
                    break
                pages += 1
                for v in data:
                    u = v.get("link")
                    if not u or u in seen or not v.get("date_gmt"):
                        continue
                    seen.add(u)
                    ts = min(dt.datetime.fromisoformat(v["date_gmt"][:19]).replace(tzinfo=UTC), dt.datetime.now(UTC))
                    arts.append(dict(url=u, domain=urllib.parse.urlsplit(u).netloc.removeprefix("www."),
                                     title=clean_html((v.get("title") or {}).get("rendered")),
                                     summary=clean_html((v.get("excerpt") or {}).get("rendered"))[:1500],
                                     lang=LANG2.get(site["lang"], site["lang"]), ts=ts.isoformat(timespec="minutes"),
                                     src="wp", eth_query=True))
                if len(data) < 100:
                    break
                time.sleep(0.5)
            if err and not pages:
                break
        if not pages:   # API closed: WordPress also serves its search as a feed, 10 posts a page
            cut, ferr = after[:10], None
            for q in WP_TERMS.get(site["lang"], WP_TERMS["en"]):
                for p in range(1, 31):
                    try:
                        got = parse_feed(get(site["url"].rstrip("/") + "/?" + urllib.parse.urlencode(dict(s=q, feed="rss2", paged=p)), 45),
                                         dict(lang=site["lang"]))
                    except urllib.error.HTTPError as e:
                        ferr = None if (e.code == 404 and p > 1) else f"HTTPError {e.code}"
                        break
                    except Exception as e:
                        ferr = f"{type(e).__name__}: {e}"[:80]
                        break
                    pages += 1
                    new = [a for a in got if a["url"] not in seen and a["ts"][:10] >= cut]
                    for a in new:
                        seen.add(a["url"])
                        arts.append(dict(a, src="wp", eth_query=True))
                    if not new or got[-1]["ts"][:10] < cut:   # no new posts (or the site ignores paging), or past the year
                        break
                    time.sleep(0.5)
                if ferr and not arts:
                    break
            if pages:
                err = None if not ferr else ferr
            else:
                err = f"{err}; feed: {ferr}"
        its = [i for i in map(analyse, arts) if i]
        note = (f"{len(arts)} نتيجة بحث في آخر {days} يوم" if pages else err) + (f" ({err})" if err and pages else "")
        return its, dict(name=site["name"] + " – بحث الموقع", ok=pages > 0, n=len(its), note=note, site=site["name"])

    items, st = [], []
    with cf.ThreadPoolExecutor(5) as ex:
        for i, s in ex.map(one, sites):
            items += i
            st.append(s)
    return items, st


# ---------------------------------------------------------------- article pages
ETH_NEAR = re.compile(r"ethiopia|abay|blue nile|omo|awash|tekeze|amhara|tigray|oromia|afar|benishangul|gambella|sidama", re.I)
OTHER_NEAR = re.compile(r"egypt|south sudan|kenya|uganda|tanzania|congo|china|turkey|türkiye|iraq|zambia|mozambique|nigeria|"
                        r"ghana|india|pakistan|brazil|libya", re.I)


def page_names(body):
    """Dam names in an article page. The text itself is thrown away."""
    doc = body.decode("utf-8", "replace")
    doc = re.sub(r"(?is)<(script|style|nav|footer|aside|header)\b.*?</\1>", " ", doc)
    paras = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", p))).strip() for p in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", doc)]
    paras = [p for p in paras if len(p) > 60]        # drops link lists and captions
    dams, cands = collections.Counter(), {}
    for p in paras:
        for d in find_dams(p):
            dams[d] += 1
    for p in paras[:200]:
        for m in CAND.finditer(p[:8000]):
            if ETH_NEAR.search(p) and not OTHER_NEAR.search(p[max(0, m.start() - 60):m.end() + 60]):
                for name, _ in find_candidates(m.group(0)):
                    cands[slug(name)] = name
    return len(paras), dams, cands


def enrich(items, limit=600):
    """Open the page of each main item once, where robots.txt allows it, to find every dam it names."""
    todo, robots, out, stat = [i for i in items if i["m"] and "e" not in i][:limit], {}, [], collections.Counter()

    def rules(root):
        rp = urllib.robotparser.RobotFileParser()
        try:
            rp.parse(get(root + "/robots.txt", 15).decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            rp.parse([] if e.code == 404 else ["User-agent: *", "Disallow: /"])
        except Exception:
            rp.parse(["User-agent: *", "Disallow: /"])
        return rp

    def site(group):
        root, its = group
        res, rp = [], rules(root)
        for i in its:
            if not rp.can_fetch("ethiopia-dams-news", i["u"]):
                res.append((i, "refused", None))
                continue
            try:
                req = urllib.request.Request(i["u"], headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=25) as r:
                    got = page_names(r.read(3_000_000))
                res.append((i, "read" if got[0] else "empty", got))
            except Exception:
                res.append((i, "failed", None))
            time.sleep(1.5)
        return res

    for i in todo:
        p = urllib.parse.urlsplit(i["u"])
        robots.setdefault(f"{p.scheme}://{p.netloc}", []).append(i)
    with cf.ThreadPoolExecutor(12) as ex:
        for res in ex.map(site, robots.items()):
            for i, what, got in res:
                stat[what] += 1
                i["e"] = int(what == "read")
                if got:
                    _, dams, cands = got
                    new = [d for d in dams if d not in i["s"]] + [c for c in cands if c not in i["s"]]
                    i["s"] += new
                    if new:
                        out.append(dict(ts=i["ts"], d=i["d"], l=i["l"], s=new, _cand=cands, _places={}, _near={}))
    note = f"قُرئ {stat['read']} من {len(todo)}، رفض الموقع {stat['refused']}، تعذر {stat['failed'] + stat['empty']}"
    return out, dict(name="صفحات الأخبار الأساسية", ok=stat["read"] > 0 or not todo, n=len(out), note=note)


# ---------------------------------------------------------------- store
def load(name, default):
    try:
        return json.load(open(os.path.join(OUT, name), encoding="utf-8"))
    except FileNotFoundError:
        return default


def save(name, obj, **kw):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), **kw)


def title_key(t):
    """Longest part of the headline, so 'Site | Headline' and 'Headline - Site' compare equal."""
    return re.sub(r"\W+", " ", norm(max(re.split(r"\s+(?:[|–—-]|::)\s+", t), key=len))).strip()


def merge(old, new):
    """Add new items; the same headline on several sites becomes one item with a list of outlets. Returns added records."""
    by_id, by_key, added = {i["id"]: i for i in old}, {}, []
    for i in old:
        by_key.setdefault(title_key(i["t"]), i)
    old_mention = (dt.datetime.now(UTC) - dt.timedelta(days=KEEP_MENTION)).isoformat(timespec="minutes")
    seen = set(by_id) | {x for i in old for x in i.get("dup", [])}
    rank = dict(rss=0, wp=0, gkg=1, doc=2)
    for n in sorted(new, key=lambda x: (x["ts"], rank[x["src"]])):
        if n["id"] in seen:
            cur = by_id.get(n["id"])
            if cur:                       # the same link from a second source can add sites
                extra = [s for s in n["s"] if s not in cur["s"]]
                if extra:
                    cur["s"] += extra
                    cur["m"] |= n["m"]
                    added.append(dict(n, s=extra, _same=True))
            continue
        seen.add(n["id"])
        if not n["m"] and n["ts"] < old_mention:
            continue
        added.append(n)
        k = title_key(n["t"])
        e = by_key.get(k) if len(k) >= 25 else None
        if e and abs((dt.datetime.fromisoformat(e["ts"]) - dt.datetime.fromisoformat(n["ts"])).days) <= 10:
            e.setdefault("dup", []).append(n["id"])
            e["o"] = sorted(set(e.get("o", [])) | {n["d"]} - {e["d"]})[:40]
            e["s"] += [s for s in n["s"] if s not in e["s"]]
            e["m"] |= n["m"]
        else:
            rec = {x: v for x, v in n.items() if not x.startswith("_")}
            rec["p"] = sorted(n["_places"])
            old.append(rec)
            by_id[n["id"]] = rec
            by_key.setdefault(k, rec)
    return added


def update_sites(reg, added):
    for n in added:
        for sid in n["s"]:
            s = reg.setdefault(sid, dict(n=0, first=n["ts"], last=n["ts"], outlets=[], langs=[], near={}))
            if sid in n["_cand"]:
                s.setdefault("name", n["_cand"][sid])
            s["n"] += 1
            s["first"], s["last"] = min(s["first"], n["ts"]), max(s["last"], n["ts"])
            if n["d"] not in s["outlets"] and len(s["outlets"]) < 200:
                s["outlets"].append(n["d"])
            if n["l"] not in s["langs"]:
                s["langs"].append(n["l"])
            for pl, dist in n["_near"].get(sid, {}).items():
                q = s["near"].setdefault(pl, [0, *n["_places"][pl]])
                q[0] = round(q[0] + 1 / (1 + dist / 100), 2)
        for s in n["s"]:
            reg[s]["near"] = dict(sorted(reg[s]["near"].items(), key=lambda kv: -kv[1][0])[:8])


def build_sites(reg, reviews):
    out = []
    for sid in list(BYID) + [k for k in reg if k not in BYID]:
        g, r, v = BYID.get(sid), reg.get(sid), reviews.get(sid, {})
        if v.get("status") == "rejected" or not (g or r):
            continue
        s = dict(id=sid, en=g["en"] if g else r.get("name", sid), ar=v.get("name_ar") or (g["ar"] if g else r.get("name", sid)),
                 river=g["river"] if g else "", status=g["status"] if g else "غير معروف", lat=g and g["lat"], lon=g and g["lon"],
                 conf=g["conf"] if g else "review", basis="قائمة السدود المعروفة" if g and g["conf"] == "confirmed" else
                 "موقع مبدئي من دراسة المواقع" if g and g["lat"] else "لم يُحدد موقع بعد", known=bool(g))
        if r:
            s.update(n=r["n"], first=r["first"], last=r["last"], outlets=len(r["outlets"]), langs=r["langs"],
                     near=list(r["near"])[:4])
            if s["lat"] is None and r["near"]:
                pl, (w, la, lo) = next(iter(r["near"].items()))
                s.update(lat=la, lon=lo, basis=f"أقرب مكان مذكور في الخبر: {pl}")
                if g and w >= 1.5:
                    s["conf"] = "approx"
        else:
            s.update(n=0, first=None, last=None, outlets=0, langs=[], near=[])
        if v.get("lat") is not None and v.get("lon") is not None:
            s.update(lat=float(v["lat"]), lon=float(v["lon"]), basis="حدده الفريق")
        if v.get("status") == "confirmed":
            s["conf"] = "confirmed"
        if v.get("note"):
            s["note"] = v["note"]
        out.append(s)
    return sorted(out, key=lambda s: -s["n"])


def export(sites):
    cols = ["id", "ar", "en", "river", "status", "conf", "lat", "lon", "basis", "n", "outlets", "first", "last"]
    with open(os.path.join(OUT, "sites.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for s in sites:  # a leading = + - @ in a name would run as a formula in Excel
            w.writerow([("'" + v) if isinstance(v, str) and v[:1] in "=+-@" else v for v in (s.get(c) for c in cols)])
    save("sites.geojson", dict(type="FeatureCollection", features=[
        dict(type="Feature", geometry=dict(type="Point", coordinates=[s["lon"], s["lat"]]),
             properties={c: s.get(c) for c in cols if c not in ("lat", "lon")}) for s in sites if s["lat"] is not None]))


def shard(i, of, days, skip=0):
    """One slice of a long backfill (days back from now, leaving out the newest `skip` days); merged by --parts."""
    now = dt.datetime.now(UTC) - dt.timedelta(days=skip)
    step = dt.timedelta(days=days - skip) / of
    its, st = run_gkg(now - step * (i + 1), now - step * i - dt.timedelta(minutes=20 if i == 0 and not skip else 0))
    print(st)
    json.dump(dict(items=its, status=st), open(f"part_{i}.json", "w", encoding="utf-8"), ensure_ascii=False)
    if not st["ok"]:
        sys.exit("no file could be read")


def main(hours, parts=None):
    os.makedirs(OUT, exist_ok=True)
    now = dt.datetime.now(UTC)
    state = load("state.json", {})
    end = now - dt.timedelta(minutes=20)
    if hours:
        start = end - dt.timedelta(hours=hours)
    else:
        start = dt.datetime.fromisoformat(state["gkg_to"]) if state.get("gkg_to") else end - dt.timedelta(hours=48)
        start = max(start, end - dt.timedelta(hours=MAX_CATCHUP_H))
    first = not state.get("doc_done")
    if parts:
        blobs = [json.load(open(os.path.join(parts, f), encoding="utf-8")) for f in sorted(os.listdir(parts)) if f.endswith(".json")]
        gk = [i for b in blobs for i in b["items"]]
        s1 = dict(name="GDELT GKG (65 لغة)", ok=bool(blobs), n=len(gk), note=f"أرشيف من {len(blobs)} أجزاء")
        end = dt.datetime.fromisoformat(state["gkg_to"]) if state.get("gkg_to") else end
    else:
        gk, s1 = run_gkg(start, end)
    dc, s2 = run_doc("3m" if first else "3d")
    rs, s3 = run_feeds()
    wp, s5 = run_wp(set(state.get("wp_done", [])))   # a whole year the first time each outlet answers
    status = [s1, s2] + s3 + s5
    for s in status:
        print(("OK  " if s["ok"] else "FAIL"), s["name"], s["n"], s["note"], flush=True)
    if not any(s["ok"] for s in status):
        sys.exit("no source could be reached; stored data left as it was")
    items, reg = load("items.json", dict(items=[]))["items"], load("registry.json", {})
    # rules improve over time: apply the current ones to what is already stored
    reg = {k: v for k, v in reg.items() if k in BYID or find_candidates(v.get("name", "") + " Dam")}
    items = [i for i in items if not FOREIGN.search(norm(i["t"])) or ETH_T.search(norm(i["t"])) or i["s"]]
    for i in items:
        i["s"] = [x for x in i["s"] if x in BYID or x in reg]
        c, b = classify(i["t"])
        if b == "title" or i["cb"] == "title":
            i["c"], i["cb"] = c, b
    added = merge(items, gk + dc + rs + wp)
    update_sites(reg, added)
    more, s4 = enrich(items)
    update_sites(reg, more)
    status.append(s4)
    print("OK  " if s4["ok"] else "FAIL", s4["name"], s4["n"], s4["note"], flush=True)
    cut = lambda d: (now - dt.timedelta(days=d)).isoformat(timespec="minutes")
    items = sorted((i for i in items if i["ts"] >= cut(KEEP_MAIN if i["m"] else KEEP_MENTION)), key=lambda i: i["ts"], reverse=True)
    sites = build_sites(reg, load("reviews.json", dict(sites={})).get("sites", {}))
    stamp = now.isoformat(timespec="minutes")
    save("items.json", dict(generated=stamp, items=items))
    save("sites.json", dict(generated=stamp, sites=sites))
    save("registry.json", reg)
    save("sources.json", dict(generated=stamp, sources=status))
    export(sites)
    state.update(doc_done=state.get("doc_done") or s2["ok"], wp_done=sorted(set(state.get("wp_done", [])) | {x.pop("site") for x in s5 if x["ok"]}), last_run=stamp)
    if s1["ok"]:
        state["gkg_to"] = end.isoformat(timespec="minutes")
    save("state.json", state)
    print(f"added {len(added)}, stored {len(items)} items ({sum(i['m'] for i in items)} main), {len(sites)} sites")


# ---------------------------------------------------------------- self test
def selftest():
    f = lambda t: find_dams(t)
    assert f("GERD reaches full capacity") == ["gerd"]
    assert f("Gerd Müller remembered") == []
    for t in ("مصر: لن نسمح بالمساس بحقوقنا في سد النهضة", "የህዳሴ ግድብ ኃይል", "埃塞俄比亚复兴大坝", "Le grand barrage de la Renaissance"):
        assert f(t) == ["gerd"], t
    assert f("Gilgel Gibe III output") == ["gibe3"], f("Gilgel Gibe III output")
    assert f("Gibe IV") == ["koysha"] and f("Genale Dawa VI plant") == ["genale6"]
    assert f("He broke a rib") == [] and f("Rib Dam irrigation") == ["rib"] and f("Tekeze river bridge") == []
    assert set(f("Karadobi, Mandaya and Beko Abo")) == {"karadobi", "mandaya", "beko_abo"}
    assert find_candidates("Wolkayit Irrigation Dam")[0][0] == "Wolkayit"
    for t in ("Aswan High Dam", "Merowe Dam", "Ethiopian Dam", "The Nile Dam", "Koysha Hydropower Dam", "Grand Ethiopian Renaissance Dam"):
        assert not find_candidates(t), (t, find_candidates(t))
    for t, c in (("Egypt warns over Ethiopian dam", "politics"), ("Ethiopia announces plans to build three new dams", "new"),
                 ("إثيوبيا تبدأ ملء السد وتشغيل التوربينات", "operation"), ("مفاوضات سد النهضة بين مصر وإثيوبيا", "politics"),
                 ("Floods hit Sudan after dam release", "safety"), ("Koysha dam construction reaches 77 percent", "construction"),
                 ("قرض إيطالي لتمويل سد كويشا", "finance")):
        assert classify(t)[0] == c, (t, classify(t))
    row = [""] * 27
    row[1], row[3], row[4] = "20261216120000", "example.com", "https://example.com/a"
    row[10] = "4#Debark, Amhara, Ethiopia#ET#ET46##13.15#37.9#1#130;1#Ethiopia#ET#ET##8#38#ET#20;1#Kenya#KE#KE##1#38#KE#900"
    row[23] = "Wolkayit Irrigation Dam,100;Kenyan Thing,905"
    row[25], row[26] = "srclc:amh;eng:GT-AMH", "<PAGE_TITLE>Ethiopia starts Wolkayit dam</PAGE_TITLE>"
    it = analyse(parse_gkg_line("\t".join(row).encode(), True))
    assert it and it["s"] == ["c_wolkayit"] and it["_places"] == {"Debark": (13.15, 37.9)} and it["l"] == "amh" and it["m"], it
    it["_cand"], items, reg = {"c_wolkayit": "Wolkayit"}, [], {}
    b = dict(it, id="zz", u="https://b.com", d="b.com", t="Ethiopia starts Wolkayit dam - B News")
    add = merge(items, [it, b, it])
    update_sites(reg, add)
    assert len(add) == 2 and reg["c_wolkayit"]["n"] == 2 and len(reg["c_wolkayit"]["outlets"]) == 2
    s = next(x for x in build_sites(reg, {}) if x["id"] == "c_wolkayit")
    assert s["conf"] == "review" and s["lat"] == 13.15
    assert not any(x["id"] == "c_wolkayit" for x in build_sites(reg, {"c_wolkayit": {"status": "rejected"}}))
    kenya = dict(url="https://x.com/1", domain="x.com", title="Dam collapse kills dozens in Kenya", lang="eng", ts=it["ts"],
                 locs=[(1, "Kenya", "KE", 1, 38, 10), (1, "Kenya", "KE", 1, 38, 50), (1, "Ethiopia", "ET", 8, 38, 500)])
    assert analyse(kenya) is None
    rss = b'<rss><channel><item><title>Ethiopia: Megech Dam nears completion</title><link>https://a.b/c</link><pubDate>Wed, 16 Dec 2026 10:00:00 +0300</pubDate><description>x</description></item></channel></rss>'
    r = analyse(parse_feed(rss, dict(lang="en"))[0])
    assert r["s"] == ["megech"] and r["c"] == "construction"
    assert title_key("Arab News | A look at how dams fuel fears") == title_key("A look at how dams fuel fears - WRAL")
    assert tidy("Ethiopia : Beyond GERD , next") == "Ethiopia: Beyond GERD, next"
    lib = dict(url="https://x.com/2", domain="x.com", title="Liberia: Protesters Demand Senate Reject Deal", lang="eng",
               ts=it["ts"], src="doc", eth_query=True, dam_query=True)
    assert analyse(lib) is None
    assert f("سد ميجيش لم يكتمل") == ["megech"] and classify("وزير الري يعلق على افتتاح إثيوبيا سدا جديدا")[0] == "new"
    for t in ("Corn Dam", "Colt It Dam", "Country Building Dam", "Builds Omo Dam", "Fula Dam", "Minister Dam"):
        assert not find_candidates(t), t
    n, d, c = page_names(b"<nav><p>Koysha dam link in a menu that should never be counted by this code at all</p></nav><p>In Ethiopia the government said "
                         b"Karadobi and Mandaya will follow, after the Wolkayit Irrigation Dam.</p><p>Unrelated: the Thwake Dam in Kenya is a different project and is not ours.</p>")
    assert n == 2 and set(d) == {"karadobi", "mandaya"} and list(c) == ["c_wolkayit"], (n, d, c)
    assert analyse(dict(url="https://x.nl/a", domain="x.nl", title="Ethiopische atlete wint Dam tot Damloop", lang="nld", ts=it["ts"])) is None
    w = analyse(dict(url="https://x.et/megech", domain="x.et", title="Megech project nears completion", summary="The Megech dam in Amhara is 95 percent complete.",
                     lang="eng", ts=it["ts"], src="wp", eth_query=True))
    assert w and w["s"] == ["megech"] and w["m"], w
    print("selftest ok")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--hours", type=int, default=0)
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--shard", type=int)
    p.add_argument("--of", type=int, default=10)
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--skip", type=int, default=0)
    p.add_argument("--parts")
    o = p.parse_args()
    if o.selftest:
        selftest()
    elif o.shard is not None:
        shard(o.shard, o.of, o.days, o.skip)
    else:
        main(o.hours, o.parts)
