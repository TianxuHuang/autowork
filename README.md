# 得力 e+ 自动打卡

通过 MuMu 安卓模拟器 + [uiautomator2](https://github.com/openatx/uiautomator2) 操作「得力 e+」App，在工作日自动完成上下班打卡，并可通过 QQ 机器人把打卡结果推送到你的私聊。

## 功能

- 按首页按钮文案自动识别「上班打卡 / 下班打卡」，无需关心当前是哪个时段
- 工作日（周一至周五）四个时点自动执行：08:50 / 12:05 / 14:50 / 18:05
- 每次执行前随机延迟 60~180 秒，避免每天时间完全固定
- 打卡成功会读取结果弹窗确认，并把状态推送到 QQ
- 失败（MuMu 未启动、定位失效等）会写日志并如实推送失败原因

## 运行环境

| 项目 | 要求 |
|---|---|
| 系统 | Windows 10/11，需保持当前用户登录状态 |
| 模拟器 | MuMu 模拟器（本项目在 MuMu 15 上验证），已安装并登录「得力 e+」 |
| Python | 3.9+，依赖见 `requirements.txt` |
| 网络 | 能访问 `bots.qq.com`、`api.sgroup.qq.com`（仅 QQ 推送需要） |

> 脚本走 ADB 通道，模拟器最小化、窗口被遮挡、电脑锁屏都不影响执行。

## 安装步骤

### 1. 准备 MuMu

1. 安装并启动 MuMu，安装「得力 e+」，登录你的账号。
2. 打开 App 首页「今日考勤」卡片，确认显示 **已在打卡范围内**。
3. 如果显示「重新定位 / 不在打卡位置内」：在 MuMu 侧边工具栏点「定位」，搜索并选中你的打卡点，保存后再刷新 App。

> **重要**：MuMu 重启后定位会被 IP 定位覆盖，需要重新设置一次定位，否则脚本会拒绝打卡（日志提示「定位失效」）。日常请保持模拟器常开。

4. 确认 ADB 可用。MuMu 默认开启 ADB，端口为 `16384`（多开实例为 `16384 + 32 × 实例序号`）。可在命令行验证：

```powershell
& "G:\Netease\MuMu\nx_main\adb.exe" connect 127.0.0.1:16384
& "G:\Netease\MuMu\nx_main\adb.exe" devices
```

### 2. 安装 Python 依赖

```powershell
python -m pip install -r requirements.txt
```

`requirements.txt` 中只有一项必需依赖：`uiautomator2`（会自动带上 `adbutils`、`requests` 等子依赖）。

### 3. 修改脚本配置

打开 `deli_checkin.py`，按自己的环境修改顶部两项（MuMu 装在默认位置时无需改动）：

```python
ADB_PATH = r"G:\Netease\MuMu\nx_main\adb.exe"   # 指向 MuMu 安装目录下的 adb.exe
DEVICE = "127.0.0.1:16384"                        # 多开时改为对应实例端口
```

如需要，可调整重试次数与间隔：

```python
RETRY_TIMES = 3    # 失败重试次数
RETRY_GAP = 60     # 重试间隔（秒）
```

### 4. 验证

```powershell
python deli_checkin.py status    # 只读状态，不会打卡
```

正常输出示例：

```
[INFO] 按钮=下班打卡 时间=20:19:50 上次=19:42已打卡 规则=白班: 09:00-12:00 15:00-18:00 范围=已在打卡范围内
```

出现以下提示说明环境未就绪，按提示处理：

| 日志 | 处理方式 |
|---|---|
| `ADB 连不上 127.0.0.1:16384` | 启动 MuMu，或用 `adb connect` 确认端口 |
| `定位失效：显示"重新定位"` | 在 MuMu 侧边工具栏重新设置定位 |
| `无法回到工作台首页` | 手动打开 App 到工作台页再试 |

确认无误后可试一次真实打卡：

```powershell
python deli_checkin.py checkin
```

### 5. 注册定时任务

以当前登录用户身份执行（无需管理员），路径按你电脑实际路径：

```powershell
d:\abc\autowork\install_tasks.bat
```

脚本会创建四个计划任务（已存在则覆盖）：

| 任务名 | 触发时间 |
|---|---|
| DeliCheckIn_Morning | 08:50（周一至周五） |
| DeliCheckIn_Noon | 12:05（周一至周五） |
| DeliCheckIn_Afternoon | 14:50（周一至周五） |
| DeliCheckIn_Evening | 18:05（周一至周五） |

每个任务执行 `run_checkin.bat --delay 60 180 checkin`，即触发后随机等待 1~3 分钟再打卡。需要改时间时编辑 `install_tasks.bat` 里的四行 `call :Create`，重新运行即可。

如需改成「每天」或增加其他时点，修改 `set "DAYS=MON,TUE,WED,THU,FRI"` 与对应 `call :Create` 行。

### 6. 可选：QQ 推送

**不推送 QQ 就完全不用管这个文件**：不创建 `qq_bot.json` 也能正常打卡，脚本会在日志里记一条 `INFO 未配置 QQ 推送（没有 qq_bot.json），跳过`，不会报错，也不影响打卡结果和退出码。

只有想接收推送时才需要下面三步：

1. 在 [QQ 开放平台](https://q.qq.com/) 创建机器人，拿到 `AppID` 与 `AppSecret`。
2. 复制 `qq_bot.example.json` 为 `qq_bot.json`，填入你的凭据：

```json
{
  "app_id": "你的AppID",
  "app_secret": "你的AppSecret",
  "target_type": "c2c",
  "target_openid": "你的 user_openid"
}
```

3. `target_openid` 无法从后台直接看到，需要让机器人收到你的一条消息才能获取：用任意 WebSocket 客户端连接 `wss://api.sgroup.qq.com/websocket`（`Authorization: QQBot <access_token>`，intents `1 << 25`），私聊机器人发一条消息，从 `C2C_MESSAGE_CREATE` 事件的 `d.author.user_openid` 取值。

> 安全提示：`qq_bot.json` 含明文 AppSecret，不要提交到公开仓库或外发。QQ 对机器人主动消息有每日配额，超出后推送会失败，但打卡本身不受影响。

## 文件说明

| 文件 | 说明 |
|---|---|
| `requirements.txt` | Python 依赖清单，`pip install -r requirements.txt` |
| `deli_checkin.py` | 主脚本：连接模拟器、识别状态、打卡、推送 |
| `run_checkin.bat` | 启动器，供计划任务调用，支持传参（默认 `checkin`） |
| `install_tasks.bat` | 注册/更新四个计划任务 |
| `qq_bot.example.json` | QQ 配置模板（可选），复制为 `qq_bot.json` 后填写 |
| `qq_bot.json` | QQ 机器人凭据与推送目标（可选，不推送就不需要此文件） |
| `deli_checkin.log` | 脚本日志，含状态、打卡结果、失败原因 |
| `checkin_run.log` | bat 层日志，含每次开始/结束时间与退出码 |

## 日常运行要求

- MuMu 保持运行（最小化即可），定位保持有效
- 电脑不进入睡眠（锁屏不影响，但需确认电源计划未设置在无操作后睡眠）
- Windows 用户保持登录状态（计划任务以交互方式运行）
- 周末不触发；法定节假日、调休需手动处理：

```powershell
# 放假期间临时禁用
Get-ScheduledTask -TaskName 'DeliCheckIn_*' | Disable-ScheduledTask
# 恢复
Get-ScheduledTask -TaskName 'DeliCheckIn_*' | Enable-ScheduledTask
# 调休补班当天手动补一次
& "d:\abc\autowork\run_checkin.bat" checkin
```

## 排查

1. 先看 `checkin_run.log` 末尾的 `exit=` 值，非 0 表示失败。
2. 再看 `deli_checkin.log` 里对应的失败原因（定位失效、ADB 断开、按钮不可用等）。
3. 手动执行 `run_checkin.bat status` 确认环境是否正常。

## 卸载

```powershell
foreach ($n in 'DeliCheckIn_Morning','DeliCheckIn_Noon','DeliCheckIn_Afternoon','DeliCheckIn_Evening') { schtasks /delete /tn $n /f }
```

删除整个目录即可清除脚本与日志。

## 免责声明

本项目仅用于个人考勤自动化学习，请遵守所在单位考勤制度与相关平台使用协议，因使用产生的后果由使用者自行承担。
