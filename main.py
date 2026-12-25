import glob
import os
import random
import subprocess
import textwrap
import requests
from PIL import Image, ImageDraw, ImageFont
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

def fetch_love_poem():
    res = requests.get("https://poetrydb.org/title/love", timeout=15)
    res.raise_for_status()
    poems = res.json()
    
    short_poems = [p for p in poems if int(p.get("linecount", 99)) <= 12]
    poem = random.choice(short_poems if short_poems else poems)
    
    title = poem["title"]
    author = poem["author"]
    body = "\n".join(poem["lines"])
    return title, author, body

def create_video(title, author, body, output_path="output.mp4"):
    # Automatically find any .jpg or .png background in your repo
    bg_files = [
        f for f in (glob.glob("**/*.jpg", recursive=True) + glob.glob("**/*.png", recursive=True))
        if os.path.basename(f) != "frame.png"
    ]
    if bg_files:
        img = Image.open(bg_files[0]).convert("RGB").resize((1080, 1920))
    else:
        img = Image.new("RGB", (1080, 1920), color=(25, 20, 30))

    draw = ImageDraw.Draw(img)
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
    body_font = ImageFont.truetype(font_path, 40)

    wrapped_body = "\n".join(textwrap.fill(line, width=36) for line in body.split("\n"))
    full_text = f"{title}\n\n{wrapped_body}\n\n— {author}"

    draw.multiline_text((540, 960), full_text, fill=(255, 255, 255),
                        font=body_font, anchor="mm", align="center", spacing=14)
    img.save("frame.png")

    # Gentle handheld shake/sway filter (zooms slightly to 1140x2026 and floats a 1080x1920 window)
    motion_filter = (
        "scale=1140:2026,"
        "crop=1080:1920:x='(iw-ow)/2+12*sin(t*1.8)':y='(ih-oh)/2+12*cos(t*1.4)',"
        "format=yuv420p"
    )

    music_files = glob.glob("**/*.mp3", recursive=True)
    if music_files:
        print(f"Using music: {music_files[0]}")
        cmd = [
            "ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-i", "frame.png",
            "-i", music_files[0], "-t", "10",
            "-vf", motion_filter, "-c:v", "libx264", "-c:a", "aac",
            "-shortest", "-r", "30", output_path
        ]
    else:
        print("No .mp3 file found, creating silent video.")
        cmd = [
            "ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-i", "frame.png",
            "-t", "10", "-vf", motion_filter,
            "-c:v", "libx264", "-r", "30", output_path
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
            "description": f"Poem: {title}\nBy: {author}\n\n#poetry #lovepoem #Shorts",
            "tags": ["poetry", "lovepoem", "shorts"],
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
    title, author, body = fetch_love_poem()
    video_file = create_video(title, author, body)
    upload_to_youtube(video_file, title, author)
