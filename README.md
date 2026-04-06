# 22-Site UK Deal Scraper — Slack, ActiveCampaign & Social Media Automation

> Automated deal monitoring system that scrapes 22 major UK retail sites, deduplicates results, and pushes to Slack, ActiveCampaign and social media — running on a scheduled cloud deployment.

---

## 📌 Project Overview

Built for a UK-based deals business to fully automate their product monitoring and marketing pipeline. The system scrapes 22 retail websites simultaneously, identifies discounted products, stores them in a local deals bank to avoid duplicates, then distributes the best deals across multiple channels automatically.

---

## 🏗️ System Architecture

```
Scheduled Runner (DigitalOcean)
        ↓
22 Async Scrapers run in parallel
        ↓
Deals Bank (SQLite) — deduplication & storage
        ↓
┌─────────────────────────────────────┐
│                                     │
▼                                     ▼                        ▼
Slack Push                   ActiveCampaign Push        Social Media Push
(via Make.com webhook)       (contacts & deals sync)    (Instagram / Facebook posts)
```

---

## 🛍️ Sites Scraped (22 Total)

| Category | Sites |
|----------|-------|
| Electronics | Amazon, Currys, AO, Ebuyer, Box, Overclockers, Hughes |
| Department Stores | John Lewis, Harrods, Selfridges, Marks & Spencer |
| General Retail | Argos, Tesco, Costco, Very, Littlewoods |
| Gaming | GAME |
| Specialist | QVC, Richer Sounds, Euronics, Appliances Direct, Maplin |

---

## ⚙️ Features

- **Concurrent scraping** — all 22 sites run simultaneously using asyncio
- **Deals bank** — SQLite database tracks seen deals to prevent duplicate pushes
- **Slack integration** — formatted deal digests sent via Make.com webhook in batches
- **ActiveCampaign sync** — deals and contacts automatically pushed to CRM
- **Social media generation** — auto-generates Instagram and Facebook post content from deals
- **ScrapFly integration** — anti-bot bypass for protected retail sites
- **Cloud scheduled** — deployed on DigitalOcean, runs automatically at set intervals
- **Modular design** — each site has its own scraper file, easy to add new sites

---

## 🔧 Tech Stack

| Tool | Purpose |
|------|---------|
| Python | Core language |
| asyncio / aiohttp | Concurrent scraping across all 22 sites |
| BeautifulSoup | HTML parsing |
| ScrapFly | Anti-bot bypass for protected sites |
| SQLite | Local deals bank for deduplication |
| ActiveCampaign API | CRM contact and deal syncing |
| Slack API / Make.com | Deal digest delivery to Slack |
| DigitalOcean | Cloud hosting and scheduled execution |
| Make.com | Webhook automation layer |

---

## 📂 Project Structure

```
DEALS_PROJECT_UK/
├── main_runner.py              # Orchestrates all scrapers and pushes
├── deals_bank.py               # SQLite deduplication logic
├── ac_push.py                  # ActiveCampaign integration
├── slack_push.py               # Slack digest via Make.com webhook
├── social_push.py              # Social media post generation
├── amazon_scraper.py
├── argos_scraper.py
├── currys_scraper.py
├── johnlewis_scraper.py
├── harrods_scraper.py
├── ... (22 scrapers total)
├── .env.example                # Environment variable template
└── .gitignore
```

---

## 🔐 Environment Variables

```bash
AC_API_URL=https://your-account.api-us1.com
AC_API_KEY=your_activecampaign_api_key
SCRAPFLY_KEY=your_scrapfly_api_key
MAKE_WEBHOOK_URL=https://hook.us2.make.com/your_webhook
SLACK_WEBHOOK_URL=https://hook.us2.make.com/your_slack_webhook
SLACK_BOT_TOKEN=xoxb-your-slack-bot-token
SLACK_CHANNEL_ID=your_channel_id
SLACK_TOP_N=99999
```

---

## ✅ Outcome

- 22 retail sites scraped concurrently with zero manual input
- Deals automatically distributed to Slack, ActiveCampaign and social media
- Full deduplication ensuring no deal is pushed twice
- Deployed and running on DigitalOcean on a fixed schedule
- Client confirmed full system working — delivered in 4 weeks

---

## 📎 Note

> This repository contains the clean, sanitised codebase. All API keys and credentials have been removed and replaced with environment variables. See `.env.example` for the required variables.
