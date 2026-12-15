from io import BytesIO
from datetime import datetime, timezone, timedelta
from PIL import Image, ImageDraw, ImageFont


def font(size, bold=False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for path in paths:
        try: return ImageFont.truetype(path, size)
        except OSError: pass
    return ImageFont.load_default()


def render_member_card(member, rank_number, ranks):
    W, H = 1200, 600
    im = Image.new("RGB", (W, H), (5, 7, 14))
    px = im.load()
    for y in range(H):
        for x in range(W):
            t = x / W
            glow = max(0, 1 - abs(y - H/2)/(H/2))
            px[x, y] = (int(7 + 18*t), int(8 + 10*t), int(18 + 22*t))
    d = ImageDraw.Draw(im)
    # Neon frame and restrained corner accents
    d.rounded_rectangle((18,18,W-18,H-18), radius=38, outline=(0,205,245), width=3)
    d.arc((18,18,250,250), 180, 270, fill=(150,30,255), width=8)
    d.arc((W-250,H-250,W-18,H-18), 0, 90, fill=(0,220,245), width=8)
    d.polygon([(20,20),(160,20),(20,160)], fill=(62,12,130))
    d.polygon([(W-20,H-160),(W-20,H-20),(W-160,H-20)], fill=(0,75,105))
    # Logo mark
    d.ellipse((65,75,285,295), outline=(0,205,245), width=7)
    d.ellipse((73,83,277,287), outline=(130,30,240), width=3)
    d.text((135,115), "G", font=font(125, True), fill=(245,247,255), stroke_width=1)
    name = (member.get("full_name") or "GTS Member")[:24]
    username = f"@{member['username']}" if member.get("username") else "GTS Network Member"
    d.text((330,95), name, font=font(48, True), fill=(248,250,255))
    d.text((332,158), f"Member ID: {member['user_id']}", font=font(27), fill=(150,160,185))
    d.rounded_rectangle((770,95,1135,175), radius=35, outline=(0,190,245), width=3, fill=(5,28,48))
    d.text((795,118), f"R{rank_number} — {ranks[rank_number-1][1]}", font=font(24, True), fill=(230,245,255))
    d.text((332,205), username, font=font(23), fill=(130,150,180))
    d.line((55,315,1145,315), fill=(65,75,100), width=2)
    current = int(member["current_xp"])
    lifetime = int(member["lifetime_xp"])
    rep = int(member["reputation"])
    d.text((70,345), "CURRENT XP", font=font(22), fill=(150,160,185))
    d.text((70,385), f"{current:,}", font=font(54, True), fill=(250,250,255))
    d.line((340,350,340,475), fill=(65,75,100), width=2)
    d.text((380,345), "REPUTATION", font=font(22), fill=(150,160,185))
    d.text((380,385), f"{rep:,}", font=font(54, True), fill=(250,250,255))
    d.line((600,350,600,475), fill=(65,75,100), width=2)
    d.text((640,345), "LIFETIME XP", font=font(22), fill=(150,160,185))
    d.text((640,385), f"{lifetime:,}", font=font(48, True), fill=(250,250,255))
    if rank_number < 7:
        next_rank = ranks[rank_number]
        target = next_rank[2]
        base = ranks[rank_number-1][2]
        pct = max(0, min(1, (current-base)/max(1,target-base)))
        next_label = f"NEXT: {next_rank[1]}"
        d.text((70,495), next_label, font=font(20, True), fill=(0,205,240))
        if next_rank[0] >= 5:
            d.text((640,475), "ADMIN APPROVAL REQUIRED", font=font(16, True), fill=(190,145,255))
        d.rounded_rectangle((340,505,1030,532), radius=14, fill=(35,45,62))
        d.rounded_rectangle((340,505,340+int(690*pct),532), radius=14, fill=(0,190,240))
        d.text((1045,500), f"{int(pct*100)}%", font=font(20, True), fill=(230,240,255))
    else:
        d.text((70,505), "TOP RANK · LEGEND", font=font(22, True), fill=(0,205,240))
    joined = (member.get("joined_at") or "")[:10]
    d.text((70,555), f"MEMBER SINCE  {joined}", font=font(17), fill=(145,155,180))
    try:
        last = datetime.fromisoformat(member.get("last_activity") or "")
        active = datetime.now(timezone.utc) - last < timedelta(days=30)
    except (ValueError, TypeError):
        active = False
    status = "ACTIVE" if active else "INACTIVE"
    status_color = (0, 225, 135) if active else (220, 165, 70)
    d.ellipse((650,552,666,568), fill=status_color)
    d.text((680,550), f"STATUS  {status}", font=font(17, True), fill=status_color)
    d.text((925,555), "GTS NETWORK", font=font(20, True), fill=(130,145,170))
    out = BytesIO()
    im.save(out, format="PNG", optimize=True)
    return out.getvalue()
