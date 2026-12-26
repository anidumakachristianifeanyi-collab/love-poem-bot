import asyncio
import json
import os
import random
import subprocess
import textwrap
import time
import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFont
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# --- EASY SETTINGS ---
WATERMARK = "@DailyLifeQuotes"      # Change to your channel handle (or "" to hide it)
USE_BLACK_BACKGROUND = True         # True = pure black screen like the Short; False = use your photos
VOICE_NAME = "en-US-AndrewNeural"   # Deep, calm male voice (or "en-GB-RyanNeural", "en-US-BrianNeural")
VOICE_RATE = "-10%"                 # Slightly slower for emotional, spoken-word pacing
PAUSE_BETWEEN_LINES = 0.55          # Seconds of breathing room between thoughts
MUSIC_VOLUME = 0.18                 # Background music volume (0.18 = 18%, soft under voice)

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
AUDIO_EXTS = (".mp3", ".wav", ".m4a")
IGNORE_FILES = {"frame.png", "output.mp4", "voice_video.mp4", "slides.txt", "segments.txt"}
GRAPH_API_VERSION = "v27.0"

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
            if low in IGNORE_FILES or low.startswith(("slide_", "voice_", "seg_")):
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
            f"Write an original, deeply relatable spoken-word life reflection or motivational speech "
            f"about: {topic}. "
            "Do NOT write a rhyming poem. Write natural, modern, conversational prose that feels like "
            "a viral 30-second motivational Short—calm, honest, and emotionally resonant. "
            "Return ONLY valid JSON with two keys: "
            '"title" (a short catchy 4-to-7 word hook for YouTube Shorts, no hashtags) and '
            '"lines" (a list of 5 to 6 short, punchy sentences or phrases, each 8 to 16 words long, '
            "ending on a memorable closing thought)."
        )
        try:
            res = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}",
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "temperature": 0.9,
                        "responseMimeType": "application/json",
                    },
                },
                timeout=30,
            )
            res.raise_for_status()
            raw_text = res.json()["candidates"][0]["content"]["parts"][0]["text"]
            data = json.loads(raw_text)
            title = data["title"].strip()
            lines = [line.strip() for line in data["lines"] if line.strip()]
            if title and len(lines) >= 3:
                print(f"Generated via Gemini ({topic}): {title}")
                return title, lines
        except Exception as e:
            print("Gemini generation failed, using fallback quote:", e)

    # Backup reflection if API key is missing or temporarily unavailable
    return (
        "You don't have to announce your growth",
        [
            "Some of the most important chapters of your life happen in silence.",
            "You stop explaining yourself to people who already decided to misunderstand you.",
            "You start choosing peace over proving a point.",
            "You realize that real strength is staying soft in a world that tried to harden you.",
            "Keep building quietly—the right people will feel the difference without you saying a word.",
        ],
    )


async def _save_tts(text, out_mp3):
    communicate = edge_tts.Communicate(text, VOICE_NAME, rate=VOICE_RATE)
    await communicate.save(out_mp3)


def generate_voiceover(text, out_mp3):
    asyncio.run(_save_tts(text, out_mp3))


def get_audio_duration(audio_path):
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        audio_path
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(result.stdout.strip())


def render_slide_image(bg_path, text, output_png):
    if USE_BLACK_BACKGROUND or not bg_path:
        frame = Image.new("RGBA", (1080, 1920), color=(0, 0, 0, 255))
    else:
        bg = Image.open(bg_path).convert("RGBA").resize((1080, 1920))
        overlay = Image.new("RGBA", (1080, 1920), (0, 0, 0, 130))
        frame = Image.alpha_composite(bg, overlay)

    draw = ImageDraw.Draw(frame)

    main_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 44)
    wm_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)

    wrapped = "\n".join(textwrap.fill(part, width=28) for part in text.split("\n"))
    draw.multiline_text((540, 960), wrapped, fill=(255, 255, 255, 255), font=main_font, anchor="mm", align="center", spacing=20)

    if WATERMARK:
        draw.text((540, 1520), WATERMARK, fill=(255, 255, 255, 110), font=wm_font, anchor="mm")

    frame.convert("RGB").save(output_png)


def create_video(lines, output_path="output.mp4"):
    bg_files, music_files = find_media_files()
    random.shuffle(bg_files)

    segment_lines = []
    total_seconds = 0.0

    for idx, text in enumerate(lines):
        bg_path = bg_files[idx % len(bg_files)] if bg_files else None
        slide_png = f"slide_{idx}.png"
        voice_mp3 = f"voice_{idx}.mp3"
        seg_mp4 = f"seg_{idx}.mp4"

        render_slide_image(bg_path, text, slide_png)
        generate_voiceover(text, voice_mp3)

        dur = get_audio_duration(voice_mp3) + PAUSE_BETWEEN_LINES
        total_seconds += dur

        cmd_seg = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", slide_png,
            "-i", voice_mp3,
            "-af", f"apad=pad_dur={PAUSE_BETWEEN_LINES}",
            "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-tune", "stillimage",
            "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-ar", "44100", "-ac", "2",
            seg_mp4
        ]
        subprocess.run(cmd_seg, check=True)
        segment_lines.append(f"file '{seg_mp4}'")

    with open("segments.txt", "w") as f:
        f.write("\n".join(segment_lines))

    print(f"Built {len(lines)} voice-synced segments ({total_seconds:.1f}s total) using {VOICE_NAME}.")

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "segments.txt",
        "-c", "copy", "voice_video.mp4"
    ], check=True)

    if music_files:
        chosen_music = random.choice(music_files)
        print(f"Mixing background music ({len(music_files)} available): {chosen_music}")
        cmd_mix = [
            "ffmpeg", "-y",
            "-i", "voice_video.mp4",
            "-stream_loop", "-1", "-i", chosen_music,
            "-filter_complex",
            f"[0:a]volume=1.0[v];[1:a]volume={MUSIC_VOLUME}[m];[v][m]amix=inputs=2:duration=first:dropout_transition=2[a]",
            "-map", "0:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac",
            output_path
        ]
        subprocess.run(cmd_mix, check=True)
    else:
        os.replace("voice_video.mp4", output_path)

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
    title, lines = generate_life_quote()
    video_file = create_video(lines)
    caption = f"{title}\n\n#lifequotes #motivation #mindset #deepthoughts #inspirationalquotes #reels"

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
