import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import main


class PlantAPI(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name)
        self.enterContext(patch.object(main, "CACHE", self.cache))
        self.client = self.enterContext(TestClient(main.app))

    def upload(self, data):
        return self.client.post("/predict", files={"file": ("same.jpg", data, "image/jpeg")})

    def test_vit_and_names(self):
        self.assertEqual(len(main.labels), 14829)
        self.assertEqual(set(main.labels), set(main.chinese))
        self.assertTrue(all(any("\u4e00" <= c <= "\u9fff" for c in zh) for zh in main.chinese.values()))
        self.assertEqual(main.model.device.type, "cpu")
        self.assertFalse(main.model.training)

    def test_response_matches_full_softmax(self):
        path = main.ROOT / "samples" / "Sunflower.jpg"
        with Image.open(path) as photo, main.torch.inference_mode():
            inputs = main.processor(images=photo.convert("RGB"), return_tensors="pt")
            logits = main.model(**inputs).logits[0]
            index = main.labels.index("Helianthus annuus")
            expected = main.torch.exp(logits[index] - logits.logsumexp(0)).item()
        result = self.upload(path.read_bytes()).json()
        self.assertEqual(result["label"], "向日葵")
        self.assertEqual(result["scientific_name"], "Helianthus annuus")
        self.assertIs(type(result["confidence"]), float)
        self.assertAlmostEqual(result["confidence"], expected, places=5)

    def test_same_name_preserves_both_originals(self):
        originals = []
        for name in ("Sunflower", "Alfalfa"):
            data = (Path(__file__).parent / "samples" / f"{name}.jpg").read_bytes()
            originals.append(data)
            response = self.upload(data)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIn(response.json()["scientific_name"], main.labels)
        self.assertCountEqual([p.read_bytes() for p in self.cache.iterdir()], originals)

    def test_rejects_invalid_uploads_without_cache_files(self):
        self.assertEqual(self.client.post("/predict").status_code, 422)
        for data in (b"", b"not an image", b"\xff\xd8\xff\xe0\x00\x10JFIF"):
            self.assertEqual(self.upload(data).status_code, 400)
        self.assertEqual(self.upload(b"x" * (20 * 1024**2 + 1)).status_code, 413)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_single_row_rgb(self):
        data = BytesIO()
        Image.new("RGB", (8, 1), "white").save(data, "PNG")
        response = self.upload(data.getvalue())
        self.assertEqual(response.status_code, 200)
        self.assertIn(response.json()["scientific_name"], main.labels)

    def test_truncated_png(self):
        data = BytesIO()
        Image.new("RGB", (8, 8), "white").save(data, "PNG")
        self.assertEqual(self.upload(data.getvalue()[:-17]).status_code, 400)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_other_image_formats(self):
        with Image.open(Path(__file__).parent / "samples" / "Sunflower.jpg") as image:
            for fmt in ("PNG", "WEBP", "BMP"):
                data = BytesIO()
                image.save(data, format=fmt)
                self.assertEqual(self.upload(data.getvalue()).json()["label"], "向日葵")
        self.assertEqual({p.suffix for p in self.cache.iterdir()}, {".png", ".webp", ".bmp"})

    def test_does_not_delete_an_existing_partial_upload(self):
        from uuid import UUID

        identifier = UUID(int=1)
        other = self.cache / f"{identifier.hex}.part"
        other.write_bytes(b"in progress")
        with patch.object(main, "uuid4", return_value=identifier):
            self.upload(b"not an image")
        self.assertTrue(other.exists())
        self.assertEqual(other.read_bytes(), b"in progress")

    def test_unavailable_cache(self):
        self.cache.rmdir()
        self.assertEqual(self.upload(b"data").status_code, 500)

    def test_local_docs(self):
        docs = self.client.get("/docs").text
        for asset in ("swagger-ui.css", "swagger-ui-bundle.js"):
            self.assertIn(f'"/swagger/{asset}"', docs)
            self.assertEqual(self.client.get(f"/swagger/{asset}").status_code, 200)
        self.assertIn("/predict", self.client.get("/openapi.json").json()["paths"])
