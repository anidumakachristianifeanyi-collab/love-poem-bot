import asyncio
import glob
import os
import random
import subprocess
import textwrap
import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFont
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# Newer, natural deep male voice (no heavy pitch-shifting = no robotic artifacts)
VOICE_NAME = "en-US-BrianMultilingualNeural"
VOICE_RATE = "-8%"
VOICE_PITCH = "-2Hz"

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

def generate_voiceover(title, author, body, output_audio="voice.mp3"):
    # Add natural breathing pauses between lines for a human reading cadence
    paced_body = "\n".join(
        line if line.strip().endswith((".", ",", "!", "?", ";", ":")) else f"{line},"
        for line in body.split("\n") if line.strip()
    )
    spoken_text = f"{title}...\n\n{paced_body}\n\n... By {author}."

    async def _save():
        communicate = edge_tts.Communicate(
            spoken_text, voice=VOICE_NAME, rate=VOICE_RATE, pitch=VOICE_PITCH
        )
        await communicate.save(output_audio)
    asyncio.run(_save())

    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", output_audio],
        capture_output=True, text=True, check=True
    )
    voice_duration = float(result.stdout.strip())
    total_duration = min(max(voice_duration + 2.5, 15.0), 58.0)
    return output_audio, f"{total_duration:.2f}"

def create_video(title, author, body, output_path="output.mp4"):
    # 1. Generate the human-like deep male voiceover
    voice_file, duration = generate_voiceover(title, author, body)
    print(f"Generated voiceover ({duration}s)")

    # 2. Randomly pick one background from all .jpg/.png files in your repo
    bg_files = [
        f for f in (glob.glob("**/*.jpg", recursive=True) + glob.glob("**/*.png", recursive=True))
        if os.path.basename(f) not in ("frame.png", "bg.png", "text.png")
    ]
    if bg_files:
        chosen_bg = random.choice(bg_files)
        print(f"Using background: {chosen_bg}")
        bg = Image.open(chosen_bg).convert("RGB").resize((1140, 2026))
    else:
        bg = Image.new("RGB", (1140, 2026), color=(25, 20, 30))
    bg.save("bg.png")

    # 3. Pick a random aesthetic text theme
    themes = [
        {"title": (255, 215, 130, 255), "body": (255, 252, 245, 255), "author": (220, 200, 170, 255)}, # Warm Gold
        {"title": (255, 182, 193, 255), "body": (255, 255, 255, 255), "author": (240, 210, 220, 255)}, # Soft Rose
        {"title": (255, 255, 255, 255), "body": (240, 240, 245, 255), "author": (190, 200, 215, 255)}, # Ivory Classic
        {"title": (255, 195, 113, 255), "body": (255, 248, 240, 255), "author": (235, 190, 150, 255)}, # Amber Glow
    ]
    theme = random.choice(themes)

    # 4. Create a transparent, completely still text layer (1080x1920)
    txt_layer = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(txt_layer)

    title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", 52)
    body_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", 40)
    author_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf", 36)

    wrapped_title = textwrap.fill(title, width=24)
    wrapped_body = "\n".join(textwrap.fill(line, width=34) for line in body.split("\n"))
    author_text = f"— {author}"

    def draw_with_shadow(pos, text, font, fill, spacing=14):
        x, y = pos
        draw.multiline_text((x + 3, y + 3), text, fill=(0, 0, 0, 180), font=font, anchor="mm", align="center", spacing=spacing)
        draw.multiline_text((x, y), text, fill=fill, font=font, anchor="mm", align="center", spacing=spacing)

    draw_with_shadow((540, 500), wrapped_title, title_font, theme["title"], spacing=12)
    draw_with_shadow((540, 980), wrapped_body, body_font, theme["body"], spacing=16)
    draw_with_shadow((540, 1460), author_text, author_font, theme["author"], spacing=10)
    txt_layer.save("text.png")

    # 5. Studio podcast-mic EQ on voice (warm bass boost + soft treble + compression)
    voice_eq = "adelay=600|600,bass=g=6:f=110:w=0.6,treble=g=-2:f=4500,acompressor=threshold=-18dB:ratio=3:attack=20:release=200,apad,volume=1.35"

    music_files = [
        f for f in glob.glob("**/*.mp3", recursive=True)
        if os.path.basename(f) != "voice.mp3"
    ]
    if music_files:
        chosen_music = random.choice(music_files)
        print(f"Using music: {chosen_music}")
        filter_complex = (
            "[0:v]crop=1080:1920:x='(iw-ow)/2+14*sin(t*1.5)':y='(ih-oh)/2+14*cos(t*1.2)'[bg];"
            "[bg][1:v]overlay=0:0,format=yuv420p[outv];"
            f"[2:a]{voice_eq}[v];"
            "[3:a]volume=0.16[m];"
            "[v][m]amix=inputs=2:duration=shortest[outa]"
        )
        cmd = [
            "ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-i", "bg.png",
            "-i", "text.png", "-i", voice_file, "-stream_loop", "-1", "-i", chosen_music,
            "-filter_complex", filter_complex,
            "-map", "[outv]", "-map", "[outa]",
            "-t", duration, "-c:v", "libx264", "-c:a", "aac",
            "-r", "30", output_path
        ]
    else:
        filter_complex = (
            "[0:v]crop=1080:1920:x='(iw-ow)/2+14*sin(t*1.5)':y='(ih-oh)/2+14*cos(t*1.2)'[bg];"
            "[bg][1:v]overlay=0:0,format=yuv420p[outv];"
            f"[2:a]{voice_eq}[outa]"
        )
        cmd = [
            "ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-i", "bg.png",
            "-i", "text.png", "-i", voice_file,
            "-filter_complex", filter_complex,
            "-map", "[outv]", "-map", "[outa]",
            "-t", duration, "-c:v", "libx264", "-c:a", "aac",
            "-r", "30", output_path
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
