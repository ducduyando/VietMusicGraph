"""Resolve artist and release imagery using the Apple Music ID attached to the graph."""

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
    return _page_image("artist", artist_id, "us", "800x800bb.jpg")


_RELEASES = {
    "Album": ("album", "itunes_collection_id", "600x600bb.jpg"),
    "Song": ("song", "itunes_track_id", "160x160bb.jpg"),
}


def release_image(node):
    config = _RELEASES.get(node["type"])
    if config is None:
        return None
    kind, id_field, image_size = config
    identifier = node.get(id_field, "")
    if not identifier.isascii() or not identifier.isdecimal():
        return None
    return _release_image(kind, identifier, image_size, int(time() // 3600))


@lru_cache(maxsize=1024)
def _release_image(kind, identifier, image_size, _hour):
    return _page_image(kind, identifier, "vn", image_size)


def _page_image(kind, identifier, storefront, image_size):
    try:
        response = requests.get(f"https://music.apple.com/{storefront}/{kind}/{identifier}", timeout=(2, 4))
        response.raise_for_status()
    except requests.RequestException:
        return None
    page_url = urlsplit(response.url)
    segments = page_url.path.strip("/").split("/")
    if page_url.hostname != "music.apple.com" or segments[1:2] != [kind] or segments[-1] != identifier:
        return None
    page = BeautifulSoup(response.text, "html.parser")
    photo = page.find("meta", property="og:image")
    if not photo or not isinstance(photo.get("content"), str):
        return None
    image_url = urlsplit(photo["content"])
    if image_url.scheme != "https" or not (image_url.hostname or "").endswith(".mzstatic.com"):
        return None
    if (
        image_url.path.startswith("/image/thumb/")
        and image_url.path.rsplit("/", 1)[-1].startswith("1200x630")
    ):
        return image_url._replace(path=image_url.path.rsplit("/", 1)[0] + "/" + image_size).geturl()
    return photo["content"]
