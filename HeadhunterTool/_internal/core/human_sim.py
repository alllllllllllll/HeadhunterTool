"""人类操作模拟模块 — Bezier曲线鼠标移动、变速打字、随机延迟

所有参数经过校准，模拟真实人类操作节奏。
BOSS直聘的反爬机制主要检测：鼠标轨迹是否为直线、操作间隔是否过于规律、打字速度是否恒定。
"""

import random
import time
import math
from typing import Tuple, Optional

import pyautogui
import pyperclip

pyautogui.FAILSAFE = False

# ---------------------------------------------------------------------------
# 延迟配置 — 不同操作类型的随机延迟范围（秒）
# ---------------------------------------------------------------------------

DELAYS = {
    "click":          (0.06, 0.18),
    "move_start":     (0.08, 0.25),
    "between_actions":(0.5, 2.0),
    "read_card":      (2.0, 6.0),
    "think":          (1.0, 3.5),
    "scroll":         (0.3, 1.0),
    "keystroke":      (0.05, 0.18),
    "after_send":     (3.0, 8.0),
    "page_transition":(2.0, 5.0),
    "browse":         (1.5, 4.0),
}


def human_delay(action: str = "between_actions", scale: float = 1.0):
    """根据操作类型随机延迟"""
    min_s, max_s = DELAYS.get(action, (0.5, 2.0))
    time.sleep(random.uniform(min_s, max_s) * scale)


# ---------------------------------------------------------------------------
# Bezier 曲线鼠标移动
# ---------------------------------------------------------------------------

def _bezier_curve(start: Tuple[float, float],
                  end: Tuple[float, float],
                  num_control: int = 2,
                  steps: int = 100):
    """生成贝塞尔曲线路径点，带随机偏移模拟手抖"""
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    dist = math.hypot(dx, dy)

    # 生成控制点 — 在直线两侧随机偏移
    control_points = []
    for i in range(num_control):
        t = (i + 1) / (num_control + 1)
        bx = start[0] + dx * t
        by = start[1] + dy * t
        offset = random.uniform(-0.35, 0.35) * dist * 0.28
        if dist > 1:
            px = -dy / dist * offset
            py = dx / dist * offset
        else:
            px, py = 0, 0
        control_points.append((bx + px, by + py))

    # De Casteljau 算法采样
    pts = [start] + control_points + [end]
    result = []
    for step in range(steps):
        t = step / (steps - 1)
        current = list(pts)
        while len(current) > 1:
            current = [
                (current[j][0] * (1 - t) + current[j + 1][0] * t,
                 current[j][1] * (1 - t) + current[j + 1][1] * t)
                for j in range(len(current) - 1)
            ]
        # 微小抖动 — 模拟手部自然震颤（标准差约 0.6px）
        result.append((current[0][0] + random.gauss(0, 0.6),
                       current[0][1] + random.gauss(0, 0.6)))
    return result


def human_move_to(x: int, y: int, duration: Optional[float] = None):
    """沿贝塞尔曲线移动鼠标到目标位置"""
    start_x, start_y = pyautogui.position()
    dist = math.hypot(x - start_x, y - start_y)

    if dist < 5:
        pyautogui.moveTo(x, y, duration=random.uniform(0.03, 0.08))
        return

    if duration is None:
        # 人类鼠标速度：约 400~1200 px/s
        speed = random.uniform(400, 1200)
        duration = dist / speed
        duration = max(0.15, min(duration, 2.5))

    human_delay("move_start")

    steps = max(30, int(duration * 200))
    num_control = random.randint(1, 3)
    curve = _bezier_curve((start_x, start_y), (x, y), num_control, steps)

    step_time = duration / steps
    for i, (px, py) in enumerate(curve):
        progress = i / steps
        # 慢-快-慢 节奏
        if progress < 0.12:
            factor = 1.5
        elif progress > 0.82:
            factor = 1.6
        else:
            factor = 0.75
        pyautogui.moveTo(px, py, duration=0)
        time.sleep(step_time * factor)

    pyautogui.moveTo(x, y, duration=0)


def human_click(x: Optional[int] = None, y: Optional[int] = None, button: str = 'left'):
    """模拟人类点击（先移动到位，停顿后点击）"""
    if x is not None and y is not None:
        human_move_to(x, y)
    human_delay("click")
    # 偶尔失误：点偏再纠正（~3% 概率）
    if random.random() < 0.03:
        ox, oy = pyautogui.position()
        pyautogui.moveTo(ox + random.randint(-4, 4), oy + random.randint(-4, 4),
                         duration=random.uniform(0.02, 0.06))
        human_delay("click")
    pyautogui.click(button=button)


def human_double_click(x: Optional[int] = None, y: Optional[int] = None):
    """模拟人类双击"""
    if x is not None and y is not None:
        human_move_to(x, y)
    human_delay("click")
    pyautogui.doubleClick()


def human_type(text: str):
    """模拟人类输入。中文走剪贴板粘贴，英文逐字符键入带随机间隔"""
    if not text:
        return

    has_chinese = any('一' <= c <= '鿿' for c in text)

    if has_chinese:
        pyperclip.copy(text)
        human_delay("keystroke", random.uniform(1.5, 3.0))
        pyautogui.hotkey('ctrl', 'v')
    else:
        for char in text:
            time.sleep(random.uniform(0.04, 0.18))
            # 约 2% 概率打错字然后回删
            if random.random() < 0.02 and char.isalpha():
                wrong = chr(ord(char) + random.choice([-1, 1]))
                pyautogui.typewrite(wrong, interval=random.uniform(0.03, 0.06))
                time.sleep(random.uniform(0.08, 0.2))
                pyautogui.press('backspace')
                time.sleep(random.uniform(0.05, 0.15))
            pyautogui.typewrite(char, interval=random.uniform(0.03, 0.06))


def human_scroll(clicks: int, x: Optional[int] = None, y: Optional[int] = None):
    """模拟人类滚轮滚动 — 分段滚动，中间有停顿"""
    if x is not None and y is not None:
        human_move_to(x, y)
    human_delay("scroll")

    remaining = abs(clicks)
    direction = 1 if clicks > 0 else -1
    while remaining > 0:
        chunk = min(random.randint(1, 4), remaining)
        pyautogui.scroll(direction * chunk)
        remaining -= chunk
        if remaining > 0:
            time.sleep(random.uniform(0.08, 0.3))


def human_press(key: str):
    """模拟按单键"""
    human_delay("keystroke")
    pyautogui.press(key)


def human_hotkey(*keys):
    """模拟组合键"""
    human_delay("keystroke")
    pyautogui.hotkey(*keys)
