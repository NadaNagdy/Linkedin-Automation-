import sys
import os
import json
import random
from datetime import datetime
from dotenv import load_dotenv

# Add scripts directory to path
sys.path.append(os.path.join(os.getcwd(), 'scripts'))

from scraper import fetch_trends
from linkedin_poster import post_to_linkedin, post_comment
from opportunity_scraper import scrape_opportunities, scrape_medical_conferences
from content_filter import clean_post_text, hashtags_for, is_health_news, eligibility_score

# Load environment variables
load_dotenv(override=True)

# Two scheduled slots, two posts a day.
#
# morning: the global research post. This is the part of the page she likes and
#          what its About promises, so it keeps its own daily slot.
# evening: the post that is useful to her audience, alternating between
#          opportunities and conference coverage so neither needs a daily slot
#          of its own and the page never goes back to four or five posts a day.
SLOT_TYPES = {
    "morning": ["research"],
    "evening": ["opportunity", "conference"],
}

EGYPT_CONF_RE = ("egypt", "cairo", "giza", "alexandria", "elmohndseen", "sharm", "hurghada")


def load_config():
    config_path = os.path.join(os.getcwd(), 'config.json')
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        print("⚠️ config.json not found. Using defaults.")
        return {}
    except json.JSONDecodeError:
        print("❌ Error decoding config.json. Check syntax.")
        return {}


def load_history(history_file="history.json"):
    try:
        with open(history_file, "r") as hf:
            return json.load(hf)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def is_unposted(item, posted_urls):
    url = item.get("link") or item.get("url") or item.get("name", "")
    return url not in posted_urls


def pick_post_type(requested_type, slot, pools, today=None):
    """Decide which kind of post this run makes.

    An explicit --type always wins, so a manual workflow dispatch can post any
    type. A slot picks from its own list, trying each candidate in turn and
    falling back to the next one when a pool is empty.
    """
    if requested_type:
        return requested_type
    if not slot:
        return None

    types = list(SLOT_TYPES.get(slot, []))
    if not types:
        return None

    if slot == "evening" and len(types) > 1:
        # Alternate by calendar day so conference coverage keeps appearing
        # without being posted every single day.
        day = (today or datetime.now()).day
        start = day % len(types)
        types = types[start:] + types[:start]

    for candidate in types:
        if pools.get(candidate):
            return candidate
    return types[0]


def select_for_type(post_type, pools, config, posted_urls, today=None):
    """Pick the one item to post for this type. Empty dict means nothing fresh."""
    if post_type == "tool":
        all_tools = config.get("research_tools", [])
        unposted = [t for t in all_tools if t.get("name") not in posted_urls]
        available = unposted if unposted else all_tools
        if not available:
            return {}
        tool = random.choice(available)
        return {
            "title": tool["name"],
            "source": "Tool",
            "company": tool.get("description", ""),
            "url": "",
        }

    if post_type in ("research", "pubmed"):
        pubmed = [
            t for t in pools.get("research", [])
            if "pubmed" in t.get("source", "").lower() or "pubmed" in t.get("title", "").lower()
        ]
        pool = pubmed if (post_type == "pubmed" or pubmed) else pools.get("research", [])
        return random.choice(pool) if pool else {}

    if post_type == "opportunity":
        opps = pools.get("opportunity", [])
        if not opps:
            return {}
        # Favour what an Egyptian can actually apply to: Egypt first, then
        # remote or regional, then anything open to all nationalities.
        tiers = {}
        for item in opps:
            tiers.setdefault(eligibility_score(item), []).append(item)
        best = max(tiers)
        return random.choice(tiers[best])

    if post_type == "conference":
        conferences = pools.get("conference", [])
        if not conferences:
            return {}
        egypt = [
            c for c in conferences
            if any(k in f"{c.get('location', '')} {c.get('title', '')}".lower() for k in EGYPT_CONF_RE)
        ]
        non_who = [c for c in conferences if c.get("source") != "WHO"]
        return random.choice(egypt or non_who or conferences)

    # No type requested: anything that is still unposted.
    everything = []
    for pool in pools.values():
        everything.extend(pool)
    return random.choice(everything) if everything else {}


def build_research_prompt(item, prompts):
    """Research prompt: a short line in her voice, then the body.

    The voice line is the change that makes the post read like a person who
    works in the field rather than a translated abstract: it says what the
    finding means for practice in Egypt and the Gulf before the summary.
    """
    abstract = item.get("description", "")
    journal = item.get("company")
    if not journal or journal == "N/A":
        journal = "Medical Journal"

    template = prompts.get("research_generation")
    if template:
        return (template
                .replace("{journal}", journal)
                .replace("{article_title}", item.get("title", ""))
                .replace("{abstract}", abstract or ""))

    # Fallback if config.json is missing the prompt.
    return (
        "Write a LinkedIn post for an Arabic-first health-tech page read by doctors, nurses "
        "and pharmacists in Egypt and the Gulf.\n\n"
        f"Study published in {journal}: {item.get('title', '')}\n"
        + (f"Abstract: {abstract}\n" if abstract else "")
        + "\nPrint three blocks separated by a line containing only ---\n"
        "Block 1: one sentence of Egyptian Arabic, first person, under 20 words, on what this means "
        "for practice in Egypt and the Gulf.\n"
        "Block 2: 70-110 words of Arabic on the study and its practical impact.\n"
        "Block 3: 2-3 sentences of English, shorter.\n"
        "No markdown, no asterisks, no @mentions, at most one emoji."
    )


def split_voice_blocks(text):
    """Split the model's answer into (voice_line, body).

    Three blocks separated by '---': the voice line, the Arabic body, the
    English body. Anything unexpected falls back to the text as the body, so a
    model that ignores the format still produces a post.
    """
    if not text:
        return "", ""
    parts = [p.strip() for p in text.split("\n---") if p.strip()]
    if len(parts) >= 3:
        return parts[0], "\n\n".join(parts[1:])
    if len(parts) == 2:
        return parts[0], parts[1]
    return "", text.strip()


def assemble_post(post_type, ai_text, hashtags, is_research):
    """Build the final text. Research posts lead with the voice line."""
    if is_research:
        voice, body = split_voice_blocks(ai_text)
        if voice:
            return f"{voice}\n\n{body}\n\n{hashtags}"
        return f"{ai_text.strip()}\n\n{hashtags}"

    header = {
        "conference": "📅 Upcoming Conference / مؤتمر قادم",
        "opportunity": "🚀 New Opportunity / فرصة جديدة",
        "tool": "🎓 Global Insights / رؤى عالمية",
    }.get(post_type, "🔬 New Research / دراسة بحثية جديدة")
    return f"{header}\n\n{ai_text.strip()}\n\n{hashtags}"


def main():
    config = load_config()
    prompts = config.get("prompts", {})
    settings = config.get("settings", {})
    posting_config = config.get("posting", {})
    search_queries = config.get("search_queries", {})

    print(f"🚀 Starting {config.get('project_name', 'LinkedIn Automation Bot')}...")

    # Debug Token
    token = os.getenv("LINKEDIN_TOKEN")
    if token:
        print(f"🔑 Token loaded (Length: {len(token)})")
    else:
        print("❌ Token is NONE")

    # Which post this run makes
    slot = None
    requested_type = None
    for arg in sys.argv:
        if arg.startswith("--slot="):
            slot = arg.split("=", 1)[1].strip().lower()
        elif arg.startswith("--type="):
            requested_type = arg.split("=", 1)[1].strip().lower()

    if slot and slot not in SLOT_TYPES:
        print(f"::error::Unknown slot '{slot}'. Use one of: {', '.join(SLOT_TYPES)}")
        sys.exit(1)

    # 1. Fetch Trends
    print("🔍 Fetching latest trends...")
    trends = fetch_trends()

    # The general tech feed carries startup and event news too. Keep only the
    # items that are actually about health, medicine or health tech.
    before = len(trends)
    trends = [t for t in trends
              if not str(t.get("title", "")).startswith("Tech (Health):")
              or is_health_news(str(t.get("title", "")).replace("Tech (Health):", " "),
                                t.get("description", ""))]
    print(f"🧹 Kept {len(trends)} of {before} trend items on topic")

    # Load history
    history_file = "history.json"
    posted_urls = load_history(history_file)

    # 2. Fetch Opportunities
    print("🔍 Fetching opportunities...")
    opportunities = scrape_opportunities(queries=search_queries)
    conferences = scrape_medical_conferences()

    pools = {
        "research": [t for t in trends if is_unposted(t, posted_urls)],
        "opportunity": [o for o in opportunities if is_unposted(o, posted_urls)],
        "conference": [c for c in conferences if is_unposted(c, posted_urls)],
        "tool": [t for t in config.get("research_tools", []) if t.get("name") not in posted_urls],
    }

    post_type = pick_post_type(requested_type, slot, pools)
    if not post_type:
        # No slot and no type: keep the old behaviour and post anything that is
        # still unposted, so a plain manual run still does something useful.
        post_type = "any"

    print(f"🗓️  Slot: {slot or '(none)'} → post type: {post_type}")

    selected_article = select_for_type(post_type, pools, config, posted_urls)

    article_title = selected_article.get("title")
    if not article_title:
        print(f"⚠️ No fresh content available for a {post_type} post! Everything has already been posted.")
        sys.exit(0)

    article_url = selected_article.get("link") or selected_article.get("url", "")

    source = selected_article.get("source", "Trend")
    company = selected_article.get("company", "N/A")
    location = selected_article.get("location", "N/A")

    print(f"🎯 Selected Content: {article_title} ({source})")
    print(f"🔗 URL: {article_url}")

    openai_api_key = os.getenv("OPENAI_API_KEY")
    post_content = ""

    if openai_api_key:
        print("🤖 Generating content with OpenAI...")
        try:
            from openai import OpenAI
            client = OpenAI(api_key=openai_api_key)

            system_role = prompts.get("system_role", "You are a friendly, helpful colleague.")

            # Determine post type
            is_conference = '[Conference]' in article_title or source in ['WHO', 'ConferenceAlerts']
            is_tool = source == 'Tool'
            is_pubmed = source == 'PubMed' or 'pubmed' in article_url.lower() or 'Research (PubMed)' in article_title
            is_opportunity = (source in ['Wuzzuf', 'ReliefWeb', 'ScholarshipsAds', 'Internships'] or \
                             any(k in article_title.lower() for k in ['job', 'internship', 'scholarship'])) and not is_conference and not is_tool and not is_pubmed

            if is_tool:
                 user_prompt_template = prompts.get("tool_generation", "Write about this tool: {title}")
                 prompt = user_prompt_template.replace("{title}", article_title)\
                                              .replace("{description}", company)
            elif is_conference:
                 user_prompt_template = prompts.get("conference_generation", "Write a post about this conference: {title}")
                 prompt = user_prompt_template.replace("{title}", article_title)\
                                              .replace("{company}", company)\
                                              .replace("{location}", location)
            elif is_opportunity:
                 user_prompt_template = prompts.get("opportunity_generation", "Write a post about this opportunity: {title}")
                 prompt = user_prompt_template.replace("{title}", article_title)\
                                              .replace("{company}", company)\
                                              .replace("{location}", location)
            elif is_pubmed or post_type == "research":
                 prompt = build_research_prompt(selected_article, prompts)
            else:
                 user_prompt_template = prompts.get("content_generation", "Summarize this: '{article_title}'")
                 prompt = user_prompt_template.replace("{article_title}", article_title)

            completion = client.chat.completions.create(
                model=settings.get("openai_model", "gpt-4o-mini"),
                messages=[
                    {"role": "system", "content": system_role},
                    {"role": "user", "content": prompt}
                ]
            )

            ai_text = completion.choices[0].message.content.strip()

            # 3-5 relevant tags per post type, never the whole eleven-tag block
            hashtags = hashtags_for(post_type or "research", ai_text)

            # Research posts lead with the line in her voice; the rest keep a
            # light header. Nothing gets the old section labels.
            post_content = assemble_post(post_type, ai_text, hashtags,
                                         is_research=(is_pubmed or post_type == "research"))

            # LinkedIn renders no markdown: drop escaped asterisks, bold markers
            # and dead @mentions before anything is published.
            post_content = clean_post_text(post_content)

        except Exception as e:
            print(f"❌ OpenAI Error: {e}")
            print("⚠️ Skipping LinkedIn post to avoid publishing incomplete content.")
            return
    else:
        print("⚠️ OPENAI_API_KEY not found. Skipping AI generation.")
        post_content = f"📌 **Topic of the Day**\n\n{article_title}\n\n#TechNews"

    print("\n📝 Generated Post Content:")
    print(post_content)
    print("-" * 30)

    # 4. Post to LinkedIn
    author_key = posting_config.get("author_urn_env_key", "LINKEDIN_AUTHOR_URN")
    target_urn = os.getenv(author_key)

    # A missing author URN used to exit 0 with a green workflow and no post.
    if not target_urn:
        print(f"::error::No author URN: {author_key} is empty. Nothing was posted.")
        sys.exit(1)

    print(f"🚀 Posting to LinkedIn ({target_urn if target_urn else 'Default Profile'})...")

    response, final_author = post_to_linkedin(post_content, author_urn=target_urn)

    if response and response.status_code == 201:
        print("✅ Successfully posted to LinkedIn!")
        post_id = response.json().get('id')
        print(f"Post ID: {post_id}")

        # 5. Post Comment with Link
        if article_url and final_author:
            print("💬 Adding link in comments...")
            comment_text = f"🔗 Link: {article_url}"
             # If opportunity, emphasize applying
            if source in ['Wuzzuf', 'ReliefWeb', 'ScholarshipsAds', 'Internships']:
                 comment_text = f"🚀 للتقديم / Apply here: {article_url}"
            elif is_conference or source in ['WHO', 'ConferenceAlerts']:
                 comment_text = f"📅 للتسجيل والمشاركة / Register here: {article_url}"
            elif is_pubmed or 'pubmed' in article_url.lower():
                 comment_text = f"📄 رابط البحث الكامل / Read Full Paper: {article_url}"

            post_comment(post_id, comment_text, final_author)

        # Save to history
        posted_urls.append(article_url or article_title)
        with open(history_file, "w") as hf:
            json.dump(posted_urls, hf)


    else:
        print("❌ Failed to post.")
        if response is not None:
            print(f"Status Code: {response.status_code}")
            print(f"Response: {response.text}")
        # Exit with code 1 only if LinkedIn token is clearly invalid (401)
        if response is not None and response.status_code == 401:
            print("🔑 Token is expired or invalid. Please regenerate your LinkedIn token.")
            sys.exit(1)
        # For other errors (duplicate post, etc.) don't crash the workflow
        sys.exit(0)

if __name__ == "__main__":
    main()
