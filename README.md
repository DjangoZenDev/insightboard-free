# InsightBoard Free

![insightboard-free](docs/screenshots/hero.png)

**User-Facing Analytics Dashboard — Free Edition**
*By DjangoZen - https://djangozen.com*

This is the **free version** of InsightBoard. It includes core functionality to help you evaluate the product.

## Free Features
- Dashboard stats cards with key metrics
- Pageview trend chart
- Top pages table
- Project detail view

## Pro Features (Upgrade Required)
- Drill-down modals (views, pages, events, geo, devices, referrers)
- Saved views and favorites
- Period comparison mode
- PDF report generation with ReportLab
- Activity log and audit trail
- Time intelligence (WoW/MoM calculations)

**Upgrade to InsightBoard Pro:** https://djangozen.com/product/insightboard-pro/

## Quick Start

1. Create virtual environment:
```bash
python -m venv venv
venv\Scripts\activate  # Windows
source venv/bin/activate  # macOS/Linux
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Run migrations and seed data:
```bash
python manage.py migrate
python manage.py seed_data
```

4. Start server:
```bash
python manage.py runserver
```

5. Login: **demo** / **demo1234**

---
*Free version by DjangoZen. Upgrade to Pro at https://djangozen.com/product/insightboard-pro/*
*Copyright 2026 DjangoZen. All Rights Reserved.*
