"""Content filters and post formatting for the HealthTech News automation.

Three jobs:
1. Keep opportunities and events on-topic and in-region (health / health-tech /
   public health / medical content, open to Egypt or remote).
2. Keep events on official organiser sources only.
3. Clean the generated text so it reads like a post, not like escaped markdown.
"""

import re
from urllib.parse import urlparse

# ---------------------------------------------------------------- health words

# Word-stem patterns, not bare substrings: "care" must not match "career",
# "who" must not match "whoever", "lab" must not match "collaborate".
HEALTH_PATTERNS = [
    r"medic(?:al|ine|ation)",
    r"health(?:care|tech|technews)?",
    r"public health",
    r"global health",
    r"digital health",
    r"health informatics",
    r"health education",
    r"health promotion",
    r"health policy",
    r"health econom\w*",
    r"health data",
    r"clinic(?:al|s)?",
    r"pharma(?:cy|ceutical|ceuticals|covigilance)?",
    r"nurs(?:e|es|ing)",
    r"hospital",
    r"patients?",
    r"dental|dentist\w*",
    r"nutrition|dietitian|dietician|dietary",
    r"laborator(?:y|ies)",
    r"pathology",
    r"radiol\w*",
    r"therap(?:y|ies|ist|ists)",
    r"physiotherap\w*",
    r"epidemiolog\w*",
    r"surger(?:y|ies|on|ons|ical)",
    r"cardio\w*",
    r"p(?:a)?ediatric\w*",
    r"oncolog\w*",
    r"biomedical|biotech\w*",
    r"physician|physicians",
    r"midwif(?:e|es|ery)",
    r"medical writing|medical content|medical translat\w*",
    r"clinical research|clinical trial\w*|clinical operations",
    r"biostatistic\w*",
    r"regulatory affairs",
    r"medical device\w*",
    r"telemedicine|telehealth",
    r"mental health|psycholog\w*|psychiatr\w*",
    r"immunolog\w*|microbiolog\w*|genetic\w*|virolog\w*",
    r"occupational health",
    r"medical insurance|medical billing|medical coding",
    r"pharmacist|pharmacy technician",
    r"medical representative|medical science liaison",
    r"health sciences?",
]

HEALTH_RE = re.compile("|".join(HEALTH_PATTERNS), re.IGNORECASE)

# Roles and fields that are not health work even when the site's search
# returns them for a health query. These win over a health word.
OFF_TOPIC_RE = re.compile(
    r"business administration|mba\b|human resources|\bhr\b|accounting|accountant|"
    r"\blegal\b|lawyer|\blaw\b|graphic|designer|design\b|architect|"
    r"customer service|call cent(?:er|re)|data entry|receptionist|secretary|"
    r"logistics|procurement|supply chain|driver|cleaner|security guard|"
    r"\baudit\w*|\bfinance\b|financial analyst|bank\b|"
    r"\bpr\b|public relations|social media|content creator|"
    r"civil engineer|mechanical engineer|electrical engineer|software engineer|"
    r"sales executive|business development",
    re.IGNORECASE,
)

# Where the opportunity has to be open: Egypt, or remote, or the region she works in.
REGION_RE = re.compile(
    r"egypt|cairo|giza|alexandria|mansoura|assiut|asyut|tanta|luxor|aswan|"
    r"ismailia|port said|suez|monufya|menoufia|sharqia|dakahlia|"
    r"remote|telework|work from home|wfh|virtual|online|anywhere|"
    r"mena|middle east|north africa|gulf|saudi|uae|emirates|qatar|kuwait|"
    r"bahrain|oman|jordan|lebanon|morocco|tunisia|algeria|iraq|sudan|libya",
    re.IGNORECASE,
)

# Egypt, as a place to work: used to rank what she can actually apply to.
EGYPT_RE = re.compile(
    r"egypt|cairo|giza|alexandria|mansoura|assiut|asyut|tanta|luxor|aswan|"
    r"ismailia|port said|suez|monufya|menoufia|sharqia|dakahlia|"
    r"6th of october|new cairo|sheikh zayed|nasr city",
    re.IGNORECASE,
)

REMOTE_RE = re.compile(
    r"remote|telework|work from home|wfh|virtual|online|anywhere",
    re.IGNORECASE,
)

# The wider region she works in, when the post is not Egypt-based.
REGION_WIDE_RE = re.compile(
    r"mena|middle east|north africa|gulf|saudi|uae|emirates|qatar|kuwait|"
    r"bahrain|oman|jordan|lebanon|morocco|tunisia|algeria|iraq|sudan|libya|africa",
    re.IGNORECASE,
)

# Awards and posts that say out loud that anyone may apply.
GLOBAL_OPEN_RE = re.compile(
    r"all nationalit|any nationalit|international (?:students|applicants|candidates)|"
    r"developing countr|open worldwide|global programme|global program",
    re.IGNORECASE,
)

# Restricted to another country's citizens: still posted, but last.
OTHER_NATIONALS_RE = re.compile(
    r"(?:only|exclusively)\s+(?:for\s+)?(?:us|u\.s\.|british|uk|canadian|australian|"
    r"nigerian|indian|pakistani)\s+(?:citizens|nationals)|"
    r"(?:citizens|nationals)\s+of\s+(?:the\s+)?(?:united states|uk|united kingdom|"
    r"canada|australia|nigeria|india|pakistan)",
    re.IGNORECASE,
)

# Official organiser domains for events. Anything else is not posted.
OFFICIAL_EVENT_DOMAINS = (
    "who.int",
    "emro.who.int",
    "mohp.gov.eg",
    "edu.eg",
    "gov.eg",
)


def is_health(text):
    """True when the text names a health, health-tech or medical field."""
    if not text:
        return False
    if OFF_TOPIC_RE.search(text) and not re.search(
        r"medical|clinical|health|nurs|pharma", text, re.IGNORECASE
    ):
        return False
    return bool(HEALTH_RE.search(text))


def in_region(text):
    """True when the text shows Egypt, remote, or the MENA region."""
    return bool(text) and bool(REGION_RE.search(text))


def is_health_opportunity(title, company="", location=""):
    """Health work in her region only."""
    blob = " ".join(x for x in (title, company, location) if x)
    if not is_health(blob):
        return False
    return in_region(blob)


def is_health_news(title, summary=""):
    """Health/health-tech news item, used to keep general tech feeds on topic."""
    return is_health(f"{title} {summary}")


def eligibility_score(item):
    """How likely an Egyptian can actually apply: 3 best, 0 last.

    Egypt-based first, then remote or regional, then anything that says it is
    open to all nationalities. A posting limited to another country's citizens
    is still allowed, but it goes to the back of the queue.
    """
    blob = " ".join(str(item.get(k, "")) for k in ("title", "company", "location"))
    if OTHER_NATIONALS_RE.search(blob):
        return 0
    if EGYPT_RE.search(blob):
        return 3
    if REMOTE_RE.search(blob) or REGION_WIDE_RE.search(blob):
        return 2
    if GLOBAL_OPEN_RE.search(blob):
        return 1
    return 0


def is_official_event(url):
    """Events must come from an official organiser domain."""
    if not url:
        return False
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in OFFICIAL_EVENT_DOMAINS)


# ------------------------------------------------------------------ formatting

_MENTION_RE = re.compile(r"(?<![\w.])@[A-Za-z][\w.&'\-]*")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"[ \t]+([,؛:.!?])")
_MANY_BLANKS_RE = re.compile(r"\n{3,}")


def clean_post_text(text):
    """Turn model output into a post that renders properly on LinkedIn.

    LinkedIn shows no markdown, so escaped asterisks and bold markers are
    noise, and @name tags that are not real LinkedIn mentions are dead text.
    """
    if not text:
        return ""
    out = text.replace("\\r\\n", "\n")
    # unescape markdown first, then drop the markers themselves
    out = re.sub(r"\\([\\`*_{}\[\]()#+\-.!])", r"\1", out)
    out = re.sub(r"\*\*(.+?)\*\*", r"\1", out, flags=re.DOTALL)
    out = re.sub(r"(?m)^\s*\*\s+", "• ", out)          # "* item" -> "• item"
    out = re.sub(r"__(.+?)__", r"\1", out, flags=re.DOTALL)
    out = out.replace("**", "")
    # dead @mentions, but never touch an email address
    out = _MENTION_RE.sub("", out)
    out = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", out)
    # drop hashtag-only lines: the post appends its own three or four tags
    kept = []
    for line in out.split("\n"):
        tokens = line.split()
        if tokens and all(tok.startswith("#") for tok in tokens):
            continue
        kept.append(line)
    out = "\n".join(kept)
    out = re.sub(r"[ \t]+\n", "\n", out)
    out = _MANY_BLANKS_RE.sub("\n\n", out)
    out = re.sub(r"\n{2,}(?=[•#])", "\n", out)
    return out.strip()


HASHTAGS = {
    "research": "#HealthTech #MedicalResearch #PublicHealth",
    "healthtech": "#HealthTech #DigitalHealth #PublicHealth",
    "tool": "#ResearchTools #HealthTech #MedicalResearch",
    "opportunity": "#HealthJobs #Egypt #PublicHealth",
    "conference": "#HealthTech #GlobalHealth #MedicalEducation",
}


def hashtags_for(post_type, text=""):
    """Three to five relevant tags, never the full eleven-tag block."""
    tags = HASHTAGS.get(post_type, "#HealthTech #Healthcare")
    if post_type == "opportunity" and re.search(r"nurs", text or "", re.IGNORECASE):
        tags = "#Nursing #HealthJobs #Egypt"
    if post_type == "conference" and re.search(r"egypt|cairo|giza", text or "", re.IGNORECASE):
        tags = "#HealthTech #Egypt #MedicalConference"
    return tags
