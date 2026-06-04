import feedparser
import html
import os
import re
import smtplib
import time
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.error import URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv
from google import genai

load_dotenv()

HOURS_FRESH = 24
MAX_ARTICLES_PER_FEED = 8

FEEDS = {
    "global_fashion": [
        ("Vogue", "https://www.vogue.com/feed/rss"),
        ("Harper's Bazaar", "https://www.harpersbazaar.com/rss/all.xml"),
        ("Elle", "https://www.elle.com/rss/all.xml"),
        ("WWD", "https://wwd.com/feed/"),
        ("Business of Fashion", "https://www.businessoffashion.com/feed/"),
        ("Fashionista", "https://fashionista.com/.rss"),
        ("Who What Wear", "https://www.whowhatwear.com/rss"),
        ("InStyle", "https://www.instyle.com/feeds/all-latest-content.rss"),
        ("Refinery29", "https://www.refinery29.com/rss.xml"),
        ("Glamour", "https://www.glamour.com/feed/rss"),
        ("Marie Claire", "https://www.marieclaire.com/rss/all.xml"),
        ("Hypebeast", "https://hypebeast.com/feed"),
        ("Highsnobiety", "https://www.highsnobiety.com/feed/"),
        ("Dazed Digital", "https://www.dazeddigital.com/rss"),
        ("FashionUnited Global", "https://fashionunited.com/rss"),
    ],
    "indian_fashion": [
        ("Vogue India", "https://www.vogue.in/feed/rss"),
        ("Harper's Bazaar India", "https://www.harpersbazaar.in/rss"),
        ("Elle India", "https://elle.in/feed/"),
        ("Femina", "https://www.femina.in/feed"),
        ("Grazia India", "https://www.graziaindia.com/feed"),
        ("Verve Magazine", "https://www.vervemagazine.in/feed"),
        ("Hauterfly", "https://www.hauterfly.com/feed"),
        ("The Voice of Fashion", "https://thevoiceoffashion.com/feed"),
        ("FashionUnited India", "https://fashionunited.in/rss"),
        ("Lifestyle Asia India", "https://www.lifestyleasia.com/ind/feed/"),
        ("GQ India", "https://www.gqindia.com/feed"),
        ("Filmfare Fashion", "https://www.filmfare.com/rss/fashion"),
        ("Outlook India Lifestyle", "https://www.outlookindia.com/lifestyle/rss"),
        ("HT Style", "https://www.hindustantimes.com/feeds/rss/style/rssfeed.xml"),
    ],
    "textiles_fabrics": [
        ("Fibre2Fashion", "https://www.fibre2fashion.com/rss-feed/news-feed.xml"),
        ("Textile Value Chain", "https://textilevaluechain.in/feed/"),
        ("Apparel Resources", "https://apparelresources.com/feed/"),
        ("India Textile Journal", "https://www.indiatextilejournal.com/feed/"),
        ("Just Style", "https://www.just-style.com/feed/"),
        ("TextileWorld", "https://www.textileworld.com/feed/"),
        ("Knitting Views", "https://www.knittingviews.com/feed/"),
        ("Technofashion World", "https://www.technofashionworld.com/feed/"),
    ],
    "events_exhibitions": [
        ("10times India Fashion", "https://10times.com/rss/fashion/india.xml"),
        ("10times India Lifestyle", "https://10times.com/rss/lifestyle/india.xml"),
        ("10times India Textiles", "https://10times.com/rss/textiles-apparel/india.xml"),
        ("10times India Trade Shows", "https://10times.com/rss/trade-shows/india.xml"),
        ("FashionUnited India Events", "https://fashionunited.in/rss/events"),
        ("Exhibitions India", "https://www.exhibitionsindia.com/feed/"),
        ("India Expo Centre", "https://www.indiaexpocentre.com/feed/"),
    ],
    "local_india": [
        ("TOI Delhi", "https://timesofindia.indiatimes.com/rssfeeds/2129900.cms"),
        ("HT Delhi", "https://www.hindustantimes.com/feeds/rss/cities/delhi/rssfeed.xml"),
        ("Indian Express Delhi", "https://indianexpress.com/section/cities/delhi/feed/"),
        ("India Today Lifestyle", "https://www.indiatoday.in/rss/1206514"),
        ("TOI Vadodara", "https://timesofindia.indiatimes.com/rssfeeds/2127029.cms"),
        ("DNA India Lifestyle", "https://www.dnaindia.com/lifestyle/feed"),
        ("The Hindu Lifestyle", "https://www.thehindu.com/life-and-style/feeder/default.rss"),
        ("Scroll India", "https://scroll.in/rss"),
    ],
    "trending": [
        ("Reddit IndianFashion", "https://www.reddit.com/r/IndianFashion/top/.rss?t=day"),
        ("Reddit femalefashionadvice", "https://www.reddit.com/r/femalefashionadvice/top/.rss?t=day"),
        ("Reddit streetwear", "https://www.reddit.com/r/streetwear/top/.rss?t=day"),
        ("Reddit malefashionadvice", "https://www.reddit.com/r/malefashionadvice/top/.rss?t=day"),
        ("Reddit ThriftStoreHauls", "https://www.reddit.com/r/ThriftStoreHauls/top/.rss?t=day"),
        ("Reddit India", "https://www.reddit.com/r/india/top/.rss?t=day"),
    ],
}


def is_recent(entry):
    for attr in ("published_parsed", "updated_parsed"):
        t = getattr(entry, attr, None)
        if t:
            try:
                pub = datetime(*t[:6], tzinfo=timezone.utc)
                cutoff = datetime.now(timezone.utc) - timedelta(hours=HOURS_FRESH)
                return pub >= cutoff
            except Exception:
                continue
    return True


def normalize_title(title):
    return re.sub(r"[^a-z0-9]", "", title.lower())


def strip_html(text):
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return " ".join(text.split())


def fetch_articles():
    articles = []
    seen_titles = set()

    for category, feed_list in FEEDS.items():
        cat_fresh = cat_old = cat_dupes = 0

        for source, url in feed_list:
            is_reddit = "reddit.com" in url
            try:
                if is_reddit:
                    req = Request(url, headers={"User-Agent": "FashionDigest/1.0"})
                    content = urlopen(req, timeout=15).read()
                    feed = feedparser.parse(content)
                else:
                    feed = feedparser.parse(url)

                count = 0
                for entry in feed.entries:
                    if count >= MAX_ARTICLES_PER_FEED:
                        break

                    if not is_recent(entry):
                        cat_old += 1
                        continue

                    title = getattr(entry, "title", "").strip()
                    if not title:
                        continue

                    norm = normalize_title(title)
                    if norm in seen_titles:
                        cat_dupes += 1
                        continue
                    seen_titles.add(norm)

                    summary_raw = getattr(entry, "summary", "") or getattr(entry, "description", "")
                    summary = strip_html(summary_raw)
                    summary = summary[:150] if is_reddit else summary[:280]

                    articles.append({
                        "category": category,
                        "source": source,
                        "title": title,
                        "summary": summary,
                        "text": f"[{source}] {title}: {summary}",
                    })
                    cat_fresh += 1
                    count += 1

            except Exception as e:
                print(f"  Error fetching {source}: {e}")

        print(f"  {category}: {cat_fresh} fresh | {cat_old} too old | {cat_dupes} duplicates")

    return articles


def build_prompt(articles, today_str):
    sections = {k: [] for k in FEEDS}
    for a in articles:
        sections[a["category"]].append(a["text"])

    content_blocks = []
    for cat, items in sections.items():
        if items:
            content_blocks.append(f"=== {cat.upper()} ===")
            content_blocks.extend(items)

    return f"""You are the editor of a premium fashion industry briefing for India, written in the style of Business of Fashion's Morning Briefing and Vogue's Daily newsletter.

Today is {today_str}.

Rules:
- Only include genuinely newsworthy stories — no padding, no fluff
- Cover Indian fashion as the top priority
- Each bullet: what happened + why it matters for the fashion industry, in 1-2 sentences
- For fabric/textile items: include market context, pricing trends, or craft significance
- For events/exhibitions: include location, dates if mentioned, and who it's for
- For Delhi/Vadodara items: clearly mention the city
- No repetition across sections — consolidate overlapping stories
- Add "(via Source Name)" at the end of each bullet
- For Reddit items, surface what the fashion community is actually discussing

Use EXACTLY these section headers:

## ✨ Fashion Brief — {today_str} — [one sentence naming the biggest fashion story today]

## 👗 Global Fashion & Designers
[International runway, designer news, global brand launches — all significant stories]
- **Headline here.** Body text here. (via Source Name)

## 🇮🇳 Indian Fashion & Style
[Indian designers, Bollywood fashion, Indian brand launches, styling trends]
- **Headline here.** Body text here. (via Source Name)

## 🧵 Textiles & Fabrics
[Indian fabric market, handloom, silk, cotton, khadi, textile industry news]
- **Headline here.** Body text here. (via Source Name)

## 🎪 Events & Exhibitions
[Fashion shows, trade exhibitions, lifestyle events — especially India, Delhi, Vadodara]
- **Headline here.** Body text here. (via Source Name)

## 📍 Delhi & Vadodara
[Local fashion events, exhibitions, lifestyle happenings in New Delhi and Vadodara]
- **Headline here.** Body text here. (via Source Name)

## 🔥 Trending in Fashion
[What the fashion community is talking about — from Reddit and social]
- **Headline here.** Body text here. (via Source Name)

Here are today's articles:

{chr(10).join(content_blocks)}"""


def call_gemini(prompt):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set or empty")

    client = genai.Client(api_key=api_key)
    models = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-pro"]

    for model in models:
        try:
            response = client.models.generate_content(model=model, contents=prompt)
            print(f"  Used model: {model}")
            return response.text
        except Exception as e:
            err = str(e)
            if any(x in err for x in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED")):
                print(f"  {model} unavailable, trying next...")
                time.sleep(2)
                continue
            raise

    raise RuntimeError("All Gemini models failed")


def parse_bullet(line):
    line = line.strip().lstrip("-•*").strip()
    if not line:
        return None

    source = ""
    via_match = re.search(r'\(via ([^)]+)\)\s*$', line)
    if via_match:
        source = via_match.group(1).strip()
        line = line[:via_match.start()].strip()

    bold_match = re.match(r'\*\*(.+?)\*\*\s*\.?\s*(.*)', line, re.DOTALL)
    if bold_match:
        headline = bold_match.group(1).strip().rstrip(".")
        body = bold_match.group(2).strip()
    else:
        parts = line.split(". ", 1)
        if len(parts) == 2 and len(parts[0]) < 120:
            headline = parts[0].strip()
            body = parts[1].strip()
        else:
            headline = line
            body = ""

    return {"headline": headline, "body": body, "source": source}


SECTION_STYLES = {
    "good_morning": {
        "bg": "#FDF0F5", "border": "#E8A0B4", "header_color": "#B5446E",
        "title": "✨ Fashion Brief",
    },
    "global_fashion": {
        "bg": "#F5F0FA", "border": "#C4A8E0", "header_color": "#7B4FA6",
        "title": "👗 Global Fashion &amp; Designers",
    },
    "indian_fashion": {
        "bg": "#FFF8EE", "border": "#F4C170", "header_color": "#B5720A",
        "title": "🇮🇳 Indian Fashion &amp; Style",
    },
    "textiles_fabrics": {
        "bg": "#F7F2EC", "border": "#C4A882", "header_color": "#7D5C3A",
        "title": "🧵 Textiles &amp; Fabrics",
    },
    "events_exhibitions": {
        "bg": "#F0F7F4", "border": "#88C9A8", "header_color": "#2A7D52",
        "title": "🎪 Events &amp; Exhibitions",
    },
    "local_india": {
        "bg": "#F0F4FA", "border": "#90B4E0", "header_color": "#2952A3",
        "title": "📍 Delhi &amp; Vadodara",
    },
    "trending": {
        "bg": "#FFF5F0", "border": "#F4A882", "header_color": "#C4522D",
        "title": "🔥 Trending in Fashion",
    },
}


def render_bullet_html(bullet):
    h = html.escape(bullet["headline"])
    b = html.escape(bullet["body"])
    s = html.escape(bullet["source"])

    body_html = (
        f'<br><span style="font-family:Arial,sans-serif;font-size:13px;color:#555;">{b}</span>'
        if b else ""
    )
    source_html = (
        f'<br><span style="font-family:Arial,sans-serif;font-size:11px;font-style:italic;color:#A09890;">via {s}</span>'
        if s else ""
    )

    return (
        '<tr>'
        '<td style="vertical-align:top;padding:10px 8px 10px 0;width:16px;color:#C4A882;font-size:11px;">&#9658;</td>'
        '<td style="vertical-align:top;padding:10px 0;border-bottom:1px solid #EDE8E3;">'
        f'<span style="font-family:Georgia,serif;font-size:14px;font-weight:bold;color:#2D2D2D;">{h}</span>'
        f'{body_html}{source_html}'
        '</td>'
        '</tr>'
    )


def render_section_html(style_key, content_lines):
    s = SECTION_STYLES[style_key]

    if style_key == "good_morning":
        text = " ".join(content_lines).strip()
        text = re.sub(r'^[^—–\-]*[—–\-]+\s*', '', text).strip()
        return (
            f'<div style="background:{s["bg"]};border:1px solid {s["border"]};border-radius:12px;padding:20px 24px;margin-bottom:20px;">'
            f'<div style="font-family:Arial,sans-serif;font-size:16px;font-weight:bold;color:{s["header_color"]};'
            f'border-bottom:2px solid {s["border"]};padding-bottom:8px;margin-bottom:12px;">{s["title"]}</div>'
            f'<p style="font-family:Georgia,serif;font-size:15px;font-style:italic;color:#2D2D2D;margin:0;line-height:1.6;">'
            f'{html.escape(text)}</p>'
            '</div>'
        )

    bullet_rows = []
    for line in content_lines:
        stripped = line.lstrip()
        if stripped.startswith("- ") or stripped.startswith("* "):
            parsed = parse_bullet(line)
            if parsed and parsed["headline"]:
                bullet_rows.append(render_bullet_html(parsed))

    if not bullet_rows:
        return ""

    rows_html = "".join(bullet_rows)
    return (
        f'<div style="background:{s["bg"]};border:1px solid {s["border"]};border-radius:12px;padding:20px 24px;margin-bottom:20px;">'
        f'<div style="font-family:Arial,sans-serif;font-size:17px;font-weight:bold;color:{s["header_color"]};'
        f'border-bottom:2px solid {s["border"]};padding-bottom:8px;margin-bottom:12px;">{s["title"]}</div>'
        f'<table style="width:100%;border-collapse:collapse;">{rows_html}</table>'
        '</div>'
    )


def build_html_email(digest_text, today_str):
    lines = digest_text.split("\n")
    sections = {k: [] for k in list(SECTION_STYLES.keys())}
    current = None

    for line in lines:
        stripped = line.strip()
        if re.search(r'##.*Fashion Brief|##.*✨', stripped):
            current = "good_morning"
            sections[current].append(re.sub(r'^##\s*', '', stripped))
        elif re.search(r'##.*Global Fashion|##.*👗', stripped, re.IGNORECASE):
            current = "global_fashion"
        elif re.search(r'##.*Indian Fashion|##.*🇮🇳', stripped, re.IGNORECASE):
            current = "indian_fashion"
        elif re.search(r'##.*(Textiles|Fabrics)|##.*🧵', stripped, re.IGNORECASE):
            current = "textiles_fabrics"
        elif re.search(r'##.*(Events|Exhibitions)|##.*🎪', stripped, re.IGNORECASE):
            current = "events_exhibitions"
        elif re.search(r'##.*(Delhi|Vadodara)|##.*📍', stripped, re.IGNORECASE):
            current = "local_india"
        elif re.search(r'##.*Trending|##.*🔥', stripped, re.IGNORECASE):
            current = "trending"
        elif current and stripped:
            sections[current].append(stripped)

    sections_html = ""
    for key in ["good_morning", "global_fashion", "indian_fashion", "textiles_fabrics",
                "events_exhibitions", "local_india", "trending"]:
        if sections[key]:
            sections_html += render_section_html(key, sections[key])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Fashion Digest</title>
</head>
<body style="margin:0;padding:0;background-color:#FAF5F7;font-family:Arial,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#FAF5F7;">
  <tr>
    <td align="center" style="padding:24px 12px;">
      <table width="650" cellpadding="0" cellspacing="0" border="0" style="max-width:650px;width:100%;">

        <!-- Header -->
        <tr>
          <td style="background:linear-gradient(135deg,#2D0A1E 0%,#6B1E3A 100%);border-radius:12px 12px 0 0;padding:32px;text-align:center;">
            <div style="font-family:Arial,sans-serif;font-size:10px;font-weight:bold;letter-spacing:4px;color:#E8A0B4;text-transform:uppercase;margin-bottom:8px;">Fashion Digest</div>
            <h1 style="font-family:Georgia,serif;font-size:30px;color:#FDF0F5;margin:0 0 6px 0;font-weight:normal;letter-spacing:1px;">Your Daily Fashion Brief</h1>
            <div style="font-family:Arial,sans-serif;font-size:13px;color:#C4A8C0;margin-top:4px;">{html.escape(today_str)}</div>
            <div style="margin-top:16px;font-size:22px;letter-spacing:6px;">✦ ✦ ✦</div>
          </td>
        </tr>

        <!-- Tagline bar -->
        <tr>
          <td style="background:#B5446E;padding:10px 24px;text-align:center;">
            <span style="font-family:Arial,sans-serif;font-size:11px;color:#FDF0F5;letter-spacing:2px;text-transform:uppercase;">Style · Garments · Textiles · Events · India</span>
          </td>
        </tr>

        <!-- Body -->
        <tr>
          <td style="background:#FAF5F7;padding:24px 16px;">
            {sections_html}
          </td>
        </tr>

        <!-- Footer -->
        <tr>
          <td style="background:#F0E8EC;border-radius:0 0 12px 12px;padding:16px 24px;text-align:center;border-top:1px solid #DDD0D5;">
            <p style="font-family:Arial,sans-serif;font-size:11px;color:#9E8A90;margin:0;line-height:1.6;">
              Generated by your fashion digest bot &middot; Powered by Gemini &middot; Only news from the last 24 hours
            </p>
          </td>
        </tr>

      </table>
    </td>
  </tr>
</table>
</body>
</html>"""


def send_email(html_body, today_str):
    gmail = os.environ["GMAIL_ADDRESS"]
    password = os.environ["GMAIL_APP_PASSWORD"]
    recipient = os.environ["RECIPIENT_EMAIL"]

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Fashion Digest — {today_str}"
    msg["From"] = gmail
    msg["To"] = recipient
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(gmail, password)
        server.sendmail(gmail, recipient, msg.as_string())


def main():
    today_str = datetime.now().strftime("%B %d, %Y")

    print("[1/4] Fetching articles...")
    articles = fetch_articles()

    if not articles:
        print("No articles found. Exiting.")
        return

    print(f"  Total: {len(articles)} articles across all categories")

    print("[2/4] Calling Gemini...")
    prompt = build_prompt(articles, today_str)
    digest_text = call_gemini(prompt)

    print("[3/4] Building HTML email...")
    html_body = build_html_email(digest_text, today_str)

    print("[4/4] Sending email...")
    send_email(html_body, today_str)

    print(f"Done! Fashion digest sent to {os.environ['RECIPIENT_EMAIL']}")


if __name__ == "__main__":
    main()
