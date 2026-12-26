import json
import os
import random
import subprocess
import textwrap
import time
import requests
from PIL import Image, ImageDraw, ImageFont
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# --- EASY SETTINGS ---
VIDEO_DURATION = "15"               # Length of video in seconds
TEXT_POSITION_Y = 960               # Exact vertical center of 1920px screen
FONT_PATH = "Lora-Regular.ttf"      # Upload Lora-Regular.ttf to your repo (falls back automatically if missing)
FONT_SIZE = 42                      # Balanced, smooth size for Lora in the center
LINE_WIDTH = 30                     # Characters per line wrapping
OVERLAY_OPACITY = 95                # Subtle dark tint (0-255) so centered white text pops cleanly
MUSIC_VOLUME = 0.25                 # Volume of background music

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
AUDIO_EXTS = (".mp3", ".wav", ".m4a")
IGNORE_FILES = {"frame.png", "output.mp4"}
GRAPH_API_VERSION = "v27.0"
GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.5-flash"]

TOPICS = [
    "quietly outgrowing people and places that no longer fit your peace",
    "staying disciplined when nobody is clapping for you yet",
    "protecting your energy and learning to say no without guilt",
    "healing from silent battles nobody knew you were fighting",
    "real love that feels like peace instead of chaos",
    "starting over in life and trusting the timing of your journey",
    "self-respect, boundaries, and walking away from one-sided effort",
    "turning pain and setbacks into quiet strength",
]


def find_media_files():
    bg_files, music_files = [], []
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for f in files:
            low = f.lower()
            if low in IGNORE_FILES:
                continue
            full_path = os.path.join(root, f)
            if low.endswith(IMAGE_EXTS):
                bg_files.append(full_path)
            elif low.endswith(AUDIO_EXTS):
                music_files.append(full_path)
    return bg_files, music_files


def generate_life_quote():
    api_key = os.getenv("GEMINI_API_KEY")
    topic = random.choice(TOPICS)

    if api_key:
        prompt = (
            f"Write an original, deeply relatable spoken-word life reflection or motivational quote "
            f"about: {topic}. "
            "Do NOT write a poem. Write one concise, modern, emotional 2-sentence thought that feels like "
            "a viral motivational quote—calm, honest, and comforting. "
            "Return ONLY valid JSON with two keys: "
            '"title" (a short catchy 4-to-7 word hook for YouTube, no hashtags) and '
            '"quote" (the full quote, maximum 22 to 32 words total, very fluid and meaningful).'
        )
        for model in GEMINI_MODELS:
            try:
                res = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.85,
                            "responseMimeType": "application/json",
                        },
                    },
                    timeout=30,
                )
                res.raise_for_status()
                raw_text = res.json()["candidates"][0]["content"]["parts"][0]["text"]
                data = json.loads(raw_text)
                title = data["title"].strip()
                quote = data["quote"].strip()
                if title and quote:
                    print(f"Generated quote via {model} ({topic}): {quote}")
                    return title, quote
            except Exception as e:
                print(f"Gemini generation failed on {model}:", e)

    return (
        "Peace over noise",
        "Sometimes peace means quietly outgrowing what no longer serves your soul. You don't have to explain your growth; just protect your peace."
    )


def load_quote_font():
    if os.path.exists(FONT_PATH):
        print(f"Using custom font: {FONT_PATH}")
        return ImageFont.truetype(FONT_PATH, FONT_SIZE)
    print(f"{FONT_PATH} not found in repo, falling back to DejaVuSerif.")
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", FONT_SIZE)


def create_static_video(quote_text, output_path="output.mp4"):
    bg_files, music_files = find_media_files()

    if bg_files:
        chosen_bg = random.choice(bg_files)
        print(f"Using background photo: {chosen_bg}")
        bg = Image.open(chosen_bg).convert("RGBA").resize((1080, 1920))
    else:
        print("No background images found, using default dark background.")
        bg = Image.new("RGBA", (1080, 1920), color=(15, 14, 18, 255))

    # Even, subtle dark overlay so centered white text is smooth and readable
    overlay = Image.new("RGBA", (1080, 1920), (0, 0, 0, OVERLAY_OPACITY))
    frame = Image.alpha_composite(bg, overlay)
    draw = ImageDraw.Draw(frame)

    quote_font = load_quote_font()
    wrapped_quote = textwrap.fill(quote_text, width=LINE_WIDTH)

    # Render quote smoothly in the exact center with a subtle drop shadow
    draw.multiline_text((542, TEXT_POSITION_Y + 2), wrapped_quote, fill=(0, 0, 0, 150), font=quote_font, anchor="mm", align="center", spacing=16)
    draw.multiline_text((540, TEXT_POSITION_Y), wrapped_quote, fill=(255, 255, 255, 248), font=quote_font, anchor="mm", align="center", spacing=16)

    frame.convert("RGB").save("frame.png")

    if music_files:
        chosen_music = random.choice(music_files)
        print(f"Mixing background music: {chosen_music}")
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-framerate", "30", "-i", "frame.png",
            "-stream_loop", "-1", "-i", chosen_music,
            "-filter_complex", f"[1:a]volume={MUSIC_VOLUME}[music]",
            "-map", "0:v", "-map", "[music]",
            "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-t", VIDEO_DURATION, "-r", "30", output_path
        ]
    else:
        print("No music files found, creating silent static video.")
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-framerate", "30", "-i", "frame.png",
            "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
            "-t", VIDEO_DURATION, "-r", "30", output_path
        ]

    subprocess.run(cmd, check=True)
    return output_path


def upload_to_youtube(video_path, title, caption):
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": f"{title[:80]} #Shorts",
            "description": caption,
            "tags": ["lifequotes", "motivation", "mindset", "deepthoughts", "inspirationalquotes", "shorts"],
            "categoryId": "22"
        },
        "status": {
            "privacyStatus": "public"
        }
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print(f"Uploaded to YouTube! Video ID: {response['id']}")


def post_to_facebook_reels(video_path: str, caption: str):
    token = os.getenv("META_ACCESS_TOKEN")
    page_id = os.getenv("FB_PAGE_ID")
    if not token or not page_id:
        print("Skipping Facebook Reels: missing FB_PAGE_ID or META_ACCESS_TOKEN.")
        return

    file_size = os.path.getsize(video_path)

    start_res = requests.post(
        f"https://graph.facebook.com/{GRAPH_API_VERSION}/{page_id}/video_reels",
        json={"upload_phase": "start", "access_token": token},
        timeout=30,
    ).json()

    if "video_id" not in start_res:
        print("Facebook start error:", start_res)
        return

    video_id = start_res["video_id"]
    upload_url = start_res["upload_url"]

    with open(video_path, "rb") as f:
        upload_res = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(file_size),
            },
            data=f,
            timeout=300,
        ).json()

    if not upload_res.get("success"):
        print("Facebook upload error:", upload_res)
        return

    finish_res = requests.post(
        f"https://graph.facebook.com/{GRAPH_API_VERSION}/{page_id}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": caption,
            "access_token": token,
        },
        timeout=60,
    ).json()
    print("Facebook Reels result:", finish_res)


def post_to_instagram_reels(video_path: str, caption: str):
    token = os.getenv("META_ACCESS_TOKEN")
    ig_user_id = os.getenv("IG_USER_ID")
    if not token or not ig_user_id:
        print("Skipping Instagram Reels: missing IG_USER_ID or META_ACCESS_TOKEN.")
        return

    file_size = os.path.getsize(video_path)

    container_res = requests.post(
        f"https://graph.facebook.com/{GRAPH_API_VERSION}/{ig_user_id}/media",
        data={
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": caption,
            "share_to_feed": "true",
            "access_token": token,
        },
        timeout=30,
    ).json()

    if "id" not in container_res:
        print("Instagram container error:", container_res)
        return

    container_id = container_res["id"]

    with open(video_path, "rb") as f:
        upload_res = requests.post(
            f"https://rupload.facebook.com/ig-api-upload/{GRAPH_API_VERSION}/{container_id}",
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(file_size),
            },
            data=f,
            timeout=300,
        ).json()

    if not upload_res.get("success"):
        print("Instagram upload error:", upload_res)
        return

    for _ in range(20):
        status_res = requests.get(
            f"https://graph.facebook.com/{GRAPH_API_VERSION}/{container_id}",
            params={"fields": "status_code", "access_token": token},
            timeout=30,
        ).json()
        status = status_res.get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            print("Instagram processing failed:", status_res)
            return
        time.sleep(10)

    publish_res = requests.post(
        f"https://graph.facebook.com/{GRAPH_API_VERSION}/{ig_user_id}/media_publish",
        data={"creation_id": container_id, "access_token": token},
        timeout=60,
    ).json()
    print("Instagram Reels result:", publish_res)


if __name__ == "__main__":
    title, quote = generate_life_quote()
    video_file = create_static_video(quote)
    caption = f"{quote}\n\n#lifequotes #motivation #mindset #deepthoughts #inspirationalquotes #reels"

    try:
        upload_to_youtube(video_file, title, caption)
    except Exception as e:
        print("YouTube upload failed (continuing to Meta):", e)

    try:
        post_to_facebook_reels(video_file, caption)
    except Exception as e:
        print("Facebook upload failed:", e)

    try:
        post_to_instagram_reels(video_file, caption)
    except Exception as e:
        print("Instagram upload failed:", e)
