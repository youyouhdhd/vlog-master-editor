# Vlog 剪辑大师 · v1.4

文档版本　v1.2  
初版时间　2026-12-13 23:27:23（UTC+08:00，Asia/Shanghai）  
最后更新时间　2026-12-13 23:48:11（UTC+08:00，Asia/Shanghai）  
版本修改记录　v1.2　按正式仓库名更新克隆命令和安装目录。  
v1.1　使用虚构案例，补充仓库数据隔离说明。  
v1.0　随技能 v1.4 发布，说明软件依赖、安装、案例及复选流程。

**把你最想留下的镜头交给 Codex，再逐版核对它们在成片中怎么出现。** 这套技能适合旅行、家庭纪念、音乐混剪和生活记录。随附的素材选片室在本机运行，可以独立使用。

[技能入口](vlog-master-editor/SKILL.md) · [选片室使用指南](vlog-master-editor/assets/pickroom/使用指南.md) · [复选命令和数据格式](vlog-master-editor/references/pickroom.md) · [虚构陶艺案例](vlog-master-editor/references/studio-example.md)

## 先选用法

| 想做什么 | 需要准备什么 |
|---|---|
| 在 Codex 里讨论导演方案、审片或规划重剪 | 支持本地技能的 Codex 和下方技能目录。只讨论方案无需安装渲染软件 |
| 单独打开选片室 | [Python 3.9 或更高版本](https://www.python.org/downloads/) 和现代浏览器。Windows 可双击启动，其他系统从终端运行 |
| 完整预览音视频、提取实况照片 | [FFmpeg](https://ffmpeg.org/download.html) 和 ffprobe。将两者所在目录加入 PATH，或将程序放进独立选片室的 bin 目录。建议给同一 Python 环境安装 Pillow，补充缩略图和 EXIF 信息 |
| 制作可编辑的成片 | 另备可用的剪辑或渲染环境，例如 OpenFilm。请在请求中注明目标软件、工程目录和交付格式 |
| 制作三维或网页动效 | 视方案选装 [Blender](https://www.blender.org/download/) 或 [Node.js](https://nodejs.org/) 与 Three.js。仅在创作项目目录运行 `npm install --save-exact three`。普通选片无需安装这几项 |

技能包含制作流程、选片程序和检查脚本。实际成片、音乐生成和图像处理取决于当前环境的工具与授权。使用生成服务前请核对素材权限和费用。

## 安装到 Codex

在已登录该仓库账号的电脑上下载并解压源码，或用下列命令。没有 GitHub CLI 时可在仓库页面下载 ZIP，进入解压后的仓库根目录，从第二个代码块开始。

~~~powershell
gh repo clone youyouhdhd/vlog-master-editor
Set-Location vlog-master-editor
~~~

以下 PowerShell 命令适合首次安装，只复制含 SKILL.md 的内层文件夹。已有版本时先检查是否为目录联接，并把原目录备份到技能搜索路径之外，避免两个同名版本同时加载。

~~~powershell
$skills = Join-Path $HOME '.agents/skills'
$dest = Join-Path $skills 'vlog-master-editor'
if (Test-Path -LiteralPath $dest) { throw '已安装同名技能，请先检查并备份旧版' }
New-Item -ItemType Directory -Force -Path $skills | Out-Null
Copy-Item -LiteralPath './vlog-master-editor' -Destination $dest -Recurse
~~~

重新打开 Codex 并开始新对话，输入 `$vlog-master-editor`。若只想使用选片室，可以跳过技能安装，直接解压发布页的选片室独立包。

## 跑通一次本地选片

以下命令在仓库根目录执行。Windows 上若只有 `py` 命令，可把 `python` 换成 `py -3`。先确认 Python、ffmpeg 和 ffprobe 都能调用。

~~~powershell
python --version
ffmpeg -version
ffprobe -version
python -m pip install Pillow
python -B ./vlog-master-editor/scripts/check_pickroom.py
~~~

将程序部署到单独的可写目录，避免把私人数据放进 Git 仓库。下面的命令会启动本地服务并打开浏览器。

~~~powershell
$tool = './vlog-master-editor/scripts/pickroom.py'
$room = Join-Path $HOME 'Videos/旅行选片室'
python -B $tool init $room
python -B (Join-Path $room 'server.py')
~~~

1. 新建项目，先导入十几份样片。导入会复制原件并生成预览，提前确认磁盘空间。独立视频与照片碰巧同名时取消自动配对。
2. 给最喜欢的素材打四星或五星。三星默认保留，一二星待定，手动去留优先。勾选两至四份可并排比较。
3. 打开「高分待安排」，在「安排与复核」写下要留的是构图、动作还是声音。记下拟用位置。
4. 完整重剪选「最终入选」，局部修改选「成片＋复选」。先看未包含高分的提示，再决定导出范围。
5. 等页面显示已保存再关闭服务。下次在该目录双击「打开素材选片室.cmd」即可继续。

## 可直接复制的使用案例

下列示例均为虚构。素材、备份和导出目录请放在仓库外。

### 旅行长片 · 高分构图优先

> $vlog-master-editor 请读取我指定的选片室项目，沿用评分和手动去留。用四五星搭出 2 分 30 秒左右的旅行片。码头全景、船舷近景和靠岸动作要分别试排。近似连拍可以选一张代表，告诉我舍掉了哪些。实况只取稳定、有新动作的片段。保留原工程，另建时间线。

预期先得到重点镜头的安排，再进入粗剪。即使一张照片的实况声被采用，画面仍要另行核验。

### 城市夜景 · 先比较创意方向

> $vlog-master-editor 先用同一组街角橱窗与电车经过的素材做两条 8 秒样段。第一条用街灯和前景做遮罩转场，第二条尝试三维线框衔接实拍。两版用同一乐句，说明推荐哪条，先让我选择。保留车铃声。

希望保留真实光线时，可先比较精修照片和分层遮挡。需要明显的空间变化时，再验证三维镜头能否与实拍透视吻合。

### 舞台谢幕 · 只改声音和曝光

> $vlog-master-editor 锁住前面的镜头，只改最后一段。核对鞠躬、落幕和掌声的位置。保留观众的掌声，配乐沿尾音逐步退下。检查曝光跳动、音乐硬切和最后一帧。输出新版本并注明改动时间点。

### 跨版本审片 · 查找丢失的镜头

> $vlog-master-editor 先只读审阅。按原件编号对照上版和新版，找出上版有画面、本版只剩声音的高分素材，列出上轮加入、减少和移除要求是否兑现。把缺少证据的项目标成待核，不改评分。

剪辑端需提供用片 CSV、独立生成的时间线参照 JSON 和对应时间线文件。仅有 CSV 时程序只暂存，不推断整片缺失。完整流程见[成片复选](vlog-master-editor/references/pickroom.md#成片复选)。选片室可选择本机可播放的成片，按区间跳转复看。工具不会自动判断观众有没有看清主体。

## 升级与隐私

旧版先导出完整项目 ZIP，在独立的 v1.4 目录恢复，确认原件、实况、评分和备注后再切换。仅记录 JSON 依赖原项目文件。完整备份包含未入选的原件，请勿上传到代码仓库。选片室本身仅监听本机，另行调用的在线工具有各自的数据处理方式。

若预览失败，检查启动窗口能否找到 ffmpeg 和 ffprobe。若已有其它版本的部署目录，请使用新的空目录。要核对程序版本，可运行 `python -B ./vlog-master-editor/scripts/pickroom.py --version`。
