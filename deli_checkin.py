"""得力 e+ 自动上下班打卡（MuMu 模拟器 + uiautomator2）。

由 run_checkin.bat 调用、Windows 计划任务定时触发：
    python deli_checkin.py status           # 只读当前考勤状态，不打卡
    python deli_checkin.py checkin          # 打一次卡（上班/下班按首页按钮文案自动识别）
    python deli_checkin.py checkin --force  # 跳过“不在打卡范围内”校验，强制点击

MuMu 需手动启动，并在 MuMu 侧边工具栏设置好定位；脚本不自动启停模拟器。
"""

import argparse
import json
import logging
import os
import random
import subprocess
import time
import urllib.request

ADB_PATH = r"G:\Netease\MuMu\nx_main\adb.exe"
DEVICE = "127.0.0.1:16384"
PKG = "com.delicloud.app.smartoffice"
QQ_CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qq_bot.json")

# 首页（工作台）节点 id
SEL_BTN = f"{PKG}:id/tv_check_in"            # 打卡按钮文案：上班打卡 / 下班打卡
SEL_BTN_TIME = f"{PKG}:id/tv_today_check_in_time"
SEL_LAST = f"{PKG}:id/tv_last_check_time"    # 未打卡布局：上次打卡，如 “19:32已打卡”
SEL_TODAY_RECORD = f"{PKG}:id/tv_today_record"  # 已打卡布局：“今日考勤：19:42”
SEL_RULE = f"{PKG}:id/tv_today_checkin_rule"
SEL_RANGE = f"{PKG}:id/tv_check_in_status"   # “已在打卡范围内”
SEL_TAB_HOME = f"{PKG}:id/tv_tab_home"
SEL_MAP_CHECKIN = f"{PKG}:id/tv_map_check_in"  # 定位失效布局：“重新定位”，此时不可打卡
# 打卡结果弹窗节点 id
SEL_RESULT_STATUS = f"{PKG}:id/tv_status"    # “打卡成功”
SEL_RESULT_TIME = f"{PKG}:id/tv_time"

RETRY_TIMES = 3
RETRY_GAP = 60          # 秒

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deli_checkin.log")

log = logging.getLogger("deli")


def setup_logging():
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    for h in (logging.StreamHandler(), logging.FileHandler(LOG_FILE, encoding="utf-8")):
        h.setFormatter(fmt)
        log.addHandler(h)


def _run(cmd, timeout=60):
    """执行外部命令，返回 (成功, 输出)。Windows 中文环境统一按 UTF-8 容错解码。"""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="ignore", timeout=timeout)
        return r.returncode == 0, (r.stdout or "").strip()
    except Exception as e:
        log.warning("执行 %s 失败：%s", cmd[0], e)
        return False, ""


def adb_ready():
    """ADB 端口可连且设备可执行命令。"""
    _run([ADB_PATH, "connect", DEVICE], timeout=20)
    ok, out = _run([ADB_PATH, "-s", DEVICE, "shell", "echo", "ok"], timeout=20)
    return ok and "ok" in out


def connect():
    """连接 MuMu 中的安卓设备。MuMu 需手动启动，并已设置好定位。"""
    os.environ.setdefault("ADB_PATH", ADB_PATH)
    import uiautomator2 as u2

    if not adb_ready():
        raise RuntimeError(
            f"ADB 连不上 {DEVICE}：请手动启动 MuMu，"
            "并在 MuMu 侧边工具栏重新设置定位后再执行"
        )
    return u2.connect(DEVICE)


def _text(d, sel):
    """读取节点文本；界面刷新瞬间元素可能失效，异常一律按空值处理。"""
    try:
        el = d(resourceId=sel)
        if not el.exists:
            return ""
        return (el.get_text() or "").strip()
    except Exception:
        return ""


def _first_text(d, *sels):
    """按顺序取第一个非空文本（首页有“未打卡/已打卡”两套布局）。"""
    for sel in sels:
        t = _text(d, sel)
        if t:
            return t
    return ""


def read_state(d, timeout=0):
    """读取工作台首页考勤卡片信息；timeout>0 时等待卡片数据填充完成。"""
    deadline = time.time() + timeout
    while True:
        state = {
            "button": _text(d, SEL_BTN),
            "button_time": _text(d, SEL_BTN_TIME),
            # 未打卡时是 “19:32已打卡”，已打卡布局下变为 “今日考勤：19:42”
            "last_check": _first_text(d, SEL_LAST, SEL_TODAY_RECORD),
            "rule": _text(d, SEL_RULE),
            "range": _text(d, SEL_RANGE),
            "relocate": _text(d, SEL_MAP_CHECKIN),   # 非空表示定位失效，需重新定位
        }
        # 卡片数据异步加载，按钮文案可能是半渲染的“打卡”，等完整文案再返回
        btn = state["button"]
        filled = bool(state["last_check"]) and bool(
            state["relocate"] or "上班" in btn or "下班" in btn or "已打卡" in btn
        )
        if filled or timeout <= 0 or time.time() >= deadline:
            return state
        time.sleep(0.5)


def ensure_home(d, timeout=40):
    """确保得力 e+ 停在首页（打卡卡片可见）。

    注意：该 App 在首页按返回键会直接退出到桌面，因此全程不使用 back 键。
    """
    if _home_visible(d, 1):
        return True
    if d.app_current().get("package") != PKG:
        log.info("应用不在前台，重新启动 %s", PKG)
        d.app_start(PKG, wait=True)
        if _home_visible(d, timeout):
            return True
    # 已在 App 内但不在首页：点底部“工作台”tab
    tab = d(resourceId=SEL_TAB_HOME)
    if tab.exists:
        tab.click()
        if _home_visible(d, 10):
            return True
    # 兜底：重新拉起应用首页（不能用 back，否则会退出应用）
    log.info("尝试重新打开应用首页")
    d.app_start(PKG)
    return _home_visible(d, timeout)


def _home_visible(d, timeout):
    """首页可见：可打卡按钮或“重新定位”按钮出现（含已打卡布局）。"""
    deadline = time.time() + timeout
    while True:
        try:
            if d(resourceId=SEL_BTN).exists or d(resourceId=SEL_MAP_CHECKIN).exists:
                return True
        except Exception:
            pass
        if time.time() >= deadline:
            return False
        time.sleep(0.5)


def close_result(d):
    """关闭打卡结果弹窗（左上角 X 为无 id 的 ImageButton）。"""
    btn = d(className="android.widget.ImageButton")
    if btn.exists:
        btn.click()
    else:
        d.press("back")
    time.sleep(0.8)


def wait_result(d, timeout=15):
    """等待打卡结果弹窗出现。"""
    try:
        if not d(resourceId=SEL_RESULT_STATUS).wait(timeout=timeout):
            return None
    except Exception:
        return None
    return {"status": _text(d, SEL_RESULT_STATUS), "time": _text(d, SEL_RESULT_TIME)}


def checkin(d, force=False):
    """执行一次打卡，返回结构化结果。"""
    if not ensure_home(d):
        return {"ok": False, "reason": "无法回到工作台首页（可能未登录或界面异常）"}

    state = read_state(d, timeout=10)
    if state["relocate"]:
        return {"ok": False,
                "reason": "定位不在打卡范围内（首页显示“重新定位”），"
                          "请在 MuMu 侧边工具栏重新设置定位后再打卡",
                "state": state}
    btn_text = state["button"]
    if "打卡" not in btn_text:
        return {"ok": False, "reason": f"打卡按钮不可用，文案={btn_text!r}", "state": state}

    if not force and any(k in state["range"] for k in ("不在", "超出", "范围外")):
        return {"ok": False, "reason": f"不在打卡范围内：{state['range']}", "state": state}

    before_last = state["last_check"]
    log.info("点击打卡，按钮=%s 规则=%s 上次=%s 范围=%s",
             btn_text, state["rule"], before_last, state["range"])
    d(resourceId=SEL_BTN).click()

    res = wait_result(d, timeout=15)
    if res:
        close_result(d)
        after = read_state(d, timeout=5)
        return {
            "ok": "成功" in res["status"],
            "mode": btn_text,
            "status": res["status"],
            "time": res["time"],
            "before_last": before_last,
            "after_last": after["last_check"],
            "state": state,
        }

    # 未捕获到弹窗时，用「上次打卡」变化兜底判断
    time.sleep(1.5)
    after = read_state(d)
    changed = after["last_check"] != before_last
    return {
        "ok": changed,
        "mode": btn_text,
        "status": "结果弹窗未出现，按上次打卡时间变化判断",
        "time": after["last_check"],
        "before_last": before_last,
        "after_last": after["last_check"],
        "state": state,
    }


def qq_notify(text):
    """把打卡状态私聊推送到 QQ 机器人绑定的用户。未配置时静默跳过。"""
    try:
        with open(QQ_CFG, encoding="utf-8") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        log.info("未配置 QQ 推送（没有 qq_bot.json），跳过")
        return False
    except Exception as e:
        log.warning("QQ 配置读取失败：%s", e)
        return False

    openid = cfg.get("target_openid")
    if not openid:
        log.info("未配置 QQ 推送（target_openid 为空），跳过")
        return False

    try:
        req = urllib.request.Request(
            "https://bots.qq.com/app/getAppAccessToken",
            data=json.dumps({"appId": cfg["app_id"],
                             "clientSecret": cfg["app_secret"]}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as r:
            token = json.loads(r.read().decode())["access_token"]

        req = urllib.request.Request(
            f"https://api.sgroup.qq.com/v2/users/{openid}/messages",
            data=json.dumps({"content": text, "msg_type": 0}).encode(),
            headers={
                "Authorization": f"QQBot {token}",
                "X-Union-Appid": str(cfg["app_id"]),
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=15) as r:
            resp = json.loads(r.read().decode())
        log.info("QQ 推送成功：%s", resp.get("id", ""))
        return True
    except Exception as e:
        detail = ""
        if hasattr(e, "read"):
            try:
                detail = e.read().decode()[:200]
            except Exception:
                pass
        log.warning("QQ 推送失败：%s %s", e, detail)
        return False


def build_message(ok, result):
    """组装推送到 QQ 的打卡状态文案。"""
    if not result:
        return "【得力e+】打卡失败\n原因：未知错误（未取得打卡结果）"
    if ok:
        return (f"【得力e+】{result.get('mode') or '打卡'}成功\n"
                f"打卡时间：{result.get('time') or '-'}\n"
                f"考勤记录：{result.get('after_last') or '-'}")
    reason = result.get("reason") or result.get("status") or "未知原因"
    return f"【得力e+】打卡失败\n原因：{reason}"


def do_with_retry(force=False):
    """带重连重试的打卡，返回 (ok, 最后一次结果)。"""
    last = None
    for i in range(1, RETRY_TIMES + 1):
        try:
            d = connect()
            r = checkin(d, force=force)
            last = r
            if r["ok"]:
                log.info("打卡成功：%s %s", r.get("status"), r.get("time"))
                return True, r
            log.warning("第 %d/%d 次打卡未成功：%s", i, RETRY_TIMES, r.get("reason") or r.get("status"))
        except Exception as e:  # 模拟器未启动、连接断开等
            last = {"ok": False, "reason": str(e)}
            log.warning("第 %d/%d 次执行异常：%s", i, RETRY_TIMES, e)
        if i < RETRY_TIMES:
            time.sleep(RETRY_GAP)
    return False, last


def main():
    setup_logging()
    p = argparse.ArgumentParser(description="得力 e+ 自动上下班打卡")
    p.add_argument("--delay", nargs=2, type=int, metavar=("MIN", "MAX"),
                   help="执行前随机等待的秒数区间，如 --delay 60 180")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="只读取考勤状态")
    c = sub.add_parser("checkin", help="立即打一次卡")
    c.add_argument("--force", action="store_true", help="跳过打卡范围校验")
    args = p.parse_args()

    if args.delay:
        lo, hi = sorted(args.delay)
        wait = random.randint(lo, hi)
        log.info("随机延迟 %d 秒后执行", wait)
        time.sleep(wait)

    if args.cmd == "status":
        d = connect()
        if not ensure_home(d):
            log.error("无法回到工作台首页")
            return 1
        s = read_state(d, timeout=10)
        if s["relocate"]:
            log.warning("定位失效：显示“%s”，%s；请在 MuMu 侧边工具栏重新设置定位", s["relocate"], s["range"])
        else:
            log.info("按钮=%s 时间=%s 上次=%s 规则=%s 范围=%s",
                     s["button"], s["button_time"], s["last_check"], s["rule"], s["range"])
        return 0

    if args.cmd == "checkin":
        ok, r = do_with_retry(force=args.force)
        if r:
            log.info("结果：ok=%s 文案=%s 时间=%s 上次打卡=%s", r.get("ok"), r.get("status"), r.get("time"), r.get("after_last"))
        qq_notify(build_message(ok, r))
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
