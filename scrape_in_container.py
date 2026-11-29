#!/usr/bin/env python3
"""
Container-optimized scraper for GitHub Actions
Uses Playwright directly (no LLM, fast, reliable)
"""

import asyncio
import json
import os
import sys
import time
import random

from playwright.async_api import async_playwright

# Paths (from environment variables - REQUIRED, no defaults for production)
CHUNK_FILE = os.environ.get('CHUNK_FILE')
RESULTS_FILE = os.environ.get('RESULTS_FILE')
MASTER_PLAN_FILE = os.environ.get('MASTER_PLAN_FILE')

# QUERIES from environment (REQUIRED)
QUERIES = os.environ.get('QUERIES', '').split(',')
if not QUERIES or QUERIES == ['']:
    raise ValueError("QUERIES environment variable is required")

EXTRACT_JS = r"""
(() => {
    const articles = document.querySelectorAll('[role=article]');
    const results = [];
    for (const article of articles) {
        const link = article.querySelector('a.hfpxzc') || article.querySelector('a[href*="/maps/place/"]');
        if (!link) continue;
        const name = link.getAttribute('aria-label') || '';
        const href = link.href || '';
        let lat = null, lng = null, place_id = null, cid = null;
        if (href) {
            const latMatch = href.match(/!3d(-?[\d.]+)/);
            const lngMatch = href.match(/!4d(-?[\d.]+)/);
            const placeMatch = href.match(/19s(ChIJ[^!&?]+)/);
            const cidMatch = href.match(/1s0x[^:]+:0x([0-9a-f]+)/);
            if (latMatch) lat = parseFloat(latMatch[1]);
            if (lngMatch) lng = parseFloat(lngMatch[1]);
            if (placeMatch) place_id = placeMatch[1];
            if (cidMatch) cid = cidMatch[1];
        }
        if (lat === null || lng === null) continue;
        const text = article.textContent || '';
        const ratingMatch = text.match(/(\d+[,.]\d)/);
        const rating = ratingMatch ? ratingMatch[1].replace(',', '.') : '';
        
        // Extract categoryName (venue type) - Google Maps shows it near the name
        let categoryName = '';
        // Strategy 1: Look for category in article text content using known patterns
        const categoryPatterns = [
            // English categories
            /^(Restaurant|Cafe|Coffee Shop|Bakery|Hotel|Hostel|Guest House|Bar|Pub|Club|Spa|Salon|Barbershop|Massage|Nail Salon|Gym|Fitness Center|Pharmacy|Clinic|Hospital|Dentist|Optician|Veterinarian|Electronics Store|Mobile Phone Shop|Computer Store|Laundry|Dry Cleaning|Print Shop|Photobooth|Photo Studio|Tourist Attraction|Travel Agency|Supermarket|Minimarket|Convenience Store|Market|Mall|Shopping Center|Department Store|Office|Coworking Space|Course|Tutoring|Wedding Planner|Catering)\s*[·•]/i,
            // Indonesian categories
            /^(Restoran|Warung Makan|Rumah Makan|Kedai Makan|Cafe|Kedai Kopi|Bakery|Toko Roti|Hotel|Kost|Kontrakan|Penginapan|Homestay|Guest House|Butik|Distro|Sepatu|Tas|Jahit|Konveksi|Salon|Spa|Barbershop|Massage|Nail Art|Perawatan Wajah|Bengkel|Cuci Mobil|Cuci Motor|Ban|Apotek|Klinik|Dokter|Rumah Sakit|Optik|Dokter Gigi|Veteriner|Elektronik|Handphone|Servis HP|Komputer|Pulsa|Laundry|Percetakan|Fotokopi|Photobooth|Studio Foto|Cetak Foto|Wisata|Travel|Gym|Fitness|Kolam Renang|Bioskop|Karaoke|Taman Bermain|Minimarket|Supermarket|Pasar|Mall|Toko Kelontong|Toko Bunga|Pet Shop|Kursus|Les|Bimbel|Coworking|Kantor|Virtual Office|Wedding|Catering)\s*[·•]/i,
        ];
        
        for (const pattern of categoryPatterns) {
            const match = text.match(pattern);
            if (match) {
                categoryName = match[1];
                break;
            }
        }
        
        // Strategy 2: Try DOM selectors if pattern matching fails
        if (!categoryName) {
            const categorySelectors = [
                '.W4Efsd',
                '[data-value="Category"]',
                '.fontBodyMedium',
                'span[jsan*="Category"]',
                '.skqShb',
                '.DkEaL',
                '.Io6YTe',
            ];
            for (const sel of categorySelectors) {
                const el = article.querySelector(sel);
                if (el && el.textContent) {
                    categoryName = el.textContent.trim();
                    break;
                }
            }
        }

        results.push({name, venue_url: href, place_id, cid, rating: rating ? parseFloat(rating) : null, rating_raw: ratingMatch ? ratingMatch[1] : '', lat, lng, categoryName});
    }
    return JSON.stringify(results);
})
"""

async def scrape_point(page, pt: dict) -> list:
    point_results = []
    seen_urls = set()

    for query in QUERIES:
        search_url = f"https://www.google.com/maps/search/{query}/@{pt['lat']},{pt['lng']},16z"
        
        # Retry logic for page load
        success = False
        for attempt in range(3):
            try:
                await page.goto(search_url, wait_until='domcontentloaded', timeout=60000)
                await page.wait_for_timeout(3000)
                success = True
                break
            except Exception as e:
                if attempt == 2:
                    print(f"    {query}: FAILED after 3 attempts - {e}")
                else:
                    await asyncio.sleep(2 ** attempt)
        
        if not success:
            continue

        # Single scroll for speed (1 scroll = ~6 venues)
        await page.evaluate("window.scrollBy(0, 3000)")
        await page.wait_for_timeout(2000)

        result = await page.evaluate(EXTRACT_JS)
        venues = json.loads(result) if result else []

        for v in venues:
            # Deduplicate by venue_url
            if v['venue_url'] in seen_urls:
                continue
            seen_urls.add(v['venue_url'])
            
            v.update({
                'query': query,
                'corridor_id': pt['corridor_id'],
                'point_id': pt['point_id'],
                'road_name': pt['road_name'],
                'tier': pt['tier'],
                'scraped_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                'source': 'browser_full_scrape'
            })
            point_results.append(v)

        print(f"    {query}: {len(venues)} venues (unique: {len(point_results)})")
        
        # Rate limiting between queries: 2-5 seconds
        await asyncio.sleep(random.uniform(2, 5))

    return point_results


async def main():
    chunk_id = os.environ.get('CHUNK_ID', '0')
    print(f"=== CHUNK {chunk_id} START ===")

    with open(CHUNK_FILE) as f:
        chunk = json.load(f)

    # Master plan is read-only during parallel runs (race condition prevention)
    with open(MASTER_PLAN_FILE) as f:
        master_plan = json.load(f)

    master_lookup = {(p['corridor_id'], p['point_id']): i for i, p in enumerate(master_plan)}

    print(f"Points: {len(chunk)} | Queries: {len(QUERIES)}")

    # Ensure results directory exists
    os.makedirs(os.path.dirname(RESULTS_FILE), exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                '--no-sandbox',
                '--disable-dev-shm-usage',
                '--disable-gpu',
                '--disable-blink-features=AutomationControlled',
                '--disable-features=IsolateOrigins,site-per-process',
                '--disable-site-isolation-trials',
            ]
        )

        completed = 0
        start_time = time.time()
        context = None
        page = None

        async def get_page():
            nonlocal context, page
            if context:
                await context.close()
            context = await browser.new_context(
                viewport={'width': 1920, 'height': 1080},
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
                locale='id-ID',
                timezone_id='Asia/Jakarta',
                geolocation={'latitude': -7.8, 'longitude': 110.4},
                permissions=['geolocation'],
            )
            await context.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                window.chrome = {runtime: {}};
                Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
                Object.defineProperty(navigator, 'languages', {get: () => ['id-ID', 'id', 'en-US', 'en']});
            """)
            page = await context.new_page()
            return page

        # Initial page
        await get_page()

        for pt in chunk:
            if pt['status'] == 'done':
                completed += 1
                continue

            print(f"  [{completed+1}/{len(chunk)}] {pt['point_id']} - {pt['corridor_id']}")

            # Rotate context every 10 points to avoid detection
            if completed > 0 and completed % 10 == 0:
                print(f"    Rotating browser context...")
                await get_page()

            try:
                venues = await scrape_point(page, pt)
            except Exception as e:
                print(f"    ERROR scraping point: {e}")
                venues = []

            # Append results (atomic append)
            with open(RESULTS_FILE, 'a', encoding='utf-8') as f:
                for v in venues:
                    f.write(json.dumps(v, ensure_ascii=False) + '\n')

            # NOTE: Master plan updates disabled during parallel runs to avoid race conditions
            # Will be updated in merge step

            pt['status'] = 'done'
            pt['queries_done'] = len(QUERIES)
            pt['venues_found'] = len(venues)
            completed += 1

            # Random human-like delay between points: 3-8 seconds
            await asyncio.sleep(random.uniform(3, 8))

            if completed % 20 == 0:
                elapsed = time.time() - start_time
                rate = completed / elapsed * 3600
                eta = (len(chunk) - completed) / rate if rate > 0 else 0
                print(f"    Progress: {completed}/{len(chunk)} | {rate:.1f} pts/hr | ETA: {eta:.1f} hrs")

        await context.close()
        await browser.close()

    elapsed = time.time() - start_time
    print(f"=== CHUNK {chunk_id} COMPLETE: {completed} points in {elapsed:.0f}s ===")


if __name__ == "__main__":
    asyncio.run(main())
