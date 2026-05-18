"""BOSS直聘自动化寻访引擎

交互策略：
  1. 截图 + EasyOCR — 识别文字位置，精准找到按钮和候选人信息
  2. pywinauto UIA — 备用方案，尝试读取控件树
  3. 坐标估算 — 最终兜底

所有操作均经过 human_sim 模块模拟人类行为。
"""

import threading
import time
import random
import json
import os
import ctypes
from ctypes import wintypes
from typing import Dict, List, Optional, Tuple
from datetime import datetime, date

import pyautogui

from core.human_sim import (
    human_delay, human_move_to, human_click, human_type,
    human_scroll, human_press, human_hotkey,
)
from core.tracker import add_contact, get_today_stats, init_db
from core.ai_chat import chat as ai_chat
import config

# 延迟加载 OCR（首次调用时初始化，避免启动等待）
_ocr_reader = None


def _get_ocr():
    global _ocr_reader
    if _ocr_reader is None:
        import easyocr
        _ocr_reader = easyocr.Reader(['ch_sim', 'en'], gpu=False, verbose=False)
    return _ocr_reader

# ---------------------------------------------------------------------------
# 窗口管理 — ctypes 直调 Win32 API，零额外依赖
# ---------------------------------------------------------------------------

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

BOSS_TITLE_KEYWORDS = ['BOSS直聘', 'BOSS', '直聘', 'zhipin', 'boss']


def _find_boss_hwnd() -> Optional[int]:
    """枚举所有可见窗口，找到 BOSS 客户端"""
    result = []

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @WNDENUMPROC
    def callback(hwnd, lParam):
        if not _user32.IsWindowVisible(hwnd):
            return True
        length = _user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buff = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buff, length + 1)
        title = buff.value
        if any(k.lower() in title.lower() for k in BOSS_TITLE_KEYWORDS):
            result.append(hwnd)
            return False  # 找到一个就停止
        return True

    _user32.EnumWindows(callback, 0)
    return result[0] if result else None


def _get_window_rect(hwnd: int) -> Tuple[int, int, int, int]:
    """获取窗口屏幕坐标 (left, top, right, bottom)"""
    r = wintypes.RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def _focus_window(hwnd: int):
    """将窗口带到前台"""
    # 如果最小化则先恢复
    if _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        time.sleep(0.3)
    _user32.SetForegroundWindow(hwnd)
    time.sleep(0.3)


def _get_window_title(hwnd: int) -> str:
    length = _user32.GetWindowTextLengthW(hwnd)
    buff = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd, buff, length + 1)
    return buff.value


# ---------------------------------------------------------------------------
# OCR 扫描 — 主方案
# ---------------------------------------------------------------------------

def _ocr_scan_window(hwnd: int) -> List[Dict]:
    """截图并用 OCR 识别所有文字区域，返回结构化的文本位置列表"""
    rect = _get_window_rect(hwnd)
    x0, y0 = rect[0], rect[1]
    w, h = rect[2] - rect[0], rect[3] - rect[1]

    img = pyautogui.screenshot(region=(x0, y0, w, h))
    img.save(os.path.join(config.DATA_DIR, "boss_scan.png"))

    import numpy as np
    reader = _get_ocr()
    raw = reader.readtext(np.array(img))

    items = []
    for bbox, text, conf in raw:
        if conf < 0.35 or len(text.strip()) < 1:
            continue
        (x1, y1), _, (x3, y3), _ = bbox
        items.append({
            'text': text.strip(),
            'x': (x1 + x3) / 2,      # 窗口相对坐标
            'y': (y1 + y3) / 2,
            'left': x1,
            'top': y1,
            'right': x3,
            'bottom': y3,
            'conf': conf,
        })
    return items


def _find_greet_buttons(items: List[Dict]) -> List[Dict]:
    """从 OCR 结果中找到所有打招呼按钮"""
    greet_keywords = ['打招呼', '回复', '沟通', '感兴趣']
    buttons = []
    for it in items:
        if any(k in it['text'] for k in greet_keywords):
            buttons.append(it)
    # 按 y 排序（从上到下）
    buttons.sort(key=lambda b: b['y'])
    return buttons


def _find_send_button(items: List[Dict]) -> Optional[Dict]:
    """在招呼弹窗中找到发送按钮"""
    for it in items:
        if '发送' in it['text']:
            return it
    return None


def _read_candidate_info_ocr(hwnd: int, btn: Dict, all_items: List[Dict]) -> Dict:
    """根据打招呼按钮位置，找到同一卡片上的候选人信息文本"""
    by = btn['y']
    bx = btn['x']

    # 卡片文本区域：按钮左侧 200~1300px，上下 -40~+80px
    card_texts = []
    for it in all_items:
        dy = it['y'] - by
        dx = bx - it['x']
        if -40 < dy < 80 and 80 < dx < 1300 and it['conf'] > 0.35:
            card_texts.append(it)

    card_texts.sort(key=lambda t: (t['y'], t['x']))

    # 排除纯 UI 标签（完整匹配）
    skip_exact = {'消息', '首页', '职位', '人才', '我的', '推荐', '搜索', '筛选',
                  '在线', '离线', '刚刚活跃', '今日活跃', '本周活跃', '本月活跃',
                  '刷新', '下一页', '上一页', '每日推荐', '填写候选要求'}
    filtered = []
    for t in card_texts:
        txt = t['text'].strip()
        if txt not in skip_exact and len(txt) >= 2:
            # 去掉纯状态后缀，提取可能的姓名
            for suffix in ['刚刚活跃', '今日活跃', '在线', '离线']:
                if txt.endswith(suffix) and len(txt) > len(suffix):
                    txt = txt[:-len(suffix)].strip()
            if txt and txt not in skip_exact:
                t['text'] = txt
                filtered.append(t)

    info = {
        "name": "候选人",
        "title": "未知职位",
        "company": "未知公司",
        "experience": "未知",
        "education": "未知",
        "salary_expect": "",
        "skills": "",
        "boss_url": "",
    }

    texts = [t['text'] for t in filtered]

    if texts:
        # 第一个通常是姓名
        info["name"] = texts[0]

        # 找职位/公司（含 · 或 / 的文本）
        for t in texts[1:]:
            if '·' in t or '/' in t:
                parts = t.replace('·', '·').replace('/', '·').split('·')
                if len(parts) >= 2:
                    info["title"] = parts[0].strip()
                    info["company"] = parts[1].strip()
                break
        else:
            # 没找到·分隔的，用第二个文本作假标题
            if len(texts) > 1:
                info["title"] = texts[1]

        # 经验/学历/薪资 — 按特征匹配
        for t in texts:
            if '年' in t and ('以上' in t or '以内' in t or t.endswith('年')):
                info["experience"] = t
            elif '岁' in t and len(t) <= 5:
                pass  # age, not experience
            elif any(k in t for k in ['本科', '硕士', '博士', '大专', '中专', '高中']):
                info["education"] = t
            elif 'K' in t.upper() or 'k' in t or '元' in t or t.replace(',', '').replace('·', '').isdigit():
                info["salary_expect"] = t
            elif len(t) >= 3 and all(c not in t for c in '岁年元Kk月天'):
                # 可能是技能标签
                if info["skills"]:
                    info["skills"] += "," + t
                else:
                    info["skills"] = t

    return info


# ---------------------------------------------------------------------------
# 截图调试
# ---------------------------------------------------------------------------

def _debug_screenshot(hwnd: int, tag: str = "debug"):
    """保存 BOSS 窗口截图到 data 目录用于调试"""
    import pyautogui
    rect = _get_window_rect(hwnd)
    img = pyautogui.screenshot(region=(rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1]))
    path = os.path.join(config.DATA_DIR, f"boss_screenshot_{tag}.png")
    img.save(path)
    return path


# ---------------------------------------------------------------------------
# 打招呼话术生成
# ---------------------------------------------------------------------------

DEFAULT_GREETINGS = [
    "您好，看了您的背景，和我们目前在招的岗位比较匹配，方便聊一下吗？",
    "你好，我是猎头，手上有一个不错的机会想和你聊聊，方便吗？",
    "Hi~ 看到你的履历挺亮眼的，我这边有个岗位可能很适合你，要不要了解一下？",
    "你好，你的工作经验和技能和我们客户的岗位需求很吻合，方便进一步沟通吗？",
]


def _generate_greeting(candidate: Dict, jd_text: str) -> str:
    """生成个性化打招呼话术"""
    # 如果 JD 为空，使用随机模板
    if not jd_text.strip():
        return random.choice(DEFAULT_GREETINGS)

    # 尝试用 AI 生成个性化话术
    try:
        prompt = f"""你是一个资深猎头，需要给一位候选人写打招呼消息。

岗位 JD：
{jd_text[:1200]}

候选人背景：
- 姓名：{candidate.get('name', '未知')}
- 当前职位：{candidate.get('title', '未知')}
- 当前公司：{candidate.get('company', '未知')}
- 工作经验：{candidate.get('experience', '未知')}
- 学历：{candidate.get('education', '未知')}
- 技能：{candidate.get('skills', '未获取')}

要求：
- 50字以内，自然亲切
- 点出候选人与岗位的匹配点
- 不要用"您"这种过于正式的称呼，用"你"即可
- 像真实的猎头在BOSS直聘上打招呼一样自然

直接输出招呼语，不要加引号或解释。"""

        messages = [{"role": "user", "content": prompt}]
        reply = ai_chat(messages)
        # 清洗 AI 回复
        reply = reply.strip().strip('"').strip("'").strip()
        # 限制长度，BOSS 打招呼有字数限制
        if len(reply) > 100:
            reply = reply[:97] + "..."
        return reply or random.choice(DEFAULT_GREETINGS)
    except Exception:
        return random.choice(DEFAULT_GREETINGS)


def _ai_evaluate_candidate(candidate: Dict, jd_text: str) -> Tuple[int, str]:
    """AI 评估候选人与 JD 匹配度，返回 (分数0-100, 简短理由)"""
    if not jd_text.strip():
        return 60, "未提供 JD，默认通过"

    try:
        prompt = f"""评估这位候选人与以下 JD 的匹配度。

JD：
{jd_text[:1500]}

候选人：
- 职位：{candidate.get('title', '未知')}
- 公司：{candidate.get('company', '未知')}
- 经验：{candidate.get('experience', '未知')}
- 学历：{candidate.get('education', '未知')}
- 技能：{candidate.get('skills', '未获取')}

返回 JSON 格式（只返回 JSON，不要其他内容）：
{{"score": 75, "reason": "一句话理由"}}"""

        messages = [{"role": "user", "content": prompt}]
        reply = ai_chat(messages)

        # 尝试解析 JSON
        try:
            # 提取 JSON 部分
            start = reply.find('{')
            end = reply.rfind('}') + 1
            if start >= 0 and end > start:
                data = json.loads(reply[start:end])
                return int(data.get("score", 60)), str(data.get("reason", ""))
        except (json.JSONDecodeError, ValueError):
            pass

        return 60, ""
    except Exception:
        return 60, ""


# ---------------------------------------------------------------------------
# 自动化主引擎
# ---------------------------------------------------------------------------

class BossAutomation:
    """BOSS 直聘自动化寻访引擎"""

    def __init__(self):
        self._running = False
        self._thread = None
        self._status = "就绪"
        self._progress = ""
        self._active_positions = []       # 本次寻访的活跃岗位列表
        self._position_progress = {}      # position_id -> 已打招呼数
        self._current_position_idx = 0    # 当前轮巡到的岗位索引

        self._full_auto = True      # 全自动模式：滚动翻页持续寻访
        self._min_score = 50        # 最低匹配分数阈值

    # ---- 公共 API ----

    @property
    def running(self):
        return self._running

    def start(self, positions: List[Dict], test_mode: bool = False) -> Dict:
        """启动寻访

        Args:
            positions: 活跃岗位列表，每项包含 id, client_name, position_title, jd_text, daily_target
            test_mode: 测试模式（仅打招呼1人后停止）
        """
        if self._running:
            return {"ok": False, "msg": "寻访已在运行中"}
        if not positions:
            return {"ok": False, "msg": "没有活跃岗位，请先在岗位列表中激活至少一个岗位"}
        self._active_positions = positions
        self._position_progress = {p["id"]: 0 for p in positions}
        self._current_position_idx = 0
        self._full_auto = not test_mode
        self._running = True
        self._status = "运行中"
        self._progress = f"已加载 {len(positions)} 个活跃岗位"

        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return {"ok": True, "msg": "寻访已启动" if self._full_auto else "测试模式 — 打招呼1人后停止"}

    def stop(self) -> Dict:
        """停止寻访"""
        if not self._running:
            return {"ok": False, "msg": "寻访未在运行"}
        self._running = False
        self._status = "已停止"
        self._progress = ""
        return {"ok": True, "msg": "寻访已停止"}

    def get_status(self) -> Dict:
        return {
            "running": self._running,
            "status": self._status,
            "progress": self._progress,
            "position_progress": dict(self._position_progress),
        }

    def get_position_progress(self) -> Dict:
        """返回每个岗位的进度"""
        return dict(self._position_progress)

    # ---- 主循环 ----

    def _run_loop(self):
        try:
            self._do_run()
        except Exception as e:
            self._status = "异常"
            self._progress = str(e)
        finally:
            self._running = False
            if self._status not in ("已停止", "异常"):
                self._status = "就绪"
                self._progress = "本轮寻访完成"

    def _do_run(self):
        # ---- Step 1: 找窗口 ----
        self._progress = "正在定位 BOSS 客户端窗口..."
        hwnd = _find_boss_hwnd()
        if not hwnd:
            self._status = "未找到BOSS窗口"
            self._progress = "请确保 BOSS 直聘客户端已打开并可见"
            return

        title = _get_window_title(hwnd)
        self._progress = f"找到 BOSS 窗口: {title[:30]}"
        human_delay("between_actions")

        # ---- Step 2: 聚焦窗口 ----
        self._progress = "聚焦 BOSS 窗口..."
        _focus_window(hwnd)
        human_delay("between_actions")

        rect = _get_window_rect(hwnd)
        win_x0, win_y0 = rect[0], rect[1]
        win_w, win_h = rect[2] - rect[0], rect[3] - rect[1]

        greeted_count = 0
        processed_keys = set()  # 已处理按钮的位置指纹，避免重复打招呼
        page = 0
        scroll_attempts = 0

        # ---- 主循环：扫描 → 打招呼 → 滚动 → 再扫描 ----
        while self._running:
            page += 1

            # 检查每日限额
            stats = get_today_stats()
            if stats["remaining"] <= 0:
                self._progress = "已达今日上限 (100人/天)，自动停止"
                break

            # OCR 扫描当前页面
            self._progress = f"OCR 扫描第 {page} 页..."
            try:
                all_items = _ocr_scan_window(hwnd)
            except Exception as e:
                self._status = "OCR 失败"
                self._progress = str(e)
                return

            greet_btns = _find_greet_buttons(all_items)

            # 过滤已处理的按钮
            new_btns = []
            for btn in greet_btns:
                key = (round(btn['x'] / 20), round(btn['y'] / 20))
                if key not in processed_keys:
                    new_btns.append(btn)

            self._progress = f"第{page}页: {len(greet_btns)} 个按钮, {len(new_btns)} 个新候选"

            # 没新候选 → 全自动模式则滚动翻页，测试模式则结束
            if not new_btns:
                if self._full_auto and scroll_attempts < 10:
                    scroll_attempts += 1
                    self._progress = f"第{page}页无新候选，向下滚动 ({scroll_attempts}/10)..."
                    # 将鼠标移到候选人列表区域中央，然后滚动
                    mid_x = win_x0 + int(win_w * 0.5)
                    mid_y = win_y0 + int(win_h * 0.6)
                    human_move_to(mid_x, mid_y)
                    human_delay("scroll")
                    # 分段滚动 3-5 次，模拟真人浏览
                    scroll_times = random.randint(3, 6)
                    for _ in range(scroll_times):
                        pyautogui.scroll(-random.randint(2, 5))
                        time.sleep(random.uniform(0.15, 0.4))
                    human_delay("page_transition")
                    continue
                else:
                    self._progress = "已无更多候选"
                    break

            scroll_attempts = 0  # 有候选就重置滚动计数

            # ---- 逐人打招呼 ----
            for i, btn in enumerate(new_btns):
                if not self._running:
                    break

                # 再次检查限额
                stats = get_today_stats()
                if stats["remaining"] <= 0:
                    self._progress = "已达今日上限，自动停止"
                    break

                # 标记已处理
                key = (round(btn['x'] / 20), round(btn['y'] / 20))
                processed_keys.add(key)

                abs_x = int(win_x0 + btn['x'])
                abs_y = int(win_y0 + btn['y'])

                # ---- 模拟阅读候选人信息 ----
                seq = greeted_count + 1
                self._progress = f"浏览候选人 #{seq}..."
                human_delay("read_card")

                # ---- 读取候选人信息 ----
                candidate = _read_candidate_info_ocr(hwnd, btn, all_items)

                # ---- 选择当前轮巡岗位（跳过已达目标的） ----
                position = self._pick_next_position()
                if position is None:
                    self._progress = "所有活跃岗位已达今日目标，自动停止"
                    self._running = False
                    break
                jd_text = position.get("jd_text", "")
                pos_id = position["id"]

                # ---- AI 评估 ----
                self._progress = f"AI 评估 #{seq}: {candidate.get('name', '候选人')} → {position['client_name']}·{position['position_title']}..."
                score, reason = _ai_evaluate_candidate(candidate, jd_text)
                self._progress = f"#{seq} 匹配度 {score}分 — {candidate.get('name', '候选人')}"

                if score < self._min_score:
                    self._progress = f"#{seq} 匹配度过低({score}分)，跳过"
                    human_delay("between_actions", 0.5)
                    continue

                # ---- 点击打招呼 ----
                self._progress = f"正在给 {candidate.get('name', '候选人')} 打招呼..."
                human_click(abs_x, abs_y)
                human_delay("between_actions", 1.5)

                # ---- 等待招呼弹窗 ----
                human_delay("think", 1.5)

                # ---- 输入招呼语 ----
                greeting = _generate_greeting(candidate, jd_text)
                self._progress = f"输入招呼语: {greeting[:30]}..."

                human_hotkey('ctrl', 'a')
                human_delay("keystroke")
                human_type(greeting)
                human_delay("think", 0.5)

                # ---- 发送 ----
                self._progress = f"发送 #{seq}..."
                human_hotkey('ctrl', 'enter')
                human_delay("after_send", 0.6)

                # 兜底：如果对话框还在，OCR 找发送按钮点击
                popup_items = _ocr_scan_window(hwnd)
                send_btn = _find_send_button(popup_items)
                if send_btn:
                    sx = int(win_x0 + send_btn['x'])
                    sy = int(win_y0 + send_btn['y'])
                    human_click(sx, sy)
                    human_delay("after_send", 0.5)

                # 确保对话框关闭
                human_press('escape')
                human_delay("keystroke")

                # ---- 记录到数据库 ----
                candidate["status"] = "已打招呼"
                candidate["position_id"] = pos_id
                pos_label = f"[{position['client_name']}·{position['position_title']}]"
                candidate["notes"] = f"{pos_label} AI匹配度: {score}分. {reason}" if reason else f"{pos_label} AI匹配度: {score}分"
                add_contact(candidate)
                greeted_count += 1
                self._position_progress[pos_id] = self._position_progress.get(pos_id, 0) + 1

                self._progress = f"已打招呼 {greeted_count} 人 — {candidate.get('name', '')}"

                # 测试模式：打完一个人就停
                if not self._full_auto:
                    self._progress = f"测试完成 — 已给 {candidate.get('name', '候选人')} 打招呼"
                    human_delay("between_actions", 2)
                    self._running = False
                    break

                # 人与人之间的随机暂停
                human_delay("between_actions", random.uniform(2.0, 6.0))

            # 测试模式退出外层循环
            if not self._full_auto:
                break

            # 全自动模式：向下滚动准备下一页
            if self._running:
                self._progress = f"第{page}页处理完毕，准备翻页..."
                mid_x = win_x0 + int(win_w * 0.5)
                mid_y = win_y0 + int(win_h * 0.7)
                human_move_to(mid_x, mid_y)
                human_delay("scroll")
                for _ in range(random.randint(4, 8)):
                    pyautogui.scroll(-random.randint(2, 4))
                    time.sleep(random.uniform(0.1, 0.3))
                human_delay("page_transition")

        self._progress = f"本轮共打招呼 {greeted_count} 人"

    # ---- 辅助方法 ----

    def _pick_next_position(self) -> Optional[Dict]:
        """轮巡选择下一个未达目标的岗位"""
        if not self._active_positions:
            return None
        # 尝试最多遍历全部岗位
        for _ in range(len(self._active_positions)):
            pos = self._active_positions[self._current_position_idx]
            self._current_position_idx = (self._current_position_idx + 1) % len(self._active_positions)
            target = pos.get("daily_target", 20)
            current = self._position_progress.get(pos["id"], 0)
            if current < target:
                return pos
        return None  # 所有岗位都达目标

    def _guess_greet_positions(self, hwnd: int) -> List[Dict]:
        """UIA 不可用时的兜底方案：根据窗口大小和典型布局估算按钮位置"""
        rect = _get_window_rect(hwnd)
        ww = rect[2] - rect[0]
        wh = rect[3] - rect[1]

        guesses = []

        # BOSS 客户端「推荐人才」页面布局经验值（相对窗口的百分比）:
        # 候选人列表从约 20% 高度开始，每张卡片约 140px 高
        # "打招呼" 按钮在卡片右侧，约在卡片 60% 高度处
        card_start_y = int(wh * 0.22)
        card_height = 140
        greet_x = int(ww * 0.80)
        padding_top = 30

        visible_cards = (wh - card_start_y) // card_height
        for i in range(min(visible_cards, 5)):
            cy = card_start_y + i * card_height + padding_top
            guesses.append({
                'rect': (rect[0] + greet_x - 40, rect[1] + cy - 15,
                         rect[0] + greet_x + 40, rect[1] + cy + 15),
                'name': f'打招呼(估算)',
            })

        return guesses

    def _read_candidate_info(self, hwnd: int, btn_rect: Tuple) -> Dict:
        """从 BOSS 窗口读取候选人信息

        优先通过 UIA 读取按钮所在卡片的兄弟控件文本；
        UIA 不可用时返回估算信息。
        """
        info = {
            "name": "候选人",
            "title": "未知职位",
            "company": "未知公司",
            "experience": "未知",
            "education": "未知",
            "salary_expect": "",
            "skills": "",
            "boss_url": "",
        }

        # 尝试通过 UIA 获取按钮所在卡片的文本
        try:
            from pywinauto import Desktop
            desktop = Desktop(backend="uia")
            for window in desktop.windows():
                for ctrl in window.descendants():
                    try:
                        name = ctrl.window_text()
                    except Exception:
                        continue
                    if not name or '打招呼' not in name:
                        continue
                    try:
                        ctrl_rect = ctrl.rectangle()
                    except Exception:
                        continue
                    # 找到匹配按钮的控件
                    if (abs(ctrl_rect.left - btn_rect[0]) < 10 and
                            abs(ctrl_rect.top - btn_rect[1]) < 10):
                        # 找到按钮所在的父容器
                        parent = ctrl
                        for _ in range(3):
                            try:
                                parent = parent.parent()
                            except Exception:
                                break
                        # 从父容器中提取所有文本
                        texts = []
                        for child in parent.descendants():
                            try:
                                t = child.window_text()
                                if t and len(t) > 1 and '打招呼' not in t:
                                    texts.append(t)
                            except Exception:
                                continue
                        if texts:
                            # 通常顺序是: 名字, 职位·公司, 经验学历, 技能标签...
                            info["name"] = texts[0] if len(texts) > 0 else info["name"]
                            # 尝试解析职位和公司
                            if len(texts) > 1:
                                parts = texts[1].replace("·", "·").split("·")
                                if len(parts) >= 2:
                                    info["title"] = parts[0].strip()
                                    info["company"] = parts[1].strip()
                                else:
                                    info["title"] = texts[1]
                            if len(texts) > 2:
                                info["experience"] = texts[2]
                            if len(texts) > 3:
                                info["education"] = texts[3]
                            info["skills"] = ",".join(texts[4:]) if len(texts) > 4 else ""
                        break
            return info
        except Exception:
            pass

        return info


# 全局单例
automation = BossAutomation()
