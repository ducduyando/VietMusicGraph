"""Resolve artist imagery using the Apple Music ID attached to the graph."""

from functools import lru_cache
from time import time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import requests


def artist_image(artist_id):
    if not artist_id.isascii() or not artist_id.isdecimal():
        return None
    return _apple_music_image(artist_id, int(time() // 3600))


@lru_cache(maxsize=512)
def _apple_music_image(artist_id, _hour):
    try:
        response = requests.get(f"https://music.apple.com/us/artist/{artist_id}", timeout=(2, 4))
        response.raise_for_status()
    except requests.RequestException:
        return None
    page_url = urlsplit(response.url)
    if page_url.hostname != "music.apple.com" or page_url.path.rstrip("/").split("/")[-1] != artist_id:
        return None
    page = BeautifulSoup(response.text, "html.parser")
    photo = page.find("meta", property="og:image")
    if not photo or not isinstance(photo.get("content"), str):
        return None
    image_url = urlsplit(photo["content"])
    if image_url.scheme == "https" and (image_url.hostname or "").endswith(".mzstatic.com"):
        if "/image/thumb/" in image_url.path and image_url.path.endswith("/1200x630cw.png"):
            return photo["content"].rsplit("/", 1)[0] + "/800x800bb.jpg"
        return photo["content"]
    return None
