import requests
from bs4 import BeautifulSoup
import logging
from datetime import datetime
import random
import re

from content_filter import is_health, is_health_opportunity, is_official_event

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

def get_headers():
    # Rotate user agents to avoid detection
    user_agents = [
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
        'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36'
    ]
    return {
        'User-Agent': random.choice(user_agents),
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
        'Accept-Encoding': 'gzip, deflate',
        'Referer': 'https://www.google.com/'
    }

def is_health_related(title, company=""):
    """Checks if a job title or company is health/medical/pharma related."""
    text = f"{title} {company}".lower()
    keywords = [
        'medic', 'health', 'clinic', 'pharma', 'doctor', 'nurse', 'nursing',
        'hospital', 'biotech', 'patient', 'dental', 'dentist', 'nutrition', 'diet',
        'lab', 'laboratory', 'pathology', 'radiology', 'therapy', 'therapist',
        'epidemiolog', 'surgery', 'surgical', 'care', 'cardio', 'pediatric',
        'oncology', 'biomedic', 'healthcare', 'sanofi', 'eva pharma', 'novartis',
        'andalous', 'pfizer', 'astrazeneca', 'gsk', 'roche', 'bayer', 'abbott',
        'hikma', 'amoun', 'eiphico', 'sedico', 'saudi german', 'cleopatra', 'dar al fouad',
        'who', 'msf', 'unicef', 'unfpa', 'biochem', 'chemist', 'physician',
        'pharmacovigilance', 'qppv', 'regulatory affairs', 'clinical research', 'cra'
    ]
    return any(k in text for k in keywords)

def scrape_wuzzuf_jobs(query="medical", category="Job"):
    """Scrapes jobs/internships from Wuzzuf."""
    url = f"https://wuzzuf.net/search/jobs/?q={query.replace(' ', '+')}&a=hpb"
    print(f"Scraping Wuzzuf ({category}): {url}")
    try:
        response = requests.get(url, headers=get_headers(), timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, 'html.parser')
        
        jobs = []
        job_cards = soup.find_all('div', class_='css-ghe2tq')
        
        if not job_cards:
            job_cards = soup.select('div.e1v1l3u10') 

        for card in job_cards:
            title_elem = card.select_one('h2 a')
            company_elem = card.select_one('div.css-1k5ee52 a') 
            location_elem = card.select_one('span.css-16x61xq')
            date_elem = card.select_one('div.css-eg55jf') 
            
            if title_elem:
                title = title_elem.text.strip()
                company = company_elem.text.strip().rstrip(' -') if company_elem else "N/A"
                
                link = title_elem['href']
                location = location_elem.text.strip() if location_elem else "N/A"

                # Health work only, and only where she can take it: Egypt, remote
                # or the region. Drops HR, accounting, legal, design and the other
                # roles these sites return for a health search.
                if not is_health_opportunity(title, company, location):
                    continue
                date_posted = date_elem.text.strip() if date_elem else datetime.now().strftime("%Y-%m-%d")

                full_link = link if link.startswith('http') else f"https://wuzzuf.net{link}"
                
                # Check for freshness (today, hours, days ago, or this month)
                is_fresh = any(x in date_posted.lower() for x in ["now", "hour", "today", "minute", "day", "days", "2026-10", "oct"])
                
                jobs.append({
                    'title': f"[{category}] {title}", 
                    'company': company,
                    'location': location,
                    'link': full_link,
                    'date_posted': date_posted,
                    'source': 'Wuzzuf',
                    'is_fresh': is_fresh
                })
                
        logging.info(f"Scraped {len(jobs)} {category} from Wuzzuf (after health and Egypt/remote filter)")
        return jobs
    except Exception as e:
        logging.error(f"Error scraping Wuzzuf ({category}): {str(e)}")
        return []

def scrape_reliefweb_jobs(query="health", category="Job"):
    """Scrapes jobs/internships from ReliefWeb prioritizing Egypt and Remote."""
    jobs = []
    urls = [
        f"https://reliefweb.int/jobs?search={query.replace(' ', '+')}&country=82",
        f"https://reliefweb.int/jobs?search={query.replace(' ', '+')}&telework=1"
    ]
    for url in urls:
        print(f"Scraping ReliefWeb ({category}): {url}")
        try:
            response = requests.get(url, headers=get_headers(), timeout=15)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, 'html.parser')
            
            job_cards = soup.select('article.rw-river-article')
            for card in job_cards[:8]:
                title_elem = card.select_one('.rw-river-article__title a')
                org_elem = card.select_one('.rw-entity-meta__tag-value--source a')
                location_elem = card.select_one('.rw-entity-country-slug a') 
                date_elem = card.select_one('.rw-entity-meta__tag-value--posted time')
                
                if title_elem:
                    title = title_elem.text.strip()
                    link = title_elem['href']
                    company = org_elem.text.strip() if org_elem else "N/A"
                    location = location_elem.text.strip() if location_elem else ("Egypt" if "country=82" in url else "Remote")
                    if "telework=1" in url and "remote" not in location.lower():
                        location = f"{location} (Remote)" if location != "N/A" else "Remote"

                    # Same rule as Wuzzuf: health field, Egypt or remote only.
                    if not is_health_opportunity(title, company, location):
                        continue
                    date_posted = date_elem.text.strip() if date_elem else datetime.now().strftime("%Y-%m-%d")

                    is_fresh = any(x in date_posted.lower() for x in ["oct", "2026", "now", "today", "hour", "day"])

                    jobs.append({
                        'title': f"[{category}] {title}", 
                        'company': company,
                        'location': location,
                        'link': link,
                        'date_posted': date_posted,
                        'source': 'ReliefWeb',
                        'is_fresh': is_fresh
                    })
        except Exception as e:
            logging.error(f"Error scraping ReliefWeb ({category}): {str(e)}")
    
    logging.info(f"Scraped {len(jobs)} {category} from ReliefWeb (after health and Egypt/remote filter)")
    return jobs

def scrape_scholarships(query="medical"):
    """Scrapes scholarships from ScholarshipsAds."""
    url = f"https://www.scholarshipsads.com/?s={query.replace(' ', '+')}" 
    print(f"Scraping ScholarshipsAds: {url}")
    try:
        response = requests.get(url, headers=get_headers(), timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, 'html.parser')
        
        scholarships = []
        cards = soup.select('div.card-scholarships')
        
        for card in cards:
            title_elem = card.select_one('h5.card-title a')
            date_elem = card.select_one('span.card-date')
            
            if title_elem:
                title = title_elem.text.strip()
                link = title_elem['href']
                date_posted = date_elem.text.strip() if date_elem else datetime.now().strftime("%Y-%m-%d")

                # Health and medical fields only. Drops business administration,
                # MBA, law and the other awards this site returns for "medical".
                if not is_health(title):
                    continue

                scholarships.append({
                    'title': f"[Scholarship] {title}",
                    'company': "ScholarshipsAds", 
                    'location': "See Details",
                    'link': link,
                    'date_posted': date_posted,
                    'source': 'ScholarshipsAds',
                    'is_fresh': True
                })
                
        logging.info(f"Scraped {len(scholarships)} scholarships from ScholarshipsAds (health fields only)")
        return scholarships
    except Exception as e:
        logging.error(f"Error scraping ScholarshipsAds: {str(e)}")
        return []

def scrape_ahram_health(url="https://english.ahram.org.eg/Portal/54/0/Health.aspx"):
    """Scrapes health news from Ahram Online."""
    print(f"Scraping Ahram Online: {url}")
    try:
        response = requests.get(url, headers=get_headers(), timeout=15)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.content, 'html.parser')
        news = []
        
        links = soup.find_all('a', href=True)
        count = 0
        for a in links:
            if count >= 5: break
            href = a['href']
            text = a.text.strip()
            
            if len(text) > 20 and "/News/" in href and "Health" not in text: 
                if not href.startswith("http"):
                    href = "https://english.ahram.org.eg" + href
                
                if not any(n['link'] == href for n in news):
                    news.append({
                        'title': f"[News] {text}",
                        'company': "Ahram Online",
                        'location': "Egypt",
                        'link': href,
                        'date_posted': datetime.now().strftime("%Y-%m-%d"),
                        'source': 'Ahram Online',
                        'is_fresh': False # Can't determine freshness easily
                    })
                    count += 1
        return news
    except Exception as e:
        logging.error(f"Error scraping Ahram Online: {str(e)}")
        return []

def scrape_internships(query="medical internship"):
    """Scrapes internships from various sources."""
    print(f"🔎 Scraping Internships prioritizing Egypt and Remote...")
    internships = []
    
    for q in ["medical internship", "pharmacy internship", "health internship", "nursing internship"]:
        internships.extend(scrape_wuzzuf_jobs(q, category="Internship"))
    internships.extend(scrape_reliefweb_jobs("internship", category="Internship"))
    internships.extend(scrape_reliefweb_jobs("nursing internship", category="Internship"))
    
    return internships

def scrape_medical_conferences():
    """Verifiable health events from official organisers only.

    The paid listings aggregator is gone: it produced events nobody could check,
    and the post told her audience to register for them. WHO's own calendar is
    the source now, and an event only posts when it comes from an official
    domain.
    """
    conferences = []
    headers = get_headers()

    # What a clinician would actually attend, and internal meetings that are not.
    audience_re = re.compile(
        r"webinar|forum|conference|summit|symposium|workshop|launch|guideline|"
        r"training|course|masterclass|roundtable|dialogue|briefing|day",
        re.IGNORECASE,
    )
    internal_re = re.compile(
        r"expert committee|advisory group|working group|consultation|"
        r"inn consultation|drug statistics|governance|executive board|"
        r"regional committee|steering",
        re.IGNORECASE,
    )

    url_who = "https://www.who.int/news-room/events"
    print(f"Scraping WHO Events: {url_who}")
    for attempt in range(2):
        try:
            response = requests.get(url_who, headers=headers, timeout=25)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, 'html.parser')

            for a in soup.find_all('a', href=True):
                href = a['href']
                if '/news-room/events/detail/' not in href:
                    continue
                title = re.sub(' +', ' ', a.text.strip().replace('\n', ' '))
                # the listing appends the date and place to the title
                title = re.split(r'\s+\d{1,2}\s+[A-Z][a-z]+\s+20\d\d', title)[0].strip()
                if len(title) <= 10:
                    continue
                full_link = href if href.startswith('http') else f"https://www.who.int{href}"
                if not is_official_event(full_link):
                    continue
                # skip anything already past, the calendar keeps old listings up
                date_match = re.search(r'/detail/(\d{4})/(\d{2})/(\d{2})/', full_link)
                if date_match:
                    event_date = datetime(int(date_match.group(1)), int(date_match.group(2)), int(date_match.group(3)))
                    if event_date.date() < datetime.now().date():
                        continue
                if any(c['link'] == full_link for c in conferences):
                    continue
                conferences.append({
                    'title': f"[Conference] {title}",
                    'company': "World Health Organization (WHO)",
                    'location': "Global/Virtual",
                    'link': full_link,
                    'date_posted': datetime.now().strftime("%Y-%m-%d"),
                    'source': 'WHO',
                    'is_fresh': True
                })
            break
        except Exception as e:
            logging.warning(f"Attempt {attempt + 1} failed scraping WHO Events: {str(e)}")

    # Prefer the ones a health professional would attend; keep the rest only if
    # nothing better exists, and never an internal committee meeting.
    audience = [c for c in conferences
                if audience_re.search(c['title']) and not internal_re.search(c['title'])]
    if audience:
        conferences = audience
    else:
        conferences = [c for c in conferences if not internal_re.search(c['title'])]

    logging.info(f"Verified health events scraped: {len(conferences)}")
    return conferences

def scrape_opportunities(queries=None):
    if queries is None:
        queries = {} 
        
    all_opportunities = []
    
    # 1. Jobs from Wuzzuf (Egypt medical, nursing, clinical research, pharmacist, public health)
    wuzzuf_queries = ['medical', 'nurse', 'nursing', 'clinical research', 'pharmacist', 'public health']
    for q in wuzzuf_queries:
        all_opportunities.extend(scrape_wuzzuf_jobs(q, category="Job"))

    # 2. Jobs from ReliefWeb (Egypt & Remote, health & nursing)
    q_relief = queries.get('reliefweb', 'health')
    all_opportunities.extend(scrape_reliefweb_jobs(q_relief, category="Job"))
    all_opportunities.extend(scrape_reliefweb_jobs("nursing", category="Job"))

    # 3. Scholarships
    q_scholar = queries.get('scholarships', 'medical')
    all_opportunities.extend(scrape_scholarships(q_scholar))

    # 4. Internships (Egypt & Remote)
    all_opportunities.extend(scrape_internships())

    # 5. Ahram
    q_ahram = queries.get('ahram_category_url')
    if q_ahram:
        all_opportunities.extend(scrape_ahram_health(q_ahram))
    else:
        all_opportunities.extend(scrape_ahram_health())
    
    # Deduplicate by link
    seen_links = set()
    unique_opps = []
    for item in all_opportunities:
        link = item.get('link')
        if link and link not in seen_links:
            seen_links.add(link)
            unique_opps.append(item)
            
    return unique_opps
