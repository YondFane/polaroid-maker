# 拍立得生成器

拍立得视频制作工具。添加照片即可导出带立体视差、吐片动画和配乐的竖屏 MP4。

## 打开程序

前往 [GitHub Releases 下载最新版](https://github.com/YondFane/polaroid-maker/releases/latest)，按电脑型号选择文件。

| 电脑 | 下载文件与使用方式 |
| --- | --- |
| Windows x64 | 双击 `PolaroidMaker-Windows-x64.exe`。 |
| Apple 芯片 Mac（M 系列） | 下载 [Apple 芯片版 DMG](https://github.com/YondFane/polaroid-maker/releases/latest/download/PolaroidMaker-macOS-arm64.dmg)。 |
| Intel Mac | 下载 [Intel 版 DMG](https://github.com/YondFane/polaroid-maker/releases/latest/download/PolaroidMaker-macOS-x86_64.dmg)。 |

Mac 版本面向 macOS 13.3 或更新版本。“关于本机”会列出 Apple 芯片或 Intel 处理器。双击 DMG，将「拍立得生成器」拖入同一窗口里的 Applications（应用程序）文件夹，拷贝完成后推出磁盘映像，即可从「应用程序」打开。发布页也提供两个架构的 ZIP。应用包自带 Python、FFmpeg、模型和预设音乐。Mac 发行包尚未经过 Apple 公证。

## 生成短片

点击 **添加图片**，Windows 按 Ctrl 多选，Mac 按 ⌘ 多选，也可以分次添加。列表从上往下就是播放顺序，可用 **上移** 和 **下移** 调整，再点绿色生成按钮。支持 JPG、PNG、WebP、BMP 和 TIFF。

- **合成一条** 为默认选项。新相纸逐张吐出、翻面，前一张退到后面叠放。单张 8 秒，每增加一张延长 3.2 秒。
- **每张一条** 会为每张图生成独立的 8 秒短片。
- **灵动** 加入弧线运镜、轻推近和相纸落下时的回弹，近景和远景随视角错动。**轻柔** 会减小摆动、推进和视差幅度。

也可以把多张图片一起拖到 Windows 程序或 Mac 应用图标上，按传入顺序直接生成一条合辑。合辑默认存到列表首张原图旁边，例如 `旅行_合辑_拍立得.mp4`。逐张输出时默认各自存到原图旁边。重名会自动加序号。点击 **更改位置** 可以改选输出目录。

程序读取照片方向，按比例把整张图片放进相框，根据每张图估计相对深度。透明区域以白色相纸为底。全程在本机完成，输出为 1080 × 1920、30 fps，并为每次吐片和翻面配上音效。渲染需要支持 OpenGL 3.3 或更新版本的图形环境。

## 背景音乐

在主窗口点击 **配乐设置与试听**。预设包括轻快拨弦、温柔电钢和复古律动，也可以点 **导入音频** 使用自己的 MP3、WAV、M4A、AAC、FLAC 或 OGG 文件。三首内置配乐都随程序离线提供。

起点和终点按秒填写。终点留空时从起点播到曲末。片段长于视频时自动截短，短于视频时会循环所选片段，首尾有淡入淡出。音乐音量可设为 0–100%，相机音效可单独开关。点击 **试听 8 秒** 可先听一次混音效果，再点 **应用**。下次双击或拖图生成时会沿用上次应用的配乐设置。

## 命令行

脚本或批处理默认逐张输出。使用 `--merge` 即可按参数顺序合成一条。`--motion gentle` 设为轻柔，默认值为 `lively`。

命令行默认以 30 fps 导出。可以加 `--fps 24` 等参数设置 1–60 的整数帧率，视频仍按原时长播放。

```powershell
& '.\PolaroidMaker-Windows-x64.exe' --cli --merge --output-dir 'D:\短片' 'D:\照片\小猫.jpg' 'D:\照片\海边.png' | Out-Null
$LASTEXITCODE
```

命令行默认仅保留相机音效。用 `--music pluck`、`--music keys` 或 `--music retro` 选择预设，也可传入本地音频路径。下例截取歌曲第 12–22 秒，音量 45%。加上 `--no-foley` 可关闭相机音效。

```powershell
& '.\PolaroidMaker-Windows-x64.exe' --cli --merge --music 'D:\音乐\我的配乐.mp3' --music-start 12 --music-end 22 --music-volume 45 'D:\照片\小猫.jpg' 'D:\照片\海边.png' | Out-Null
```

Mac 上也可从终端调用应用自带的命令行入口。以下示例假设应用放在“应用程序”文件夹。

```sh
"/Applications/拍立得生成器.app/Contents/MacOS/PolaroidMaker" --cli --merge --music pluck "$HOME/Pictures/小猫.jpg" "$HOME/Pictures/海边.png"
```

## 维护者发版

在 [Build and publish release](https://github.com/YondFane/polaroid-maker/actions/workflows/release.yml) 点击 **Run workflow**，选择要发布的分支并填写新的版本号，例如 `v1.0.1`。也可以从已推送的提交创建并推送相同格式的 Git 标签。两种入口会启动同一工作流。

Windows x64、Apple 芯片 Mac 和 Intel Mac 分别在对应系统上打包。流水线检查程序启动、深度模型和音频处理，有 OpenGL 3.3 的运行器还会实际导出并解码样片。三项构建通过后，流水线将安装包和 SHA-256 校验文件一起发布到该版本的 GitHub Release。

## 从源码运行或打包

源码使用 Python 3.12 或 3.13，需包含 Tk。Windows 中创建虚拟环境后执行以下命令，PyInstaller 产物在 dist 目录。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm polaroid.spec
```

Mac 的两个 ZIP 由 `packaging/package_macos.py` 组装。构建机需安装 Python、pip 和 Pillow。在同架构 Mac 上使用 Xcode Command Line Tools 的 Clang；跨架构或从其他系统构建时使用 Zig 0.14.1。脚本会校验固定版本的 CPython，获取目标架构的原生依赖包，编译 Finder 启动器，并保留 ZIP 内的可执行权限。首次构建需联网，用户运行打包后的应用可离线。

```sh
python packaging/package_macos.py arm64
python packaging/package_macos.py x86_64
```

在 macOS 上给上述命令加 `--dmg`，会同时生成 ZIP 和可拖拽安装的 DMG。GitHub Actions 在两个架构上分别验证磁盘映像、挂载并复制应用，推出映像后再运行导出测试。

项目源码使用 MIT 许可证。深度估计使用 Apache 2.0 许可的 Depth Anything V2 Small，许可文本随模型提供。ONNX 权重来自 onnx-community，版本 4472b7362082ad9968fee890ca0f1e5aca36b93d，SHA-256 为 fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d。[模型说明](https://huggingface.co/onnx-community/depth-anything-v2-small)

视频编码使用 imageio-ffmpeg 提供的 FFmpeg。[FFmpeg](https://ffmpeg.org/) · [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg)
