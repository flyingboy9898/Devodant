# 循侍 (Devodant)

> **懂记忆、能陪伴的本地化家庭智能中枢**  
> *Memorable & Companionable Local Home Intelligence Hub*

[Read the English Version](README_EN.md)


## 📖 概述

**数据流向：**
`[客户端语音/文本]` → `ASR服务` → `LLM解析(JSON)` → `Wrapper细化` → `Tools执行` → `LLM生成回复` → `TTS服务` → `音频流` → `客户端播放`

**核心特性：**
*   📦 **完全本地部署，离线运行**：无需云端，数据不离设备。
*   🤝 **支持多客户**：多个客户端可同时接入同一服务端。

## ✨ 核心亮点

*   🧠 **多任务统一入口**：通过自然语言（语音/文本）驱动多种智能体任务（媒体控制、知识问答、提醒、图像/视频生成、书籍阅读等）。
*   🧬 **多智能体协同架构**：ASR → LLM（任务理解）→ Wrapper（任务分发）→ Tools（具体执行）→ TTS，形成完整闭环。
*   📦 **轻量 + 灵活部署**：客户端支持 CPU/ARM/低显存设备（如树莓派）；服务端模型支持 GGUF/FP16/BF16 量化，真正“离线可用”。
*   🎯 **强本地化记忆与控制**：基于 **SQLite + Chroma** 构建用户私有知识库（物品位置、书籍内容、媒体库），数据完全私有。
*   🎭 **人本体验设计**：朗读中断恢复、书签续读、多发音人、系统消息优先级机制，体现“辅助记忆”和“陪伴式交互”。

## 🛠 主要任务（可扩展）

1.  **图像与视频生成**：生成完毕后自动播放/浏览。
2.  **PDF 转 TXT**：支持 OCR 及电子书制作，可选是否加入数据库。
3.  **本地媒体库搜索**：基于 SQLite3 模糊查询（音频/视频/图片）。
    *   *示例*：“播放周璇的歌《月圆花好》。” / “播放电影《测试》。” / “把2026年的照片发给我。”
    *   *反馈*：搜索到相关媒体后会自动播放/浏览。
4.  **书籍内容查询**：基于向量数据库 (Chroma + BGE-M3)。
    *   *示例*：“《红楼梦》中，‘一畦春韭绿，十里稻花香’是谁的诗作？”
5.  **物品位置查询（辅助记忆）**：基于向量数据库 (Chroma + BGE-M3)。
    *   *示例*：“暖手宝放哪了？”
6.  **时间查询与定时提醒（辅助记忆）**：
    *   *示例*：“今天几号？” / “春节是哪天？”
    *   *相对时间*：“十分钟后提醒我关闭电源。”（一次性）
    *   *固定时间*：“上午十点提醒我去机场接机。”（一次性）
    *   *重复提醒*：“每月一号提醒我缴费。”（周期性）
7.  **聊天**：
    *   *示例*：“量子力学的奠基人是谁？”

## 💻 客户端 GUI 界面 (PyQt6)

*   **🎤 “语音”按钮**：录音并发送给 ASR 服务端。
*   **📤 “发送”按钮**：直接发送文本至服务端，作用等同于 ASR 识别结果。
*   **📂 “打开”按钮**：打开本地 TXT 文件，发送至 TTS 服务端流式朗读。
    *   *注意*：此类文本不建书签，仅用于临时阅读（如新闻）。
*   **🔊 “朗读”按钮**：朗读当前文本框内容。
    *   *多发音人*：支持定制声音克隆。
    *   *“消息中断”机制*：朗读时若收到系统消息（如提醒），优先播放消息，播完后自动恢复朗读。
    *   *“独立书签”机制*：为每本从数据库打开的书建立独立书签。
*   **📚 “书架”按钮**：打开本地数据库 (`client/book.db`) 中的书籍并朗读，支持记录阅读进度。
*   **📝 “文本框”**：显示打开的文本内容。
*   **⌨️ “文本输入框”**：输入命令文本（替代语音）。
*   **🎵 “音频播放区”**：控制搜索到的音频播放。
*   **⚙️ “功能”按钮**：图像/视频生成、OCR、设置、工具等扩展功能。

## 🧠 主要模型配置

> **注**：下载模型后，请按照以下路径放置，并根据实际硬件条件选择模型大小。

| 模型名称 | 用途 | 路径示例 |
| :--- | :--- | :--- |
| **Qwen3.5-4B-Q8_K-GGUF** | 主对话模型 | `/home/<user>/model/gguf/Qwen3.5-4B/qwen3.5-4b.gguf` |
| **Qwen-ASR-0.6B** | 语音识别 (ASR) | `/home/<user>/model/Qwen3-ASR-0.6B/` |
| **Qwen3-TTS-12Hz-1.7B** | 语音合成 (TTS) | `/home/<user>/model/Qwen3-TTS-12Hz-1.7B/Qwen3-TTS-12Hz-1.7B-Base/` |
| **Tongyi-MAI-Z-Image-Turbo** | 文/图生图模型 | `/home/<user>/model/Tongyi-MAI--Z-Image-Turbo/` |
| **Lightricks-LTX-2.3** | 文/图生视频模型 | `/home/<user>/LTX-2/model/` |
| **Gemma-3-12B-It-V2** | LTX-2 文本编码器 | `/home/<user>/model/Gemma-3-12B-It-V2/` |
| **BAAI-bge-m3** | 向量数据库模型 | `/home/<user>/model/BAAI--bge-m3` |

## 🚀 安装指南

### -- 客户端 --

**环境要求**：Debian12/Ubuntu/Deepin/Kylin (Linux Desktop), Python3.11。Windows 未测试。
**硬件要求**：无特殊要求，支持 AMD64/ARM64，有 GPU/无 GPU 均可。

1.  **安装基础依赖**
    ```bash
    sudo apt update
    sudo apt install -y mplayer python3-tk python3-dbus poppler-utils pkg-config libdbus-1-dev libglib2.0-dev libasound2 libportaudio2 libportaudiocpp0 libxcb-cursor0 libxcb-xtest0 libsqlite3-dev net-tools zstd cmake apt-transport-https libssl-dev portaudio19-dev libass-dev libmp3lame-dev libtheora-dev libvorbis-dev libva-dev libvdpau-dev ffmpeg sox pavucontrol vlc curl git gcc build-essential ntfs-3g unzip unrar-free zram-tools python3-dev python3-pip python3-venv python3-setuptools
    ```

2.  **安装 PyQt6 依赖**
    ```bash
    sudo apt install -y \
             python3-pyqt6 python3-pyqt6.qtsvg fcitx5-frontend-qt6 \
             libqt6svg6 libqt6multimedia6 libxcb-cursor0 libxkbcommon-x11-0 \
             libgl1-mesa-glx qt6-base-dev qt6-base-dev-tools qt6-declarative-dev \
             libgl1-mesa-glx libgl1-mesa-dri libsm6 libice6 libfontconfig1 \
             libfreetype6 libdbus-1-3
    ```

3.  **配置项目环境**
    ```bash
    git clone https://github.com/flyingboy9898/Devodant.git
    cd Devodant
    python3 -m venv Devodant_env
    source Devodant_env/bin/activate
    cd client
    pip install --upgrade pip setuptools wheel
    pip install PyQt6==6.12.1 PyQt6_sip==13.13.1 PyQt6_Qt6==6.12.1 PyQt6-Tools==6.12.1.4.0 PySide6==6.12.1
    # 如需 CPU-only PyTorch，可取消下方注释
    # pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
    pip install -r requirements_client.txt
    ```

4.  **局域网静态 IP 配置 (可选)**
    ```bash
    # 查看连接
    nmcli connection show
    # 设置静态 IP (示例)
    sudo nmcli connection modify "连接名称" ipv4.addresses 192.168.1.100/24 ipv4.method manual
    ```

5.  **客户端配置**
    编辑 `config.ini`：
    *   `server_url`: 服务端地址
    *   `tts_dir`: TTS 文件目录
    *   `client_id`: **唯一标识符**，每个客户端需自定义不同 ID。

6.  **添加书籍到客户端库**
    *   *方式一*：命令行添加
        ```bash
        python3 book_db.py --file path/to/your/book_file.txt
        ```
    *   *方式二*：GUI 中添加
        在界面点击“功能” -> “PDF生成TXT” -> 勾选“加入书架”。

7.  **启动客户端**
    ```bash
    python3 gui.py
    ```

---

### -- 服务端 --

⚠️ **安全警告**：默认监听公网 `0.0.0.0` 且无认证，建议仅在局域网使用。如需公网访问，请配置 Nginx + Basic Auth/TLS。

**环境要求**：Ubuntu Server, Python3.12, Conda, NVIDIA GPU (生图/生视频建议 >20GB VRAM)。
**测试环境**：ARM64, 128GB VRAM。

1.  **基础环境**
    ```bash
    sudo apt install -y curl gnupg nginx libpython3.12-dev python3-dev python3.12-dev libexpat1-dev libjs-jquery libjs-sphinxdoc libjs-underscore libpython3-dev python3-pil python3-pil.imagetk libmp3lame-dev libssl-dev git libjpeg-dev libpng-dev ffmpeg cmake
    ```

2.  **安装 Node.js (llama.cpp 编译需要)**
    ```bash
    curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
    sudo apt install -y nodejs
    ```

3.  **安装 Miniconda**
    ```bash
    wget https://repo.anaconda.com/archive/Anaconda3-2025.12-2-Linux-aarch64.sh
    bash Anaconda3-2025.12-2-Linux-aarch64.sh
    # 配置 PATH 并 source ~/.bashrc
    conda init
    ```

4.  **安装各项服务**
    将项目中 `servers` 文件夹复制到服务端 `~/servers`。

    *   **(1) Llama.cpp**
        ```bash
        git clone https://github.com/ggml-org/llama.cpp.git
        cd llama.cpp
        cmake -B build -DGGML_CUDA=ON ...
        cmake --build build --config Release -j15
        ```

    *   **(2) ASR 服务**
        ```bash
        conda create qwen3-asr python=3.13
        conda activate qwen3-asr
        git clone https://github.com/QwenLM/Qwen3-ASR.git
        cd Qwen3-ASR && pip install -e . && pip install -U qwen-asr
        cp ~/servers/asr/Qwen3-ASR/* .
        ```

    *   **(3) TTS 服务**
        ```bash
        conda create qwen3-tts python=3.13
        conda activate qwen3-tts
        git clone https://github.com/QwenLM/Qwen3-TTS.git
        cd Qwen3-TTS && pip install -e . && pip install -U qwen-tts pypinyin
        cp -r ~/servers/tts/Qwen3-TTS/server .
        ```

    *   **(4) Chroma 服务**
        ```bash
        python3 -m venv chroma-env
        source chroma-env/bin/activate
        cd chroma-env
        cp -r ~/servers/chroma .
        pip install chroma/requirements_chroma.txt
        python3 chroma/init.db.py
        ```

    *   **(5) LTX-2 视频生成**
        ```bash
        git clone https://github.com/Lightricks/LTX-2.git
        cd LTX-2 && uv sync --extra natten
        cp ~/servers/ltx-2/* .
        ```

    *   **(6) Z-Image Turbo & Tool-Wrapper**
        ```bash
        # Z-Image
        conda create common_flash-attn python=3.13.14
        conda activate common_flash-attn
        pip install flash-attn2
        pip install git+https://github.com/huggingface/diffusers
        
        # Tool-Wrapper
        cp -r ~/servers/tool-wrapper .
        ```

5.  **时间同步 (离线模式必需)**
    *   *客户端 (Chrony)*: 配置 `/etc/chrony/chrony.conf` 为 `local stratum 10`。
    *   *服务端 (systemd)*: 配置 `/etc/systemd/timesyncd.conf` 指向客户端 IP。

6.  **配置服务端参数**
    运行自动配置脚本：
    ```bash
    python3 auto_servers_setup.py
    ```
    如需手动修改，请参照 `README.md` 中列出的具体文件路径（如 `asr_server.py`, `rag_server.py` 等）中的路径变量。

7.  **配置定时提醒服务 (Systemd)**
    ```bash
    mv ~/chroma-env/chroma/reminders/reminders-persistent.service ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user enable --now reminders-persistent.service
    ```

8.  **配置 Web 媒体服务 (Nginx)**
    修改 `/etc/nginx/sites-available/default`:
    ```nginx
    root /home/<user>/Qwen3-TTS/server/tts_files/media;
    ```
    *提示：可在该目录下放置 `index.html` 构建局域网媒体网站。*

9.  **初始化数据库**
    *   *媒体库*：`cd ~/Qwen3-TTS/server/tts_files/media/ && python3 add_media.py`
    *   *书籍库*：`cd ~/chroma-env/chroma && python3 batch_insert_m3.py --folder path/to/books`
    *   *物品库*：`cd ~/chroma-env/chroma && python3 single_insert_item.py`

10. **启动服务**
    ```bash
    ./start_services.sh
    ```

## 💡 使用建议

1.  **文件命名规范**：媒体入库依赖文件名解析。
    *   音频/书籍：`艺术家 - 标题.格式`
    *   视频：`标题.年代.格式`
    *   照片：按年份建文件夹 (如 `照片.2026/`)
2.  **添加自定义声音**：准备 <30s 的 wav 录音及对应文本，运行 `auto_servers_setup.py` 选择“添加发音人”。
3.  **提高查询准确率**：提问书籍内容时带上书名，如“《淮南子》中...”。

## 📂 主要文件说明

### Client
| 文件 | 说明 |
| :--- | :--- |
| `gui.py` | 主界面 |
| `asr_client.py` | ASR 客户端命令 |
| `tts_controller.py` | TTS 主控逻辑 |
| `book_db.py` | 书籍入库管理 |
| `cache.py` | 书签/进度保存 |

### Server
| 路径/文件 | 说明 |
| :--- | :--- |
| `~/Qwen3-ASR/asr_server.py` | ASR 服务端 |
| `~/Qwen3-TTS/server/app.py` | TTS 服务端 |
| `~/chroma-env/chroma/rag_server.py` | 向量检索服务 |
| `~/chroma-env/chroma/reminders/` | 定时提醒相关脚本 |
| `~/LTX-2/ltx_server.py` | 视频生成服务 |
| `~/LTX-2/zimage_server.py` | 图像生成服务 |
| `~/tool-wrapper/tools.py` | 任务执行核心 |

## 📝 后记

项目涉及领域广泛，个人精力有限，难免疏漏。欢迎反馈问题，共同探讨解决。

本项目绝大部分代码由大模型辅助完成，特别致谢：
*   **Qwen3-Coder-Next**
*   **Qwen3.6-35B-A3B**
*   **Gemma4-31B**
*   Python, PyQt6 等开源社区

---
*Devodant - Your Local Home Intelligence Hub*
