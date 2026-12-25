import os
import random
import subprocess
import textwrap
import requests
from PIL import Image, ImageDraw, ImageFont
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# --- EASY SETTINGS ---
WATERMARK = "@LovePoems"   # Change to your YouTube handle (or "" to hide it)
SLIDE_DURATION = 3.5       # Seconds per image/line cut (3.5s x 5 slides = ~17.5s)
MAX_SLIDES = 6             # Maximum number of cuts per Short

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
AUDIO_EXTS = (".mp3", ".wav", ".m4a")
IGNORE_FILES = {"frame.png", "bg.png", "text.png", "voice.mp3"}

def find_media_files():
    bg_files = []
    music_files = []
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for f in files:
            low = f.lower()
            if low in IGNORE_FILES or low.startswith("slide_"):
                continue
            full_path = os.path.join(root, f)
            if low.endswith(IMAGE_EXTS):
                bg_files.append(full_path)
            elif low.endswith(AUDIO_EXTS):
                music_files.append(full_path)
    return bg_files, music_files

def fetch_love_poem():
    res = requests.get("https://poetrydb.org/title/love", timeout=15)
    res.raise_for_status()
    poems = res.json()

    short_poems = [p for p in poems if 4 <= int(p.get("linecount", 99)) <= 10]
    poem = random.choice(short_poems if short_poems else poems)

    title = poem["title"]
    author = poem["author"]
    lines = [line.strip() for line in poem["lines"] if line.strip()]
    return title, author, lines

def build_slides(title, author, lines):
    # Pick up to MAX_SLIDES lines (keeps video around 15-21 seconds)
    if len(lines) <= MAX_SLIDES - 1:
        slides_text = lines + [f"— {author}"]
    else:
        # Pair lines if poem is slightly longer so nothing gets awkwardly cut
        paired = []
        for i in range(0, len(lines), 2):
            chunk = "\n".join(lines[i:i+2])
            paired.append(chunk)
        slides_text = paired[:MAX_SLIDES - 1] + [f"— {author}"]
    return slides_text

def render_slide_image(bg_path, text, output_png):
    if bg_path:
        bg = Image.open(bg_path).convert("RGBA").resize((1080, 1920))
    else:
        bg = Image.new("RGBA", (1080, 1920), color=(20, 18, 25, 255))

    # Subtle dark tint so white text always pops cleanly
    overlay = Image.new("RGBA", (1080, 1920), (0, 0, 0, 85))
    frame = Image.alpha_composite(bg, overlay)
    draw = ImageDraw.Draw(frame)

    # Clean, slightly slanted all-caps font like the reference Short
    main_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-BoldItalic.ttf", 46)
    wm_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)

    wrapped = "\n".join(textwrap.fill(part.upper(), width=24) for part in text.split("\n"))

    # Soft drop shadow + crisp white centered text
    draw.multiline_text((543, 963), wrapped, fill=(0, 0, 0, 200), font=main_font, anchor="mm", align="center", spacing=18)
    draw.multiline_text((540, 960), wrapped, fill=(255, 255, 255, 255), font=main_font, anchor="mm", align="center", spacing=18)

    # Subtle watermark near lower center
    if WATERMARK:
        draw.text((540, 1520), WATERMARK, fill=(255, 255, 255, 145), font=wm_font, anchor="mm")

    frame.convert("RGB").save(output_png)

def create_video(title, author, lines, output_path="output.mp4"):
    bg_files, music_files = find_media_files()
    slides_text = build_slides(title, author, lines)
    random.shuffle(bg_files)

    # Generate each slide image and build FFmpeg concat list
    concat_lines = []
    for idx, text in enumerate(slides_text):
        bg_path = bg_files[idx % len(bg_files)] if bg_files else None
        slide_png = f"slide_{idx}.png"
        render_slide_image(bg_path, text, slide_png)
        concat_lines.append(f"file '{slide_png}'")
        concat_lines.append(f"duration {SLIDE_DURATION}")

    # Repeat last slide once (FFmpeg concat requirement so last frame holds its duration)
    concat_lines.append(f"file 'slide_{len(slides_text) - 1}.png'")

    with open("slides.txt", "w") as f:
        f.write("\n".join(concat_lines))

    total_duration = f"{len(slides_text) * SLIDE_DURATION:.2f}"
    print(f"Created {len(slides_text)} slides ({total_duration}s total) using {len(bg_files)} background(s).")

    if music_files:
        chosen_music = random.choice(music_files)
        print(f"Chosen music ({len(music_files)} available): {chosen_music}")
        cmd = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "slides.txt",
            "-stream_loop", "-1", "-i", chosen_music,
            "-vf", "format=yuv420p", "-c:v", "libx264", "-c:a", "aac",
            "-t", total_duration, "-r", "30", output_path
        ]
    else:
        print("No music files found, creating silent video.")
        cmd = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "slides.txt",
            "-vf", "format=yuv420p", "-c:v", "libx264",
            "-t", total_duration, "-r", "30", output_path
        ]

    subprocess.run(cmd, check=True)
    return output_path

def upload_to_youtube(video_path, title, author):
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube"]
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": f"{title[:80]} #Shorts",
            "description": f"Poem: {title}\nBy: {author}\n\n#poetry #quotes #deepthoughts #lovepoem #Shorts",
            "tags": ["poetry", "quotes", "deepthoughts", "lovepoem", "shorts"],
            "categoryId": "22"
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print(f"Uploaded to YouTube! Video ID: {response['id']}")

if __name__ == "__main__":
    title, author, lines = fetch_love_poem()
    video_file = create_video(title, author, lines)
    upload_to_youtube(video_file, title, author)
