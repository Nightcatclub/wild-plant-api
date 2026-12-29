# 野生植物识图 API

在本机打开 <http://127.0.0.1:8000/docs>，展开 **POST /predict**，点击 **Try it out**，选择 `samples/Sunflower.jpg`，点击 **Execute**。在 **Response body** 查看 `{"label":"Sunflower"}`。

模型只会从 62 个英文标签里选出一个。即使图片不属于这 62 类，也会给出候选标签。结果仅用于测试图片分类，不能用来判断能否食用。

## 启动与调用

新克隆的仓库先在 Git Bash 运行 `bash deploy/model.sh` 获取权重，并在独立环境安装 `requirements.txt` 依赖。服务已启动时直接使用。电脑重启后，在 PowerShell 中运行下列命令。保持窗口打开，按 Ctrl+C 可以停止前台服务。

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

## 模型与测试

服务只加载 `model/bioclip2/`。完整复制项目时务必带上 ONNX 权重，Git 忽略了大模型文件。

- [BioCLIP 2](https://huggingface.co/imageomics/bioclip-2) 的[社区 INT8 图像编码器](https://huggingface.co/chichama/bioclip-2-onnx-int8/tree/aedd6fb54160bdca757abb027993744604f55323)使用 ONNX Runtime CPU 和 8 个线程。权重 SHA-256 为 `fb59cbb9c2b6118b47d74105dad9532151945fc00d02462767c58456534f9f35`。按配套配置缩放短边，居中裁剪为 224 × 224 并归一化。长宽比超过 10 时直接裁取中心并缩放以控制内存。
- `labels.npz` 保存 62 个原始标签及其 768 维单位向量。生成时使用[原分词器](https://huggingface.co/imageomics/bioclip-2/tree/2957b322090f9cb17ae72c71981c7218a28d81e0)和[FP32 文本编码器](https://huggingface.co/Lumilio-Photos/bioclip-2/tree/63ab6cf1537696f5cee8f65edcd3795a25070d32/onnx)，每个名称转成小写，替换下划线为空格，只在文本输入中把 dandellion 更正为 dandelion。使用名称本身和三个提示 `a photo of a {}.`、`a close-up photo of a {}.`、`a photo of the {} plant.`。向量各自归一化，平均后再归一化。不使用样图训练或建立索引。
- 每次请求只运行一次图像编码，按余弦相似度选取最接近的一个标签，保留原拼写。无需下载或运行文本模型。

本机使用 Python 3.14.7 x64 和独立环境 `.venv`。可在项目目录运行以下测试，测试使用临时缓存。

```powershell
# 在项目根目录运行
.\.venv\Scripts\python.exe -B -m unittest -v
```

## Jenkins 测试环境部署

在 Linux x86-64 构建节点用 Jenkinsfile。需要 Git、Git Parameter、Publish Over SSH、Bash、Docker、curl、sha256sum 和 HTTPS 访问。为私有仓库配置只读凭据 `github-nightcatclub`，类型为用户名和密码，密码字段保存有该仓库 Contents 读取权限的 GitHub token。请只允许可信人员选择或修改部署分支。

构建机在首次构建时从固定版本下载模型，优先使用 HF Mirror，失败后尝试 Hugging Face。已有权重的 SHA-256 正确时直接复用。权重进入镜像，远程服务器只需从 COS 下载 tar。Git 仓库不含 ONNX 权重、用户缓存或虚拟环境。

- Jenkins 工作节点的 `/data/xiyin` 必须对应 SSH 配置 `test` 上的 `/data/jenkins/data/xiyin`。两侧使用同一文件并核对 SHA-256。
- SSH 目标 `ali_test2` 需要 Bash、base64、flock、curl、sha256sum、Docker 和创建缓存目录的权限。两端使用已配置的 `/usr/local/bin/coscmd`，对象前缀为 `/tar/test2/wild-plant-api/`。
- 容器 `xiyin-wild-plant-api` 以 UID 10001 运行，缓存持久化在 `/data/service/xiyin-wild-plant-api/cache`。首次自动建目录，已有目录须对该用户可写。每次成功验收都会保存一张向日葵测试图。
- Docker 默认将端口发布到目标机所有 IPv4 接口（`0.0.0.0:10086`）。通过 `http://服务器公网IP:10086/docs` 访问。接口无鉴权且上传图片永久保存，请在云安全组和防火墙仅允许可信来源 IP 访问该 TCP 端口。HTTP 明文传输，请勿上传敏感图片。
- 替换时有短暂停机。如启动、端口映射、文档或真实识图检查失败，脚本尝试恢复上一个容器。服务器本机检查通过后还需从外部验证公网访问。只清理本次临时 tar，不批量删除 COS 对象、服务器缓存或历史镜像。

## 本机实测

在服务已启动、无并发请求时，逐张上传 62 张 [ModelScope 样图](https://modelscope.cn/models/cubeai/cv_edible_wild_plants_classification/files)。文件统一改名为 same.jpg，分别验证缓存和标签。BioCLIP 2 的 62 次调用均成功，49 张与样图标签一致，原模型为 60 张。该样本集不能代表真实场景准确率，未做同模型浮点版与量化版的精度对照。

| 测试 | 平均用时 | 最大用时 | 低于 2 秒 |
|---|---:|---:|---:|
| 62 张不同样图逐张请求 | 99.4 ms | 126.2 ms | 62/62 |
| Sunflower.jpg 单独一次 | 1267.38 ms | 1267.38 ms | 1/1 |
| 随后同图顺序请求 10 次 | 762.27 ms | 1303.87 ms | 10/10 |

单图样本为 500 × 330 像素、143247 字节的 JPEG。耗时从客户端发起本机 HTTP 请求至获取响应，包含缓存读写和模型推理，不含服务启动。机器负载和图片大小会影响耗时。多请求会排队，不保证每张图片都低于 2 秒。

再次从 samples 目录按文件名排序逐张请求，62 张预测与第一轮完全一致。复测平均 193.23 ms，中位数 100.59 ms，最慢 1389.14 ms，62 张均低于 2 秒。
