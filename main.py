import hashlib
import json
import os
from pathlib import Path
from shutil import copyfileobj
from threading import Lock
from uuid import uuid4

import torch
from transformers import ViTImageProcessor, ViTForImageClassification
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "model" / "local_vit"
CACHE = ROOT / "cache"
CACHE.mkdir(exist_ok=True)
FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "BMP": ".bmp"}
MAX_BYTES = 20 * 1024**2

digest = "d02b1982e5082f268bef1843a1799d8abaea588627ef50c9e2afe0ef55173244"
with (MODEL / "model.safetensors").open("rb") as f:
    if hashlib.file_digest(f, "sha256").hexdigest() != digest:
        raise ValueError("Unexpected ViT weights. Check download.")

torch.set_num_threads(max(1, min(8, os.process_cpu_count() or 1)))
processor = ViTImageProcessor.from_pretrained(MODEL, local_files_only=True)
model = ViTForImageClassification.from_pretrained(
    MODEL, local_files_only=True, use_safetensors=True
).eval()
labels = [model.config.id2label[i] for i in range(model.config.num_labels)]
chinese = json.loads((ROOT / "names_zh.json").read_text(encoding="utf-8"))
if len(labels) != 14829 or len(set(labels)) != len(labels) or set(labels) != set(chinese):
    raise ValueError("ViT 配置和中文名称表不匹配")
inference_lock = Lock()


class Prediction(BaseModel):
    label: str = Field(description="中文名。缺少可靠中文种名时标注属、科或缺名状态")
    scientific_name: str = Field(description="模型首选物种的学名")
    confidence: float = Field(ge=0, le=1, description="首选物种的 softmax 分数，未做概率校准")


@torch.inference_mode()
def classify(rgb: Image.Image) -> Prediction:
    logits = model(**processor(images=rgb, input_data_format="channels_last", return_tensors="pt")).logits[0]
    if logits.numel() != len(labels) or not torch.isfinite(logits).all():
        raise HTTPException(500, "模型输出异常")
    score, index = logits.softmax(dim=0).max(dim=0)
    name = labels[index.item()]
    return Prediction(label=chinese[name], scientific_name=name, confidence=score.item())


app = FastAPI(
    title="植物识图 API · juppy44/plant-identification-2m-vit-b", docs_url=None, redoc_url=None,
    description=f"从 {len(labels)} 个候选类别中返回得分最高的中文名、学名和置信度。图片会永久保存在本机，需手动清理。请勿据此判断能否食用。",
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


@app.post("/predict", summary="上传一张图片，返回中文名、学名和置信度")
def predict(file: UploadFile) -> Prediction:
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
            return classify(rgb)
    except OSError as exc:
        raise HTTPException(500, "缓存读写失败，请检查磁盘空间和目录权限") from exc
    finally:
        if created:
            path.unlink(missing_ok=True)
