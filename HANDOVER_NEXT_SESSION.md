# HANDOVER - Google Maps Sleman Scrape Project
**Session Date:** 2026-11-28  
**Project:** `/c/Users/Eromo/Downloads/gmaps-sleman-scrape-clean`  
**GitHub Repo:** `redonion005/gmaps-sleman-scrape`  
**Current Run:** `#46144622983` (running)

---

## 🎯 PROJECT GOAL
Scrape ALL venue types across 148 corridors (Sleman/Yk/Bantul) using Google Maps via GitHub Actions parallel jobs (4 chunks).

---

## ✅ COMPLETED FIXES

| Issue | Fix |
|-------|-----|
| browser-use 1.0 API removed `Browser.new_context()` | Switched to **Playwright directly** |
| Chromium snap install fails on GitHub Actions | `playwright install-deps chromium` + `playwright install chromium` |
| 30s timeout too short for Google Maps | 60s timeout + `domcontentloaded` |
| Results directory missing | `os.makedirs(os.path.dirname(RESULTS_FILE), exist_ok=True)` |
| Only 6 hardcoded categories | **14 broad queries** + **3x scroll** + **dedup by venue_url** |

---

## 📁 KEY FILES (all updated)

```
/c/Users/Eromo/Downloads/gmaps-sleman-scrape-clean/
├── scrape_in_container.py          # Main scraper (Playwright, broad search, dedup)
├── .github/workflows/scrape.yml    # GH Actions: install-deps, 4 parallel chunks
├── config/
│   ├── full_scrape_plan_2day.json           # Master plan (2480 points)
│   └── full_scrape_plan_2day_chunk_{0-3}.json  # 4 chunks (~620 pts each)
└── competitive_map_master.csv      # Output (after merge job)
```

---

## 🔧 SCRAPER LOGIC (`scrape_in_container.py`)

**QUERIES (14 broad Indonesian categories):**
```python
'tempat,wisata,bisnis,layanan,belanja,hiburan,makanan,minuman,
 olahraga,keagamaan,pendidikan,kesehatan,transportasi,akomodasi'
```

**Per point:**
1. Loop 14 queries → search Google Maps at point coords (zoom 16)
2. Each query: 3x scroll (3000px each) + 2s wait
3. Extract via JS: name, venue_url, place_id, cid, lat, lng, rating
4. **Dedup** by `venue_url` across all queries
5. Write to JSONL + update master plan

---

## 📊 CURRENT RUN STATUS
- **Run ID:** 46144622983
- **4 chunks parallel** (Chunk 0,1,2,3)
- **Estimated time:** ~3-4 min/chunk (14 queries × 3 scrolls)
- **Expected output:** ~50-100 unique venues/point (all types)

---

## 🚀 NEXT SESSION TODO

### Immediate (when run completes):
1. **Check results:** `gh run view 46144622983 --log` 
2. **Download artifacts:** `gh run download 46144622983`
3. **Verify merge job** produced `competitive_map_master.csv`

### If successful:
- Analyze coverage: `python -c "import pandas as pd; df=pd.read_csv('competitive_map_master.csv'); print(len(df), 'venues,', df['corridor_id'].nunique(), 'corridors')"`
- Check category distribution from `query` field

### If failed:
- Check logs: `gh run view 46144622983 --log-failed`
- Common issues: timeout, missing dirs, rate limits

---

## 🔑 USEFUL COMMANDS
```bash
# Trigger new run
gh workflow run "Google Maps Parallel Scrape" -R redonion005/gmaps-sleman-scrape -f parallel_jobs=4 -f chunk_size=620

# Watch run
gh run watch <RUN_ID> -R redonion005/gmaps-sleman-scrape

# View failed logs
gh run view <RUN_ID> -R redonion005/gmaps-sleman-scrape --log-failed

# Push changes
cd /c/Users/Eromo/Downloads/gmaps-sleman-scrape-clean
git add -A && git commit -m "msg" && git push origin main
```

---

## ⚠️ KNOWN LIMITATIONS
- **No category classification** - Google Maps returns mixed types per broad query
- **Post-process needed** to classify venues by actual type (use `name` + `query` + external API)
- **Rate limits** - 14 queries × 3 scrolls × 2480 points = ~104k page loads
- **360 min timeout** per job (6 hours) - should be enough

---

## 📝 CONTEXT FOR NEXT SESSION
User wants **ALL real-world categories** at each location (not filtered). Current broad search + dedup captures everything Google Maps shows. Next step: classify venues into the 7 business concepts (cafe boardgame, restoran, coffee+meeting, bakery, cuci motor/mobil, moving kos, photobooth) using name/description matching.

**Resume command:** `continue my gmaps scrape project`