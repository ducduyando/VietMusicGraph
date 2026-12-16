import unittest
from unittest.mock import Mock, patch

from app.backend.portraits import _apple_music_image, _release_image, release_image
from app.backend.router_model import RouterModel


class AtlasIntegrationTests(unittest.TestCase):
    @patch("app.backend.router_model.requests.post")
    def test_router_uses_selected_id_and_preserves_completion_metadata(self, post):
        post.return_value = Mock(ok=True, is_redirect=False)
        post.return_value.json.return_value = {
            "choices": [{"message": {"content": '{"presentation":"direct"}'}, "finish_reason": "stop"}],
            "model": "router/actual",
        }
        router = RouterModel("http://127.0.0.1:20128/v1", "router/alias", "test-secret")

        result = router.generate("Test", {"type": "object"})

        self.assertEqual(result["text"], '{"presentation":"direct"}')
        self.assertEqual(result["model"], "router/actual")
        self.assertEqual(post.call_args.args, ("http://127.0.0.1:20128/v1/chat/completions",))
        self.assertEqual(post.call_args.kwargs["json"]["model"], "router/alias")
        self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer test-secret"})
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    @patch("app.backend.router_model.requests.post")
    def test_router_handles_empty_completion(self, post):
        post.return_value = Mock(ok=True, is_redirect=False)
        post.return_value.json.return_value = {"choices": []}
        with self.assertRaisesRegex(ValueError, "Invalid 9Router completion"):
            RouterModel("http://localhost:20128/v1", "router/alias", "").generate("Test", {})

    @patch("app.backend.router_model.requests.post")
    def test_router_does_not_report_an_unconfirmed_luna_model(self, post):
        post.return_value = Mock(ok=True, is_redirect=False)
        post.return_value.json.return_value = {"choices": [{"message": {"content": '{"presentation":"direct"}'}}]}
        router = RouterModel("http://127.0.0.1:20128/v1", "cx/gpt-6-luna", "test-secret")
        self.assertIsNone(router.generate("Test", {})["model"])

    @patch("app.backend.portraits.requests.get")
    def test_portrait_requires_artist_id_and_apple_image_host(self, get):
        self.addCleanup(_apple_music_image.cache_clear)
        get.return_value = Mock(
            url="https://music.apple.com/us/artist/example/123",
            text='<meta property="og:image" content="https://is1-ssl.mzstatic.com/artist.jpg">',
        )
        self.assertEqual(_apple_music_image("123", 1), "https://is1-ssl.mzstatic.com/artist.jpg")
        self.assertIsNone(_apple_music_image("456", 1))
        get.return_value.text = '<meta property="og:image" content="https://other.example/artist.jpg">'
        self.assertIsNone(_apple_music_image("123", 2))

    @patch("app.backend.portraits.requests.get")
    def test_release_artwork_matches_apple_page_and_preserves_cover_scale(self, get):
        self.addCleanup(_release_image.cache_clear)
        path = "https://is1-ssl.mzstatic.com/image/thumb/Music123/cover.jpg/"
        get.return_value = Mock(
            url="https://music.apple.com/vn/album/example/123",
            text=f'<meta property="og:image" content="{path}1200x630wp-60.jpg">',
        )
        self.assertEqual(release_image({"type": "Album", "itunes_collection_id": "123"}), path + "600x600bb.jpg")
        self.assertIsNone(release_image({"type": "Album", "itunes_collection_id": "124"}))
        get.return_value.url = "https://music.apple.com/vn/song/example/321"
        self.assertEqual(release_image({"type": "Song", "itunes_track_id": "321"}), path + "160x160bb.jpg")
        self.assertIsNone(release_image({"type": "Song", "itunes_track_id": ""}))
