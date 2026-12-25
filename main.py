import os
import random
import subprocess
import textwrap
import requests
from PIL import Image, ImageDraw, ImageFont

def fetch_love_poem():
    # Fetch poems with "love" in the title from PoetryDB
    res = requests.get("https://poetrydb.org/title/love", timeout=15)
    res.raise_for_status()
    poems = res.json()
    
    # Filter for short poems (under 12 lines) so they are readable in a video
    short_poems = [p for p in poems if int(p.get("linecount", 99)) <= 12]
    poem = random.choice(short_poems if short_poems else poems)
    
    title = poem["title"]
    author = poem["author"]
    body = "\n".join(poem["lines"])
    return title, author, body

def create_video(title, author, body, output_path="output.mp4"):
    # 1. Create a 1080x1920 image from your background (or a solid dark color fallback)
    if os.path.exists("assets/background.jpg"):
        img = Image.open("assets/background.jpg").resize((1080, 1920))
    else:
        img = Image.new("RGB", (1080, 1920), color=(25, 20, 30))

    draw = ImageDraw.Draw(img)
    # Uses default system font on Ubuntu GitHub runners
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
    title_font = ImageFont.truetype(font_path, 52)
    body_font = ImageFont.truetype(font_path, 40)

    # Wrap text neatly
    wrapped_body = "\n".join(textwrap.fill(line, width=36) for line in body.split("\n"))
    full_text = f"{title}\n\n{wrapped_body}\n\n— {author}"

    # Center text on the canvas
    draw.multiline_text((540, 960), full_text, fill=(255, 255, 255),
                        font=body_font, anchor="mm", align="center", spacing=14)
    img.save("frame.png")

    # 2. Turn the image into a 10-second vertical MP4 using FFmpeg
    cmd = [
        "ffmpeg", "-y", "-loop", "1", "-i", "frame.png",
        "-t", "10", "-vf", "format=yuv420p",
        "-c:v", "libx264", "-r", "30", output_path
    ]
    subprocess.run(cmd, check=True)
    return output_path

if __name__ == "__main__":
    title, author, body = fetch_love_poem()
    video_file = create_video(title, author, body)
    print(f"Created video: {video_file} for '{title}' by {author}")
    # Step 3 upload functions will be called right here
