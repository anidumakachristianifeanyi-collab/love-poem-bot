import os
import time
import requests

GRAPH_API_VERSION = "v27.0"


def post_to_facebook_reels(video_path: str, caption: str):
    token = os.getenv("META_ACCESS_TOKEN")
    page_id = os.getenv("FB_PAGE_ID")
    if not token or not page_id:
        print("Skipping Facebook Reels: missing FB_PAGE_ID or META_ACCESS_TOKEN.")
        return

    file_size = os.path.getsize(video_path)

    # 1. Start upload session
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

    # 2. Upload MP4 binary directly to Meta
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

    # 3. Publish Reel to your Facebook Page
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

    # 1. Create resumable Reels container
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

    # 2. Upload MP4 binary to Meta rupload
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

    # 3. Wait for Meta to finish processing the video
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

    # 4. Publish the Reel
    publish_res = requests.post(
        f"https://graph.facebook.com/{GRAPH_API_VERSION}/{ig_user_id}/media_publish",
        data={"creation_id": container_id, "access_token": token},
        timeout=60,
    ).json()
    print("Instagram Reels result:", publish_res)
