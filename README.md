# 植物识图 API

使用 [juppy44/plant-identification-2m-vit-b](https://huggingface.co/juppy44/plant-identification-2m-vit-b) 的原始 FP32 权重进行 CPU 推理。每次从全部 14,829 个候选中返回一个物种。接口路径、上传字段、大小限制及图片永久缓存策略保持不变。

## 返回字段

- `label` 为中文显示名。旧客户端如按英文标签匹配，需要更新。
- `scientific_name` 为模型原始拉丁学名。中文名可能重复，建议按学名区分物种。
- `confidence` 为 0 到 1 之间的数值，取 14,829 个 logits 一起计算 softmax 后的最大值。它是未校准的模型分数，不能用于判断是否可食用。模型也会对类别以外的图片返回一个候选。

`names_zh.json` 为离线中文名表。按学名匹配 [iNaturalist 2026-12 分类名录](https://www.inaturalist.org/taxa/inaturalist-taxonomy.dwca.zip) 和 [中国植物名录整理数据](https://github.com/helixcn/plantlist_data)，繁体转简体后补充常用名。9,100 个类别有中文种名，4 个标为暂译，5,624 个只匹配到属或科，101 个标为暂无可靠中文名。所有响应保留学名。名称匹配不等于专家鉴定。

## 启动与调用

Python 3.14。使用获授权的模型文件，放入 `model/local_vit/`。安装 `requirements.txt`，Linux 容器使用 x86-64 CPU 版本的 PyTorch。打开 <http://127.0.0.1:8000/docs>，选择 `POST /predict` 上传一张图片。

```powershell
# 在项目根目录运行
.\.venv\Scripts\python.exe -B -m uvicorn main:app --host 127.0.0.1 --port 8000
```

在另一个 PowerShell 窗口调用接口。

```powershell
curl.exe -sS -F "file=@samples/Sunflower.jpg" http://127.0.0.1:8000/predict
```

- 使用 multipart/form-data 的 `file` 字段上传一张 JPEG、PNG、WebP 或 BMP 图片。单张上限为 20 MiB 和 4000 万像素。仅监听本机，上传限制在表单解析后检查。
- 缺少文件返回 422，图片损坏或格式不支持返回 400，超限返回 413。缓存写入失败时检查磁盘空间和文件夹权限。
- 服务将文件写入 `cache/`，从磁盘解码，验证成功后用唯一文件名保留原始字节。重新上传同一张图也会单独保存。需要释放空间时请在停止服务后手动清理该目录，不要删除 `model/` 或 `samples/`。
- API 和 Swagger 均使用本地文件。Swagger UI 5.36.0 的静态资源与许可在 `swagger/`，无需访问 CDN。

## Jenkins 部署

1. 将获授权的 `model.safetensors`、`config.json` 和 `preprocessor_config.json` 一次性放到 Jenkins 宿主机 `/data/jenkins/data/xiyin/plant_model/`，确保构建节点可读，容器内路径为 `/data/xiyin/plant_model/`。模型不提交 Git。请限制构建工作区、镜像、COS 和服务器的读取权限。
2. 构建节点运行 `bash deploy/model.sh`，校验三个文件的 SHA-256 并暂存到项目的 `model/local_vit/`。已有副本校验通过即可复用。首次构建需能访问 Python 和 PyTorch 下载源。镜像内包含模型，运行时无需访问 Hugging Face。
3. 使用 Jenkinsfile，选择可信的 main 分支。构建运行断网测试，校验镜像后由 SSH 配置 test 上传 COS，ali_test2 下载镜像。两台机器的 coscmd 需已配置。请保留共享目录挂载。
4. 目标容器 `xiyin-wild-plant-api` 使用 UID 10001。缓存路径为 `/data/service/xiyin-wild-plant-api/cache`。替换时有短暂停机。启动、端口、文档或向日葵预测验证失败时尝试恢复上一个容器。
5. 默认发布到 `0.0.0.0:10086`，请限制安全组来源。服务没有鉴权，HTTP 请求以明文传输。部署完成后从客户端验证 `/docs` 和 `/predict`。
