#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import re
import time
import json
import subprocess
import requests
from datetime import datetime, date
from seleniumbase import SB

# 从环境变量获取配置
TG_CHAT_ID   = os.environ.get("TG_CHAT_ID") or ""
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN") or ""
BASE_URL     = "https://dashboard.katabump.com"

# ============================================================
# Telegram 推送模块（增加 email 参数）
# ============================================================
def send_tg_message(status_icon, status_text, extra_info="", email=""):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("ℹ️ 未配置 TG_BOT_TOKEN 或 TG_CHAT_ID，跳过 Telegram 推送。")
        return

    local_time = time.gmtime(time.time() + 8 * 3600)
    current_time_str = time.strftime("%Y-%m-%d %H:%M:%S", local_time)

    # 邮箱脱敏
    if '@' in email:
        name, domain = email.split('@', 1)
        if len(name) > 4:
            masked_email = f"{name[:2]}****{name[-2:]}@{domain}"
        else:
            masked_email = f"{name}@{domain}"
    else:
        masked_email = email[:2] + '****' if email else "未知"

    text = (
        f"🇫🇷 katabump 续期通知\n\n"
        f"{status_icon} {status_text}\n"
        f"👤 续期账户: {masked_email}\n"
        f"⏱️ 当前时间: {current_time_str}"
    )
    if extra_info:
        text += f"\n📝 详情: {extra_info}"

    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TG_CHAT_ID,
        "text": text
    }

    try:
        r = requests.post(url, json=payload, timeout=10)
        if r.status_code == 200:
            print("📩 Telegram 通知发送成功！")
        else:
            print(f"⚠️ Telegram 通知发送失败: {r.text}")
    except Exception as e:
        print(f"⚠️ Telegram 通知发送异常: {e}")


# ============================================================
# 下面的 _EXPAND_JS、_EXISTS_JS、_SOLVED_JS、js_fill_input、
# handle_turnstile、get_remaining_days、_read_alert、
# _goto_server_detail、_open_renew_modal、_submit_renew、
# _check_renew_result 等函数保持原样即可
# （注意：login 和 renew_server 需要接收 email/password 参数）
# ============================================================

# ...（原有辅助函数全部保留）...


def login(sb, email: str, password: str) -> bool:
    print(f"🌐 打开登录页面: {BASE_URL}/auth/login")
    sb.uc_open_with_reconnect(BASE_URL + "/auth/login", reconnect_time=8)
    time.sleep(8)

    print("⏳ 等待 Cloudflare 验证通过...")
    cf_passed = False
    for i in range(30):
        page_src = sb.get_page_source() or ""
        if 'input[name="email"]' in page_src.lower() or 'name="email"' in page_src.lower():
            cf_passed = True
            print(f"✅ Cloudflare 验证已通过（{i+1}s）")
            break
        time.sleep(1)

    if not cf_passed:
        print("⚠️ Cloudflare 验证可能未通过，继续尝试...")

    try:
        sb.wait_for_element('input[type="email"]', timeout=15)
    except Exception:
        try:
            sb.wait_for_element('input[type="Email"]', timeout=5)
        except Exception:
            print("❌ 页面未加载出登录表单")
            print(f"  当前 URL: {sb.get_current_url()}")
            print(f"  当前标题: {sb.get_title() or ''}")
            sb.save_screenshot("login_load_fail.png")
            return False

    print("🍪 关闭可能的 Cookie 弹窗...")
    try:
        for btn in sb.find_elements("button"):
            if "Accept" in (btn.text or ""):
                btn.click()
                time.sleep(0.5)
                break
    except Exception:
        pass

    print("📧 填写邮箱...")
    js_fill_input(sb, 'input[type="email"]', email)
    time.sleep(1)

    print("🔑 填写密码...")
    js_fill_input(sb, 'input[type="password"]', password)
    time.sleep(3)

    print("⏳ 等待 Turnstile 验证框出现...")
    ts_found = False
    for i in range(10):
        if sb.execute_script(_EXISTS_JS):
            ts_found = True
            print(f"✅ 检测到 Turnstile（{i+1}s）")
            break
        time.sleep(1)

    if ts_found:
        if not handle_turnstile(sb):
            print("❌ 登录界面的 Turnstile 验证失败")
            sb.save_screenshot("login_turnstile_fail.png")
            return False
    else:
        print("ℹ️ 未检测到 Turnstile")

    print("🖱️ 敲击回车提交表单...")
    sb.press_keys('input[name="password"]', '\n')

    print("⏳ 等待登录跳转...")
    for _ in range(12):
        time.sleep(1)
        cur_url = sb.get_current_url().split('?')[0].lower()
        page_title = sb.get_title() or ""
        if cur_url.startswith(f"{BASE_URL}/dashboard") or "Dashboard | KataBump" in page_title.lower():
            break

    cur_url = sb.get_current_url().split('?')[0].lower()
    page_title = sb.get_title() or ""
    if cur_url.startswith(f"{BASE_URL}/dashboard") or "Dashboard | KataBump" in page_title.lower():
        print(f"✅ 登录成功！(URL: {sb.get_current_url()}, Title: {page_title})")
        return True

    print(f"❌ 登录失败，页面未跳转到账户页。(URL: {sb.get_current_url()}, Title: {page_title})")
    sb.save_screenshot("login_failed.png")
    return False


def renew_server(sb, email: str = ""):
    """登录成功后调用：自动进入详情页 -> 检查剩余时间 -> 决定是否续期"""
    print("\n" + "#" * 25)
    print("  开始自动续期流程")
    print("#" * 25)

    if not _goto_server_detail(sb):
        return

    remaining = get_remaining_days(sb)

    if remaining > 1:
        msg = f"当前剩余 {remaining} 天，暂不需要续期"
        print(f"✅ {msg}")
        send_tg_message("✅", "服务器还很健康，跳过续期", msg, email=email)
        return

    if remaining == 0:
        print("⚠️ 今天到期，立即执行续期...")
    elif remaining == 1:
        print("⚠️ 明天到期，提前执行续期...")
    else:
        print("⚠️ 无法准确判断剩余时间，执行续期（保守策略）...")

    if not _open_renew_modal(sb):
        return

    _submit_renew(sb)
    _check_renew_result(sb, email=email)   # 注意：_check_renew_result 也要加 email 参数


def _check_renew_result(sb, email: str = ""):
    """读取页面 alert 提示，判断续期结果并推送 TG 通知"""
    print("\n📋 检查续期结果...")
    alert_text = _read_alert(sb)
    if not alert_text:
        time.sleep(3)
        alert_text = _read_alert(sb)

    if alert_text:
        print(f"📩 页面提示: {alert_text}")
        low = alert_text.lower()
        if "can't renew" in low or "unable" in low:
            send_tg_message("⏳", "未到续期时间", alert_text, email=email)
        elif any(kw in low for kw in ("renewed", "success", "extended")):
            send_tg_message("✅", "续期成功", alert_text, email=email)
        else:
            send_tg_message("ℹ️", "续期操作已执行", alert_text, email=email)
    else:
        print("ℹ️ 未检测到明确的提示框，可能续期操作未生效")
        send_tg_message("ℹ️", "续期操作已执行", "未检测到明确提示", email=email)


# ============================================================
# 脚本执行入口（支持多账号）
# ============================================================
def main():
    print("#" * 25)
    print("   katabump 自动登录续期（多账号）")
    print("#" * 25)

    # 解析多账号
    users_json = os.environ.get("USERS_JSON", "").strip()
    users = []
    if users_json:
        try:
            users = json.loads(users_json)
            if not isinstance(users, list):
                users = [users]
        except Exception as e:
            print(f"❌ USERS_JSON 解析失败: {e}")
            return
    else:
        # 兼容旧的单账号方式
        email = os.environ.get("KATABUMP_EMAIL") or ""
        password = os.environ.get("KATABUMP_PASSWORD") or ""
        if email and password:
            users = [{"email": email, "password": password}]

    if not users:
        print("❌ 没有配置任何账号（请设置 USERS_JSON 或 KATABUMP_EMAIL/PASSWORD）")
        return

    print(f"📋 共检测到 {len(users)} 个账号")

    IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
    proxy_str = os.environ.get("PROXY_SERVER", "").strip() or "http://127.0.0.1:1081"

    sb_kwargs = {"uc": True, "headless": False}
    if IS_PROXY:
        print(f"🔗 挂载代理: {proxy_str}")
        sb_kwargs["proxy"] = proxy_str
    else:
        print("🌐 未使用代理，直连访问")

    for idx, user in enumerate(users, 1):
        email = user.get("email") or user.get("username") or ""
        password = user.get("password") or ""
        if not email or not password:
            print(f"⚠️ 第 {idx} 个账号缺少 email/password，跳过")
            continue

        print("\n" + "=" * 40)
        print(f"▶ 正在处理第 {idx}/{len(users)} 个账号: {email}")
        print("=" * 40)

        try:
            with SB(**sb_kwargs) as sb:
                try:
                    sb.open("https://api.ip.sb/ip")
                    print(f"📍 当前出口IP: {sb.get_text('body')}")
                except Exception:
                    pass

                if login(sb, email, password):
                    renew_server(sb, email=email)
                else:
                    print(f"\n❌ 账号 {email} 登录失败")
                    send_tg_message("❌", "登录失败", "未知", email=email)
        except Exception as e:
            print(f"❌ 处理账号 {email} 时发生异常: {e}")
            send_tg_message("❌", "处理异常", str(e), email=email)

        # 账号之间稍微间隔，避免请求过于频繁
        if idx < len(users):
            print("⏳ 等待 10 秒后处理下一个账号...")
            time.sleep(10)

    print("\n✅ 所有账号处理完毕")


if __name__ == "__main__":
    main()
