import json
from pathlib import Path
from shutil import copyfileobj
from threading import Lock
from uuid import uuid4

import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
CACHE.mkdir(exist_ok=True)
FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "BMP": ".bmp"}
MAX_BYTES = 20 * 1024**2

MODEL = ROOT / "model" / "bioclip2"
config = json.loads((MODEL / "preprocess.json").read_text(encoding="utf-8"))
size = config["size"]
mean = np.asarray(config["mean"], dtype=np.float32)
std = np.asarray(config["std"], dtype=np.float32)
with np.load(MODEL / "labels.npz", allow_pickle=False) as bank:
    labels = bank["labels"].tolist()
    text_features = bank["features"]
if (len(set(labels)) != 62 or text_features.shape != (len(labels), config["embedding_dim"])
        or not np.allclose(np.linalg.norm(text_features, axis=1), 1)):
    raise ValueError("BioCLIP 2 标签向量与模型不匹配")

options = ort.SessionOptions()
options.intra_op_num_threads = 8
encoder = ort.InferenceSession(
    str(MODEL / "bioclip2-image-int8.onnx"), options, providers=["CPUExecutionProvider"]
)
inference_lock = Lock()


def classify(rgb: Image.Image) -> str:
    width, height = rgb.size
    short = min(width, height)
    if max(width, height) > 10 * short:
        # 极窄图片直接取中心区域，避免先放大整张长图。
        crop = ImageOps.fit(rgb, (size, size), method=Image.Resampling.BICUBIC)
    else:
        resized = rgb.resize((width * size // short, height * size // short), Image.Resampling.BICUBIC)
        x, y = round((resized.width - size) / 2), round((resized.height - size) / 2)
        crop = resized.crop((x, y, x + size, y + size))
    pixels = (np.asarray(crop, dtype=np.float32) / 255 - mean) / std
    vector, = encoder.run(["embedding"], {"pixels": pixels.transpose(2, 0, 1)[None]})
    if not np.isfinite(vector).all() or not vector.any():
        raise HTTPException(500, "模型未返回有效图片向量")
    return labels[int((text_features @ vector[0]).argmax())]

app = FastAPI(
    title="野生植物识图 API", docs_url=None, redoc_url=None,
    description="从 62 个植物标签中返回得分最高的一项。图片会永久保存在本机，需手动清理。请勿据此判断能否食用。",
)
app.mount("/swagger", StaticFiles(directory=ROOT / "swagger"))


@app.get("/docs", include_in_schema=False)
def docs():
    return get_swagger_ui_html(
        title=app.title, openapi_url=app.openapi_url,
        swagger_js_url="/swagger/swagger-ui-bundle.js",
        swagger_css_url="/swagger/swagger-ui.css",
        swagger_favicon_url="data:,",
        swagger_ui_parameters={"validatorUrl": None},
    )


@app.post("/predict", summary="上传一张图片，返回一个英文标签")
def predict(file: UploadFile) -> dict[str, str]:
    """支持 JPEG、PNG、WebP 和 BMP，每张最多 20 MiB、4000 万像素。"""
    if file.size is not None and file.size > MAX_BYTES:
        raise HTTPException(413, "图片不能超过 20 MiB")

    path = CACHE / f"{uuid4().hex}.part"
    created = False
    try:
        with path.open("xb") as output:
            created = True
            copyfileobj(file.file, output)

        # 限制同时解码的大图数量，避免多个请求耗尽本机内存。
        with inference_lock:
            try:
                with Image.open(path, formats=list(FORMATS)) as image:
                    if image.width * image.height > 40_000_000:
                        raise HTTPException(413, "图片不能超过 4000 万像素")
                    suffix = FORMATS[image.format]
                    image.verify()
                with Image.open(path, formats=list(FORMATS)) as image:
                    rgb = ImageOps.exif_transpose(image).convert("RGB")
            except Image.DecompressionBombError as exc:
                raise HTTPException(413, "图片像素过多") from exc
            except (OSError, ValueError, SyntaxError) as exc:
                raise HTTPException(400, "图片已损坏或格式不支持") from exc

            path.rename(path.with_suffix(suffix))
            return {"label": classify(rgb)}
    except OSError as exc:
        raise HTTPException(500, "缓存读写失败，请检查磁盘空间和目录权限") from exc
    finally:
        if created:
            path.unlink(missing_ok=True)
