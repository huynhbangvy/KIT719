# tools.py
import os
import re
import time
import statistics
import logging
import requests
from difflib import get_close_matches
from functools import lru_cache
from typing import Dict, Optional, Tuple, List

# ---------- Logging ----------
# Lưu ý: KHÔNG gọi basicConfig ở thư viện, để app chính tự cấu hình.
LOG = logging.getLogger(__name__)

# ========= 1) Standardize job titles (OSCA 27 ICT) =========
CANONICAL_ROLES = {
    # 2711 Cyber Security Professionals
    "cyber security analyst": [
        "ict security analyst", "information security analyst",
        "cyber analyst", "security analyst", "threat analyst", "malware analyst"
    ],
    "cyber security engineer": [
        "ict security engineer", "information security engineer", "security engineer"
    ],
    "cyber security architect": [
        "enterprise security architect", "ict security architect", "security architect"
    ],
    "cyber security operations coordinator": [
        "cyber security operations manager", "ict security administrator",
        "incident responder", "security operations coordinator"
    ],
    "penetration tester": [
        "ethical hacker", "pentester"
    ],
    # 2712 Database & Systems Administrators
    "database administrator": ["dba", "ict database manager", "database analyst"],
    "systems administrator": ["ict systems manager", "sysadmin"],
    # 2721 ICT Network Professionals
    "ict network and systems engineer": [
        "ict network engineer", "network analyst", "systems integrator"
    ],
    "network administrator": ["network specialist", "network support"],
    "network architect": ["network designer"],
    # 2722 ICT Quality Engineers and Test Analysts
    "ict quality assurance engineer": [
        "quality analyst (ict)", "quality manager (ict)", "quality specialist (ict)",
        "it auditor", "systems auditor"
    ],
    "ict test analyst": [
        "software tester", "automation test engineer", "systems test engineer"
    ],
    "ict support engineer": ["support analyst"],
    # 2723 Telecommunications Engineers
    "telecommunications engineer": ["telecommunications network engineer"],
    # 2731 Digital Game and Web Developers
    "digital game developer": ["video game developer", "game developer", "game designer"],
    "web developer": ["web programmer"],
    # 2732 Business / Systems / Architects
    "ict business analyst": ["ict ba", "business systems analyst"],
    "solution architect": ["technical architect"],
    "systems analyst": [],
    # 2733 Software & Applications Engineers
    "cloud engineer": [],
    "devops engineer": [],
    "software engineer": [
        "software developer", "developer programmer", "analyst programmer",
        "application developer", "application engineer", "full stack developer",
        "ml engineer", "machine learning engineer", "ai engineer",
        "software architect", "blockchain developer", "it security developer",
        "database developer", "cloud developer"
    ],
    "cloud architect": ["cloud solution architect", "cloud infrastructure architect"],
}

# ========= 2) Major Australian cities =========
AU_CITIES = ["Hobart", "Sydney", "Melbourne", "Brisbane", "Adelaide", "Perth", "Canberra"]

# ========= 3) Mock salary dataset =========
SALARY_DB = {
    # 2711 Cyber Security
    "cyber security analyst": {"Hobart": 98000, "Sydney": 125000, "Melbourne": 122000},
    "cyber security engineer": {"Hobart": 102000, "Sydney": 130000, "Melbourne": 128000},
    "cyber security architect": {"Hobart": 130000, "Sydney": 160000, "Melbourne": 155000},
    "cyber security operations coordinator": {"Hobart": 112000, "Sydney": 138000},
    "penetration tester": {"Hobart": 110000, "Sydney": 145000, "Melbourne": 140000},
    # 2712 Database & Systems
    "database administrator": {"Hobart": 95000, "Sydney": 110000, "Melbourne": 108000},
    "systems administrator": {"Hobart": 90000, "Sydney": 105000, "Melbourne": 103000},
    # 2721 Network Professionals
    "ict network and systems engineer": {"Hobart": 98000, "Sydney": 120000, "Melbourne": 118000},
    "network administrator": {"Hobart": 92000, "Sydney": 107000, "Melbourne": 105000},
    "network architect": {"Hobart": 105000, "Sydney": 135000, "Melbourne": 132000},
    # 2722 Quality & Testing
    "ict quality assurance engineer": {"Hobart": 99000, "Sydney": 118000, "Melbourne": 116000},
    "ict test analyst": {"Hobart": 93000, "Sydney": 110000, "Melbourne": 108000},
    "ict support engineer": {"Hobart": 85000, "Sydney": 98000, "Melbourne": 96000},
    # 2723 Telecommunications
    "telecommunications engineer": {"Hobart": 98000, "Sydney": 120000, "Melbourne": 118000},
    # 2731 Digital Games & Web
    "digital game developer": {"Hobart": 90000, "Sydney": 115000, "Melbourne": 112000},
    "web developer": {"Hobart": 88000, "Sydney": 100000, "Melbourne": 98000},
    # 2732 Business & Systems
    "ict business analyst": {"Hobart": 102000, "Sydney": 125000, "Melbourne": 123000},
    "solution architect": {"Hobart": 125000, "Sydney": 155000, "Melbourne": 152000},
    "systems analyst": {"Hobart": 98000, "Sydney": 118000, "Melbourne": 116000},
    # 2733 Software & Applications
    "cloud engineer": {"Hobart": 112000, "Sydney": 138000, "Melbourne": 135000},
    "devops engineer": {"Hobart": 115000, "Sydney": 140000, "Melbourne": 138000},
    "software engineer": {"Hobart": 95000, "Sydney": 120000, "Melbourne": 115000},
    "cloud architect": {"Hobart": 120000, "Sydney": 150000, "Melbourne": 148000},
}

# ========= Helpers for display casing and city parsing =========

# Hiển thị đẹp (giữ ICT/AI/ML/DevOps)
CANONICAL_DISPLAY: Dict[str, str] = {
    k: (
        k.replace("ict", "ICT")
         .replace("ai", "AI")
         .replace("ml", "ML")
         .title()
         .replace("Ict", "ICT")
         .replace("Ai ", "AI ")
         .replace("Ml ", "ML ")
         .replace("Devops", "DevOps")
    )
    for k in CANONICAL_ROLES.keys()
}

# City aliases (map các biến thể phổ biến)
CITY_ALIASES: Dict[str, str] = {
    "hobart": "Hobart",
    "sydney": "Sydney",
    "melbourne": "Melbourne",
    "brisbane": "Brisbane",
    "adelaide": "Adelaide",
    "perth": "Perth",
    "canberra": "Canberra",
    "act": "Canberra",          # shorthand
    "gold coast": "Brisbane",   # gán về thị trường lớn gần nhất
}

# Precompiled regex
CITY_PAT = re.compile(r"\b(" + "|".join(map(re.escape, CITY_ALIASES.keys())) + r")\b", re.I)
IN_CITY_PAT = re.compile(r"\bin\s+([a-zA-Z]+(?:\s+[a-zA-Z]+)?)\b", re.I)

# Build alias (canonical, alias) pairs cho role matching
def _alias_pairs() -> List[Tuple[str, str]]:
    pairs: List[Tuple[str, str]] = []
    for canon, aliases in CANONICAL_ROLES.items():
        pairs.append((canon, canon))
        for a in aliases:
            pairs.append((canon, a))
    # short-hands bổ sung
    extras = [
        ("devops engineer", "sre"),
        ("ict quality assurance engineer", "qa"),
        ("penetration tester", "pentest"),
        ("ict business analyst", "ba"),
    ]
    pairs.extend(extras)
    return pairs

ROLE_ALIAS_PAIRS: List[Tuple[str, str]] = _alias_pairs()

def _word_in(text: str, needle: str) -> bool:
    """Kiểm tra theo word-boundary để tránh match chuỗi con ngoài ý muốn."""
    return re.search(rf"\b{re.escape(needle)}\b", text) is not None

# ========= 4) Normalize user input (role & location) =========

def _normalise_role(raw: str) -> str:
    """
    Chuẩn hóa role về canonical trong CANONICAL_ROLES.
    Ưu tiên: canonical (word boundary) → alias (word boundary) → fuzzy (difflib).
    Không match thì trả raw (để Adzuna still try).
    """
    t = raw.lower().strip()
    if not t:
        return t

    # 1) canonical exact
    for canon in CANONICAL_ROLES.keys():
        if _word_in(t, canon):
            return canon

    # 2) alias exact
    for canon, alias in ROLE_ALIAS_PAIRS:
        if _word_in(t, alias):
            return canon

    # 3) fuzzy match
    candidates = list(CANONICAL_ROLES.keys()) + [a for _, a in ROLE_ALIAS_PAIRS]
    close = get_close_matches(t, candidates, n=1, cutoff=0.86)
    if close:
        guess = close[0]
        for canon, alias in ROLE_ALIAS_PAIRS:
            if alias == guess:
                return canon
        if guess in CANONICAL_ROLES:
            return guess

    return raw

def _parse_role_location(text: str) -> Tuple[str, str]:
    """
    Tách role và location từ free-text.
    - Ưu tiên nhận diện city bằng token trực tiếp (CITY_PAT), sau đó mới 'in <city>'.
    - Loại bỏ các token thành phố khỏi phần role trước khi normalize.
    - Mặc định 'Hobart' nếu không tìm thấy.
    """
    t = text.strip()
    t_low = t.lower()

    # 1) tìm city trực tiếp
    city = "Hobart"
    m2 = CITY_PAT.search(t_low)
    if m2:
        city = CITY_ALIASES.get(m2.group(1).lower(), city)
    else:
        # 2) thử 'in <city>'
        m = IN_CITY_PAT.search(t_low)
        if m:
            city_guess = m.group(1).strip().lower()
            city = CITY_ALIASES.get(city_guess, city)

    # 3) làm sạch phần role: bỏ 'in <city>' và mọi token city còn lại
    role_part = IN_CITY_PAT.sub("", t_low)
    role_part = CITY_PAT.sub("", role_part)

    # Giữ các ký tự cần thiết: chữ, số, khoảng trắng, -, +, #, /, .
    role_part = re.sub(r"[^a-z0-9\s+\#/\.\-]", " ", role_part).strip()
    role_part = re.sub(r"\s{2,}", " ", role_part)

    role = _normalise_role(role_part)
    return role, city

# ========= 5) Adzuna live API (real-time salary lookup) =========

def _adzuna_keys() -> Tuple[Optional[str], Optional[str]]:
    """Lấy Adzuna APP_ID/APP_KEY từ env."""
    return os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")

def _trimmed_median(values: List[float]) -> Optional[int]:
    """Median sau khi trim 10% 2 đầu để giảm outlier ảnh hưởng."""
    if not values:
        return None
    values = sorted(values)
    k = max(1, int(0.1 * len(values)))
    trimmed = values[k:-k] if len(values) > 2 * k else values
    return int(statistics.median(trimmed)) if trimmed else None

def _percentile(vals: List[float], p: float) -> Optional[int]:
    if not vals:
        return None
    s = sorted(vals)
    idx = int((len(s) - 1) * p)
    return int(s[idx])

@lru_cache(maxsize=256)
def _adzuna_salary(role: str, location: str) -> Optional[Dict]:
    """
    Gọi Adzuna AU để lấy median:
    - Dùng headers đúng (Accept: application/json)
    - Phân trang tối đa 3 trang, có retry/backoff nhẹ khi 429
    - Dùng midpoint (min/max) hoặc predicted salary khi cần
    - Trả None nếu mẫu quá ít hoặc lỗi
    """
    app_id, app_key = _adzuna_keys()
    if not app_id or not app_key:
        LOG.info("Adzuna credentials not found; skipping live lookup.")
        return None

    session = requests.Session()
    headers = {"Accept": "application/json"}
    url = "https://api.adzuna.com/v1/api/jobs/au/search/{page}"
    params_base = {
        "app_id": app_id,
        "app_key": app_key,
        "results_per_page": 50,
        "what": role,        # raw/normalized role
        "where": location,   # AU city
    }

    mids: List[float] = []
    last_resp_url: Optional[str] = None

    try:
        backoff = 0.5
        for page in (1, 2, 3):
            params = dict(params_base)
            # retry tối đa 3 lần cho mỗi trang
            for attempt in range(3):
                resp = session.get(url.format(page=page), params=params, headers=headers, timeout=10)
                if resp.status_code == 429 and attempt < 2:
                    LOG.warning("Adzuna rate-limited; retrying (attempt %d) ...", attempt + 1)
                    time.sleep(backoff)
                    backoff *= 2
                    continue
                resp.raise_for_status()
                break

            data = resp.json() or {}
            last_resp_url = resp.url

            results = data.get("results", []) or []
            if not results:
                break  # hết dữ liệu

            page_mids: List[float] = []
            for it in results:
                lo, hi = it.get("salary_min"), it.get("salary_max")
                if isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and hi >= lo:
                    page_mids.append((float(lo) + float(hi)) / 2.0)

            # fallback: predicted salaries
            if not page_mids:
                for it in results:
                    if str(it.get("salary_is_predicted", "0")) == "1":
                        sal = it.get("salary")
                        if isinstance(sal, (int, float)):
                            page_mids.append(float(sal))

            mids.extend(page_mids)

        # yêu cầu tối thiểu 3 mẫu (nới lỏng cho thị trường nhỏ)
        if len(mids) < 3:
            LOG.info("Adzuna too few samples (%d) for role=%s, city=%s", len(mids), role, location)
            return None

        med = _trimmed_median(mids)
        if med is None:
            return None

        p25 = _percentile(mids, 0.25) if len(mids) >= 4 else None
        p75 = _percentile(mids, 0.75) if len(mids) >= 4 else None

        role_display = CANONICAL_DISPLAY.get(role, role.title())
        return {
            "ok": True,
            "role": role_display,
            "location": location,
            "median_salary": med,
            "currency": "AUD",
            "samples": len(mids),
            "p25": p25,
            "p75": p75,
            "source": "Adzuna AU (live)",
            "source_url": last_resp_url,
        }
    except requests.RequestException as e:
        LOG.error("Adzuna error: %s", e)
        return None

# ========= 6) Public API for app integration =========

def get_salary_stats(query: str) -> Dict:
    """
    API chính gọi từ chatbot/app.
    - Parse query → gọi live Adzuna trước → fallback mock nếu cần.
    Trả về dict:
      ok (bool), role (str), location (str), median_salary (int),
      currency (str), samples/p25/p75/source_url (nếu live), source (str)
    hoặc {ok: False, message: "..."} khi không có dữ liệu.
    """
    role, location = _parse_role_location(query)

    # 1) Adzuna live
    live = _adzuna_salary(role, location)
    if live:
        return live

    # 2) Fallback mock
    key = role if role in SALARY_DB else None

    # partial/word-boundary match (2 chiều)
    if not key:
        for k in SALARY_DB:
            if _word_in(k, role) or _word_in(role, k):
                key = k
                break

    if not key:
        return {"ok": False, "message": f"Sorry, salary information for '{role}' is not available."}

    value = SALARY_DB[key].get(location)
    inferred_location = False
    if value is None:
        # chọn thị trường lớn gần nhất để bớt bias Hobart-only
        for city in ("Sydney", "Melbourne", "Brisbane", "Adelaide", "Perth", "Canberra", "Hobart"):
            if city in SALARY_DB[key]:
                value = SALARY_DB[key][city]
                inferred_location = (city != location)
                location = city
                break

    role_display = CANONICAL_DISPLAY.get(key, key.title())
    resp = {
        "ok": True,
        "role": role_display,
        "location": location,
        "median_salary": int(value) if isinstance(value, (int, float)) else value,
        "currency": "AUD",
        "source": "Mock dataset (KIT719)",
    }
    if inferred_location:
        resp["inferred_location"] = True
    return resp
