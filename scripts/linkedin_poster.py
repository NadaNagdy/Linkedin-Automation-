import requests
import os
import re
from dotenv import load_dotenv

load_dotenv(override=True)

# Posts go to this company page only, never to a personal profile
PAGE_URN = "urn:li:organization:111716442"

def get_page_urn():
    urn = (os.getenv("LINKEDIN_ORG_URN") or "").strip() or PAGE_URN
    if urn.isdigit():
        urn = f"urn:li:organization:{urn}"
    return urn if re.fullmatch(r"urn:li:organization:\d+", urn) else None

def post_to_linkedin(content):
    access_token = (os.getenv("LINKEDIN_TOKEN") or "").strip()
    if not access_token:
        print("❌ نقص في البيانات: LINKEDIN_TOKEN غير موجود")
        return None, None

    final_author = get_page_urn()
    if not final_author:
        print("❌ LINKEDIN_ORG_URN لازم يكون urn:li:organization:ID. لم يتم النشر.")
        return None, None

    print(f"🚀 Author URN: {final_author}")

    url = "https://api.linkedin.com/v2/ugcPosts"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0"
    }
    
    post_data = {
        "author": final_author,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {"text": content},
                "shareMediaCategory": "NONE"
            }
        },
        "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"}
    }
    
    try:
        response = requests.post(url, headers=headers, json=post_data, timeout=30)
        return response, final_author
    except Exception as e:
        print(f"❌ خطأ اتصال: {e}")
        return None, final_author

def post_comment(object_urn, comment_text, author_urn):
    """
    Posts a comment on a LinkedIn share or UGC post.
    """
    access_token = os.getenv("LINKEDIN_TOKEN")
    if access_token: access_token = access_token.strip()
    if not access_token:
        print("❌ Token missing for comment.")
        return None

    # URL encode the URN for the endpoint
    # The endpoint is /socialActions/{urn}/comments
    # If URN has colons, they might need encoding, but requests usually handles it if passed in URL path correctly?
    # Actually, LinkedIn API expects the URN as part of the path.
    # Example: https://api.linkedin.com/v2/socialActions/urn%3Ali%3Ashare%3A123/comments
    
    import urllib.parse
    encoded_urn = urllib.parse.quote(object_urn)
    url = f"https://api.linkedin.com/v2/socialActions/{encoded_urn}/comments"
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0"
    }
    
    payload = {
        "actor": author_urn,
        "message": {
            "text": comment_text
        }
    }
    
    try:
        print(f"💬 Posting comment on {object_urn} as {author_urn}...")
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        return response
    except Exception as e:
        print(f"❌ Error posting comment: {e}")
        return None
