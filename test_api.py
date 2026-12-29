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

    def test_bioclip_runtime_and_labels(self):
        self.assertTrue(hasattr(main, "encoder"), "BioCLIP 2 encoder not loaded")
        self.assertEqual(main.encoder.get_providers(), ["CPUExecutionProvider"])
        self.assertEqual(main.encoder.get_inputs()[0].name, "pixels")
        self.assertEqual(main.encoder.get_outputs()[0].name, "embedding")
        self.assertEqual(main.text_features.shape, (62, 768))
        self.assertCountEqual(main.labels, [p.stem for p in (main.ROOT / "samples").glob("*.jpg")])

    def test_same_name_preserves_both_originals(self):
        originals = []
        for name in ("Sunflower", "Alfalfa"):
            data = (Path(__file__).parent / "samples" / f"{name}.jpg").read_bytes()
            originals.append(data)
            response = self.upload(data)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"label": name})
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
        self.assertIn(response.json()["label"], main.labels)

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
                self.assertEqual(self.upload(data.getvalue()).json(), {"label": "Sunflower"})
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
