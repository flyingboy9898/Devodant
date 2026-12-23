循侍 (Devodant)

    懂记忆、能陪伴的本地化家庭智能中枢
    Memorable & Companionable Local Home Intelligence Hub

[Read the English Version](README_EN.md)

概述：
[客户端语音或文本输入] 
   → ASR 服务 → 识别为文本 -> LLM 自然语言解析并生成任务类型 JSON 格式文本 
   → 文本传给 wrapper_tools 进一步细化任务 -> tools 执行任务 → LLM接收执行结果并生成自然语言文本
   → 回复传给 TTS 服务 → 生成音频流
   → 返回客户端播放
** 完全本地部署，离线运行。
** 支持多客户。

核心亮点：
    🧠 多任务统一入口：通过自然语言（语音/文本）驱动多种智能体任务（媒体控制、知识问答、提醒、图像/视频生成、书籍阅读等）；
    🧬 多智能体协同架构：ASR → LLM（任务理解）→ Wrapper（任务分发）→ Tools（具体执行）→ TTS，形成完整闭环；
    📦 轻量+灵活部署：客户端支持 CPU/ARM/低显存设备（如树莓派），服务端模型支持 GGUF/FP16/BF16 量化，真正“离线可用”；
    🎯 强本地化记忆与控制：SQLite + Chroma 构建用户私有知识库（物品位置、书籍内容、媒体库），数据不离设备；
    🎭 人本体验设计：朗读中断恢复、书签续读、多发音人、系统消息优先级机制，体现“辅助记忆”和“陪伴式交互”。

主要任务（可扩展）：
1.图像与视频生成。生成完毕后自动播放(浏览)。
2.PDF 转 TXT ( OCR 、电子书制作)。可选转换完成后是否加入数据库。
3.本地媒体库搜索。基于 SQLite3 数据库的模糊查询。媒体类型：音频、视频、图片。示例：
“播放周璇的歌《月圆花好》。”
“播放电影《测试》。”
“把2026年的照片发给我。”
搜索到相关媒体后会自动播放(浏览)。
4.书籍内容查询。基于向量数据库(Chroma+BGE-M3)的查询。示例：
“《红楼梦》中，‘一畦春韭绿，十里稻花香’是谁的诗作？”
5.物品位置查询（辅助记忆）。基于向量数据库(Chroma+BGE-M3)的查询。示例：
“暖手宝放哪了？”
6.时间查询与定时提醒（辅助记忆）。示例：
“今天几号？”
“春节是哪天？”
“十分钟后提醒我关闭电源。”  （相对时间一次性提醒）
“上午十点提醒我去机场接机。”（固定时间一次性提醒）
“每月一号提醒我缴费。”       （固定时间重复提醒）
7.聊天。示例：
“量子力学的奠基人是谁？”

客户端 GUI 界面(PyQt6):
“语音”按钮：录音并发送给 ASR 服务端。
“发送”按钮：直接将文本发送服务端。与 ASR 服务生成的文本作用相同。
“打开”按钮：打开本地 TXT 文本，发送 TTS 服务端，生成流式音频并朗读。注意：从这里打开的文本不建立书签，只供临时阅读（如新闻）。
“朗读”按钮：朗读当前文本框内容 TTS 服务生成的流式音频。支持多发音人，可加入定制声音。
              “消息中断”机制：当朗读时有系统消息传入(如：到时提醒)，先暂停朗读，优先播放系统消息，播放完毕后恢复朗读。
              “独立书签”机制：为每本从数据库打开的书建立单独书签。
“书架”按钮：打开本地数据库中的 TXT 文本( client/book.db 中的书籍)，发送 TTS 服务端，生成流式音频并朗读。可记录进度(书签)。
“文本框”：显示打开的文本。
“文本输入框”：输入命令文本(代替语音)。
“音频播放区”：播放/控制搜索到的音频。
“功能”按钮：图像、视频生成，OCR，其它待扩展的功能、设置、工具等。

主要模型：
Qwen3.5-4B-Q8_K-GGUF（主模型，可根据硬件条件选择）(/home/<user>/model/gguf/Qwen3.5-4B/qwen3.5-4b.gguf)
Qwen-ASR-0.6B（ ASR 模型。可选1.7B）(/home/<user>/model/Qwen3-ASR-0.6B/)
Qwen3-TTS-12Hz-1.7B（ TTS 模型，包括 Base、Custom、Clone 三个模型。可选0.6B）(/home/<user>/model/Qwen3-TTS-12Hz-1.7B/Qwen3-TTS-12Hz-1.7B-Base/)
Tongyi-MAI--Z-Image-Turbo（文/图生图模型）(/home/<user>/model/Tongyi-MAI--Z-Image-Turbo/)
Lightricks--LTX-2.3（文/图生视频模型）(/home/<user>/LTX-2/model/)：
            ltx-2.3-22b-distilled-1.1.safetensors
            vae/ltx23_video_vae_bf16.safetensors
            vae/ltx23_audio_vae_bf16.safetensors
            latent_upscale_models/ltx-2.3-spatial-upscaler-x2-1.1.safetensors
Gemma-3-12B-It-V2（ LTX-2 的 text_encoder 模型，测试使用分片模型版本）(/home/<user>/model/Gemma-3-12B-It-V2/)
BAAI--bge-m3（向量数据库模型）(/home/<user>/model/BAAI--bge-m3)
注：下载好模型，并按上述路径放置。

安装：
--客户端--
硬件环境：无特殊要求。AMD64、ARM64、有无GPU均可。
软件环境：Debian12(Bookworm) Desktop，Python3.11。
           Ubuntu、深度、麒麟等其它Linux桌面系统也都可以。Windows未测试。
           # 配置基础环境
           sudo apt update
           sudo apt install -y mplayer python3-tk python3-dbus poppler-utils pkg-config libdbus-1-dev libglib2.0-dev libasound2 libportaudio2 libportaudiocpp0 libxcb-cursor0 libxcb-xtest0 libsqlite3-dev net-tools zstd cmake apt-transport-https libssl-dev portaudio19-dev libass-dev libmp3lame-dev libtheora-dev libvorbis-dev libva-dev libvdpau-dev ffmpeg sox pavucontrol vlc curl git gcc build-essential ntfs-3g unzip unrar-free zram-tools python3-dev python3-pip python3-venv python3-setuptools
           # 安装 PyQt6 依赖
           sudo apt install -y \
                    python3-pyqt6 python3-pyqt6.qtsvg fcitx5-frontend-qt6 \
                    libqt6svg6 libqt6multimedia6 libxcb-cursor0 libxkbcommon-x11-0 \
                    qt6-base-dev qt6-base-dev-tools qt6-declarative-dev \
                    libgl1-mesa-glx libgl1-mesa-dri libsm6 libice6 libfontconfig1 \
                    libfreetype6 libdbus-1-3
           # 项目环境配置（按顺序执行）：
           git clone https://github.com/flyingboy9898/Devodant.git
	   python3 -m venv Devodant_env
           source Devodant_env/bin/activate
           cd Devodant/client
           pip install --upgrade pip setuptools wheel
           pip install PyQt6==6.12.1 PyQt6_sip==13.13.1 PyQt6_Qt6==6.12.1 PyQt6-Tools==6.12.1.4.0 PySide6==6.12.1
           #pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
           pip install -r requirements_client.txt
           # 局域网设置静态 IP (组建局域网最简单的方法：所有设备设置静态 IP 后连接到同一台交换机)。示例：
           # 查看网络连接
           nmcli connection show
           # 设置静态 IP （无需网关和 DNS ）:
           sudo nmcli connection modify "连接名称" \
                ipv4.addresses 192.168.1.100/24 \  # 改为实际 IP 地址，后面 /24 不变
		ipv4.method manual
           # 客户端配置项：
           config.ini 中修改 server_url、tts_dir、client_id 三项即可。
           client_id 自己随意定义一个字符串，每个客户端都要定义一个唯一的 client_id 作为服务端标识。
           # 客户端阅读书籍库( SQLite3 库 client/book.db)添加书籍：
               方式一：可用 book_db.py 手动添加书籍，脚本内有使用方法示例说明。示例：
                        python3 book_db.py  --file path/to/your/book_file.txt
               方式二：在 GUI 界面 -> “功能”->“PDF生成TXT”中勾选“加入书架”，生成完毕后即可入库。
           # 客户端启动
           python3 gui.py
             
--服务端（简要步骤，运行中可能缺少依赖需要安装）--
⚠️ 安全警告：默认配置下，服务监听公网地址（0.0.0.0），未启用认证。请仅在物理隔离的局域网中使用；若需公网访问，必须部署反向代理（如 Nginx + Basic Auth/TLS），否则存在数据泄露/篡改风险！
硬件环境：AMD64、ARM64均可。NVIDIA GPU需要20G以上显存才能实现生图、生视频的功能。
           测试环境为：ARM64，NVIDIA GPU VRAM 128G。以下安装参数请根据实际硬件条件调整。
软件环境：Ubuntu Server，NVIDIA GPU驱动，Python3.12，venv和conda虚拟环境。
           # 基础环境配置
           sudo apt install -y curl gnupg nginx libpython3.12-dev python3-dev python3.12-dev libexpat1-dev libjs-jquery libjs-sphinxdoc libjs-underscore libpython3-dev python3-pil python3-pil.imagetk libmp3lame-dev libssl-dev git libjpeg-dev libpng-dev ffmpeg cmake
           # 安装 nodejs ，下载并添加 NodeSource GPG 密钥和仓库(llama.cpp编译需要)
           curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
           sudo apt install -y nodejs
           node -v  # 应输出 v20.x.x
           npm -v   # 应输出 >= 9.6.x
           # 安装 miniconda
           wget https://repo.anaconda.com/archive/Anaconda3-2025.12-2-Linux-aarch64.sh
           bash Anaconda3-2025.12-2-Linux-aarch64.sh
           vi ~/.bashrc
           export PATH="$HOME/anaconda3/bin:$PATH"
           source ~/.bashrc
           conda init
           conda -V
           # 局域网及静态 IP 配置同客户端。
           # 安装各项服务。将 Devodant/servers 文件夹传送到服务端备用(U盘或者 sftp 命令)，放到路径 ~/servers 。
           # 请按照以下路径名称建立文件夹和虚拟环境，可以直接使用 start_servers.sh 启动所有服务。
	   (1) Llama.cpp 服务：
           git clone https://github.com/ggml-org/llama.cpp.git
           cd llama.cpp
           cmake -B build -DGGML_CUDA=ON -DLLAMA_BUILD_UI=ON -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_BUILD_EXAMPLES=OFF
           cmake --build build --config Release -j15
           cd ~
           (2) ASR 服务：
           conda create qwen3-asr python=3.13
           conda activate qwen3-asr
           git clone https://github.com/QwenLM/Qwen3-ASR.git
           cd Qwen3-ASR
           pip install -e .
           pip install -U qwen-asr
           cp ~/servers/asr/Qwen3-ASR/* .
           cd ~
           conda deactivate
           (3) TTS 服务：
           conda create qwen3-tts python=3.13
           conda activate qwen3-tts
           git clone https://github.com/QwenLM/Qwen3-TTS.git
           cd Qwen3-TTS
           pip install -e .
           pip install -U qwen-tts
           pip install pypinyin
           cp -r ~/servers/tts/Qwen3-TTS/server .
           cd ~
           conda deactivate
           (4) Chroma 服务：
           python3 -m venv chroma-env
           source chroma-env/bin/activate
           cd chroma-env/
           cp -r ~/servers/chroma .
           pip install chroma/requirements_chroma.txt
           python3 chroma/init.db.py
           cd ~
           deactivate
           (5) 安装 LTX-2
           git clone https://github.com/Lightricks/LTX-2.git
           cd LTX-2
           uv sync --extra natten
           cp ~/servers/ltx-2/* .
           cd ~
           (6) 安装 Z-Image_Turbo。
           conda create common_flash-attn python=3.13.14
           conda activate common_flash-attn
           pip install flash-attn2  # 这步如果有问题，可以略过
           pip install git+https://github.com/huggingface/diffusers
           conda deactivate
           (6) 安装 tool-wrapper
           cp -r ~/servers/tool-wrapper .
           (7) 如果离线运行，需要客户端和服务器时间同步。先将客户端手动调准时间。
           # 客户端配置(示例 IP ：192.168.1.1)
           vi /etc/chrony/chrony.conf
           # 在文件末尾添加：
           local stratum 10
           allow 192.168.1.0/24
           # 激活服务
           sudo systemctl enable --now chronyd
           sudo systemctl restart chronyd
           # 服务器配置(示例 IP ：192.168.1.x)
           sudo systemctl status systemd-timesyncd
           sudo vi /etc/systemd/timesyncd.conf
           # 添加：
           [Time]
           NTP=192.168.1.1
           # 激活服务
           sudo systemctl restart systemd-timesyncd
           sudo systemctl status systemd-timesyncd
           sudo timedatectl set-ntp true
           (8) 设置启动和停止服务脚本和文件权限。
           cd ~
           cp ~/servers/*.* .
           sudo chmod +x start_services.sh
           sudo chmod +x stop_services.sh
           # 服务端 client_id 、路径等配置项(上述主要模型必须已经就位)。
           修改的地方比较多，建议用自动服务端配置脚本( ~/auto_servers_setup.py ):
           python3 auto_servers_setup.py
           注意：所有客户端在 config.ini 中配置的 client_id ，要手动添加到 ~/Qwen3-TTS/server/server_base_clone.py 文件的 ALLOWED_UUIDS = "" 中。
           如果需要手动逐项修改，请修改以下文件及内容：
                ~/Qwen3-ASR/asr_server.py
                ASR_MODEL_PATH = "/home/<user>/model/Qwen3-ASR-0.6B/"
                LLAMA_WRAPPER_PATH = "/home/<user>/tool-wrapper/llama_server_wrapper.py"
                ~/chroma-env/chroma/batch_insert_m3.py
                MODEL_NAME = "/home/<user>/model/BAAI--bge-m3"
                ~/chroma-env/chroma/rag_server.py
                CHROMA_MODEL_NAME = "/home/<user>/model/BAAI--bge-m3"
                ~/chroma-env/chroma/reminders/reminders-persistent.service
                ExecStart=/home/<user>/chroma-env/bin/python3 /home/<user>/chroma-env/chroma/reminders/reminders-persistent.py
                ~/LTX-2/ltx_server.py
                LTX_PROJECT_ROOT = Path("/home/<user>/LTX-2")
                LTX_MODEL_PATH = "/home/<user>/LTX-2/model/ltx-2.3_distil_bf16.safetensors"
                LTX_OUTPUT_DIR = "/home/<user>/Qwen3-TTS/server/tts_files/ltx_videos"
                TEXT_ENCODER_PATH = "/home/<user>/model/Gemma-3-12B-It-V2/"
                VIDEO_VAE_PATH = "/home/<user>/LTX-2/model/vae/ltx23_video_vae_bf16.safetensors"
                AUDIO_VAE_PATH = "/home/<user>/LTX-2/model/vae/ltx23_audio_vae_bf16.safetensors"
                SPATIAL_UPSAMPLER_PATH = "/home/<user>/LTX-2/model/latent_upscale_models/ltx-2.3-spatial-upscaler-x2-1.1.safetensors"
                ~/LTX-2/zimage_turbo.py
                ZIMAGE_MODE_DIR = "/home/<user>/model/Tongyi-MAI--Z-Image-Turbo/"
                ZIMAGE_OUTPUT_DIR = "/home/<user>/Qwen3-TTS/server/tts_files/zimage_pics/"
                ~/tool-wrapper/llama_server_wrapper.py
                TTS_FILES_DIR = Path("/home/<user>/Qwen3-TTS/server/tts_files")
                ~/tool-wrapper/tools.py
                REMINDERS_DB = "/home/<user>/chroma-env/chroma/reminders/reminders.db"
                ~/Qwen3-TTS/server/server_base_clone.py
                TTS_MODEL_PATH = "/home/<user>/model/Qwen3-TTS-12Hz-1.7B/Qwen3-TTS-12Hz-1.7B-Base/"
                ALLOWED_UUIDS = []  # 所有客户端的 client_id
                ~/start_services.sh
           # 配置 reminders 服务( systemd )
           mv ~/chroma-env/chroma/reminders/reminders-persistent.service ~/.config/systemd/user/
           systemctl --user daemon-reload
           systemctl --user enable reminders-persistent.service
           systemctl --user start reminders-persistent.service
           systemctl --user status reminders-persistent.service
           # 配置 WEB 服务。不同系统尝试找到以下文件：
           /etc/nginx/nginx.conf 或者 /etc/nginx/sites-available/default，只需修改一项:
           root /home/<user>/Qwen3-TTS/server/tts_files/media  # <user> 替换为真实路径
           提示：做一个 index.html 和几个简单的网页放在 /home/<user>/Qwen3-TTS/server/tts_files/media下，就是一个媒体服务网站(局域网)，可从客户端访问。
           # 服务端数据库
           (1) 服务端媒体库( SQLite3 库 ~/chroma-env/chroma/data/kb.db)：
               先将准备入库的媒体文件临时放入一个文件夹，入库脚本会自动将其移动到相应的媒体文件夹。
               cd ~/Qwen3-TTS/server/tts_files/media/
               python3 add_media.py
               按照提示操作即可。
           (2) 服务端书籍内容查询库( Chroma+SQLite3 )：
               cd ~/chroma-env/chroma
               python3 batch_insert_m3.py --folder path/to/your/book_name_dir
               书籍即可自动分段 Chroma+SQLite3 入库。
           (3) 服务端物品位置查询库( Chroma+SQLite3 )：
               cd ~/chroma-env/chroma
               python3 single_insert_item.py
               按照提示操作。
           # 初次分步启动，便于调试。以下是分步启动命令：
               # llama.cpp
               ./llama.cpp/build/bin/llama-server -m path/to/Qwen3.5-4B/qwen3.5-4b.gguf -c 8192 --host 0.0.0.0 --port 8080
               # Qwen3-ASR & LTX-2（同一环境）
               conda acctivate qwen3-asr
               cd Qwen3-ASR
               python3 asr_server.py
               python3 ltx_server.py
               # Qwen3-TTS
               conda acctivate qwen3-tts
               cd Qwen3-TTS/server
               python3 app.py
               # Chroma
               source chroma-env/bin/activate
               cd chroma-env/chroma
               python3 rag_server.py
               # Z-Image-Turbo
               conda activate common_flash-attn
               cd LTX-2
               python3 zimage_server.py
           # 验证通过后可以用下面命令一键启动服务：
           ./start_services.sh
           # 一键停止服务端各项服务
           ./stop_services.sh

使用建议：
1. 媒体入库和查询的过程会解析文件名称中的内容，如果格式混乱会出错。
   音频、书籍等媒体名称建议统一用 artist - title.xxx 的格式。
   视频文件名称建议用 title.era.xxx 格式。
   照片统一用年份建立文件夹(比如：2026/)。
   具体请参照服务端示例文件(~/Qwen3-TTS/server/tts_files/media/)。
2. TTS 添加发音人。
   准备一段小于30秒的语音音频文件(wav格式)，以及语音对应的文本内容，
   cd ~
   python3 auto_servers_setup.py
   选择“添加发音人”，根据提示操作。
3. 对书籍内容提问带上书名会提高召回率。比如：《淮南子》中有对‘修补月亮’的描写吗？

主要文件用途说明：
--客户端--
asr_client.py  # 客户端 ASR 相关命令发送
audio_utils.py  # 音频功能辅助
book_db.py  # 阅读书籍入库
book_split.py  # 阅读书籍分段(入库)
cache.py  # 阅读书籍进度保存(书签)
config.ini  # 配置文件
config_manager.py  # 配置文件管理
gui.py  # 主界面
image_viewer.py  # 搜索到照片媒体自动浏览
img_generator.py  # 图像生成命令发送
mplayer_player.py  # 音频播放器
ocr_generator.py  # PDF 转 TXT( OCR )命令发送
ocr_llama.py  # llama.cpp OCR 命令发送
ocr_pdf2img.py  # PDF 分解为图片
precheck_clean_text.py  # 阅读书籍入库前预处理
pro_sound.mp3  # 定时提醒消息提示音
tts_controller.py  # 客户端 TTS 相关主控
tts_streamer.py  # 客户端 TTS 相关命令发送
video_generator.py  # 视频生成命令发送
welcome_sound.wav  # 主界面启动完毕提示音
--服务端--
~/Qwen3-ASR/asr_server.py  # ASR 服务端
~/chroma-env/chroma/data/kb.db  # 查询数据库( SQLite3 )
~/chroma-env/chroma/reminders/reminders.db  # 定时提醒数据库( SQLite3 )
~/chroma-env/chroma/reminders/reminders_check.py  # 定时提醒数据库检查
~/chroma-env/chroma/reminders/reminders-persistent.py  # 定时提醒服务
~/chroma-env/chroma/reminders/batch_insert_m3.py  # 书籍(内容查询)分段批量入库( Chroma+SQLite3 )
~/chroma-env/chroma/reminders/init_db.py  # 数据库初始化
~/chroma-env/chroma/reminders/pinyin_query_module.py  # 汉字转拼音( SQLite3 查询)
~/chroma-env/chroma/reminders/rag_server.py  # 查询服务端
~/chroma-env/chroma/reminders/single_insert_item.py  # 单个物品位置入库( Chroma_SQLite3 查询)
~/LTX-2/ltx_server.py  # 视频生成服务
~/LTX-2/zimage_server.py  # 图像生成服务
~/LTX-2/zimage_turbo.py  # 图像生成功能
~/tool-wrapper/tts_notifier/tts_notifier.py  # 模块间消息转发
~/tool-wrapper/ephem_24jieqi.py  # 公历、农历、节气时间查询
~/tool-wrapper/llama_server_wrapper.py  # 任务分类
~/tool-wrapper/time_calculator.py  # 时间计算
~/tool-wrapper/tools.py  # 任务执行
~/tool-wrapper/wannianli.py  # 农历时间辅助
~/Qwen3-TTS/server/tts_files/  # 集中存放服务端生成文件( HTTP 根目录，客房端可直接下载)
~/Qwen3-TTS/server/voices/  # 存放发音人样本音频
~/Qwen3-TTS/server/app.py  # TTS 服务启动
~/Qwen3-TTS/server/qwen3_tts_service_base_clone.py  # TTS 功能
~/Qwen3-TTS/server/server_base_clone.py  # TTS 服务端
~/Qwen3-TTS/server/smart_sentence_split.py # TTS 文本分句
~/auto_servers_setup.py  # 服务端自动配置
~/start_services.sh  # 服务端一键启动
~/stop_services.sh  # 服务端一键停止

后记：
项目涉及多个领域，个人能力有限，难免疏漏。如有问题先在此致歉，欢迎提出共同探讨解决。
本项目绝大部分代码由大模型完成。主要使用的模型：
Qwen3-Coder-Next
Qwen3.6-35B-A3B
Gemma4-31B
以及 Python、PyQt等开源项目，在此一并致谢！
