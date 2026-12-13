import glob, os, sqlite3
from datetime import date
from PIL import Image, ImageDraw, ImageFont

DB = "luse_v2.db"
POST_DIR = "posts"
REPORT_DATE = os.environ.get("REPORT_DATE", "").strip()
if not REPORT_DATE:
    raise SystemExit("REPORT_DATE is required")

os.makedirs(POST_DIR, exist_ok=True)
with sqlite3.connect(DB) as conn:
    rows = conn.execute(
        "SELECT ticker, price, change FROM daily_prices WHERE date=? ORDER BY change DESC LIMIT 5",
        (REPORT_DATE,),
    ).fetchall()
    snapshot = conn.execute(
        "SELECT index_name,index_value,index_change,index_change_pct,market_cap "
        "FROM daily_market_snapshot WHERE date=?", (REPORT_DATE,)
    ).fetchone()

if not rows or not snapshot:
    raise SystemExit(f"No complete live market snapshot is stored for {REPORT_DATE}; refusing to generate a graphic")
W, H = 1080, 1080
img = Image.new("RGB", (W, H), "#0a192f")
draw = ImageDraw.Draw(img)
try:
    font_big = ImageFont.truetype("DejaVuSans-Bold.ttf", 66)
    font_med = ImageFont.truetype("DejaVuSans.ttf", 42)
    font_small = ImageFont.truetype("DejaVuSans.ttf", 30)
except OSError:
    font_big = font_med = font_small = ImageFont.load_default()

draw.rectangle([0, 0, W, 205], fill="#112240")
draw.text((45, 38), "LuSE Daily Wrap", fill="#64ffda", font=font_big)
draw.text((48, 128), f"{REPORT_DATE} | CleverMoney Zambia", fill="white", font=font_small)
draw.text((48, 235), f"{snapshot[0]}: {snapshot[1]:,.2f}", fill="#ccd6f6", font=font_med)
draw.text((48, 300), f"Daily change: {snapshot[2]:+,.2f} pts ({snapshot[3]:+,.4f}%)", fill="white", font=font_small)
draw.text((48, 380), "Top movers by reported percentage change", fill="#ccd6f6", font=font_med)
y = 465
for ticker, price, change_pct in rows:
    color = "#00ff88" if change_pct > 0 else "#ff5555" if change_pct < 0 else "white"
    draw.text((55, y), ticker, fill="white", font=font_med)
    draw.text((390, y), f"K{price:,.2f}", fill="white", font=font_med)
    draw.text((730, y), f"{change_pct:+.2f}%", fill=color, font=font_med)
    y += 82
draw.text((48, H-95), "Source: Mansa API | Snapshot date shown above", fill="#8892b0", font=font_small)
out = f"{POST_DIR}/Daily_Wrap_{REPORT_DATE}.png"
img.save(out)
print(f"Generated {out} using {len(rows)} live records for {REPORT_DATE}")
