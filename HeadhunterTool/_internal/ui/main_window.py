"""HeadhunterTool 主窗口 — 左侧 AI 对话 + 右侧控制面板 & 联系人列表"""

import os
from datetime import datetime

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QSplitter, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QPlainTextEdit, QFrame,
    QGroupBox, QSpacerItem, QSizePolicy, QApplication, QDialog,
    QGridLayout, QLineEdit, QFormLayout, QDialogButtonBox,
    QCheckBox, QComboBox, QTabWidget, QSpinBox, QMessageBox,
    QProgressBar,
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QEvent, QSize
from PySide6.QtGui import QFont, QColor, QPalette, QTextOption

import markdown as md_lib

from core.ai_chat import chat as ai_chat
from core.tracker import get_today_contacts, get_contact, get_today_stats, add_contact, get_all_contacts
from core.boss_automation import automation
from core.positions import (
    add_position, update_position, delete_position,
    get_position, get_all_positions, get_active_positions,
    toggle_position_active, get_position_today_stats, get_active_count,
)
import config

# ============================================================
# 样式常量
# ============================================================

PRIMARY = "#1677ff"
PRIMARY_HOVER = "#4096ff"
PRIMARY_LIGHT = "#e6f4ff"
DANGER = "#ff4d4f"
DANGER_HOVER = "#ff7875"
SUCCESS = "#00b96b"
BG = "#f5f6f8"
CARD_BG = "#ffffff"
BORDER = "#e0e0e0"
TEXT = "#1a1a1a"
TEXT_SEC = "#666666"
TEXT_HINT = "#999999"
CHAT_AI_BG = "#f0f0f0"
CHAT_USER_BG = PRIMARY
INPUT_BG = "#fafafa"

GLOBAL_STYLE = f"""
QMainWindow {{ background: {BG}; }}
QGroupBox {{
    font-weight: 600;
    border: 1px solid {BORDER};
    border-radius: 8px;
    margin-top: 12px;
    padding-top: 8px;
    background: {CARD_BG};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
    color: {TEXT};
}}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: #c0c0c0;
    border-radius: 3px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: #a0a0a0; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
"""

# ============================================================
# AI 对话线程
# ============================================================

class ChatWorker(QThread):
    finished = Signal(str)
    error = Signal(str)

    def __init__(self, messages, parent=None):
        super().__init__(parent)
        self._messages = messages

    def run(self):
        try:
            reply = ai_chat(self._messages)
            self.finished.emit(reply)
        except Exception as e:
            self.error.emit(str(e))


# ============================================================
# 加载动画
# ============================================================

class LoadingDots(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(40)
        self.setStyleSheet(f"background: {CHAT_AI_BG}; border-radius: 12px;")
        self._label = QLabel("● ○ ○")
        self._label.setStyleSheet("color: #999; font-size: 13px; background: transparent;")
        self._label.setAlignment(Qt.AlignCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.addWidget(self._label)

        self._dots = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(400)

    def _tick(self):
        self._dots = (self._dots + 1) % 3
        chars = ["○", "○", "○"]
        for i in range(self._dots + 1):
            chars[i] = "●"
        self._label.setText(" ".join(chars))

    def stop(self):
        self._timer.stop()


# ============================================================
# 聊天气泡
# ============================================================

class MessageBubble(QFrame):
    """单条聊天气泡"""

    def __init__(self, role: str, content: str, parent=None):
        super().__init__(parent)
        self.setObjectName("msgBubble")

        label = QLabel()
        label.setWordWrap(True)
        label.setTextFormat(Qt.RichText)
        label.setOpenExternalLinks(True)
        label.setText(self._render(content, role))

        inner = QVBoxLayout(self)
        inner.setContentsMargins(14, 10, 14, 10)
        inner.addWidget(label)

        if role == "user":
            self.setStyleSheet(f"""
                QFrame#msgBubble {{
                    background: {CHAT_USER_BG};
                    border-radius: 12px 4px 12px 12px;
                }}
            """)
            label.setStyleSheet("color: #ffffff; font-size: 14px; background: transparent;")
        else:
            self.setStyleSheet(f"""
                QFrame#msgBubble {{
                    background: {CHAT_AI_BG};
                    border-radius: 4px 12px 12px 12px;
                }}
            """)
            label.setStyleSheet(f"color: {TEXT}; font-size: 14px; background: transparent;")

        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        self.setMaximumWidth(620)

    @staticmethod
    def _render(text: str, role: str) -> str:
        css = """
        <style>
          body { margin: 0; font-size: 14px; line-height: 1.7; }
          p { margin: 4px 0; }
          ul, ol { padding-left: 20px; margin: 4px 0; }
          li { margin: 2px 0; }
          code {
            background: rgba(0,0,0,0.08); padding: 2px 6px;
            border-radius: 3px; font-family: "Consolas","SF Mono",monospace; font-size: 13px;
          }
          pre {
            background: #282c34; color: #abb2bf; padding: 12px 16px;
            border-radius: 6px; overflow-x: auto; margin: 8px 0;
            font-size: 13px; line-height: 1.5;
          }
          pre code { background: none; padding: 0; color: inherit; }
          strong { font-weight: 600; }
          h1, h2, h3 { font-size: 15px; font-weight: 600; margin: 8px 0 4px; }
          a { color: """ + (PRIMARY if role == "assistant" else "#ffffff") + """; }
          table { border-collapse: collapse; margin: 8px 0; }
          th, td { border: 1px solid #ddd; padding: 6px 10px; text-align: left; }
          th { background: #f5f5f5; }
        </style>
        """
        try:
            md = md_lib.Markdown(extensions=["fenced_code", "tables"])
            html = md.convert(text)
            return css + html
        except Exception:
            return css + text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")


# ============================================================
# 联系人卡片
# ============================================================

class ContactCard(QFrame):
    """联系人列表项"""
    clicked = Signal(str)  # contact_id

    def __init__(self, data: dict, parent=None):
        super().__init__(parent)
        self._id = data.get("id", "")
        self.setObjectName("contactCard")
        self.setCursor(Qt.PointingHandCursor)
        self._pressed = False

        avatar = QLabel(data.get("name", "?")[0])
        avatar.setFixedSize(38, 38)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setStyleSheet(f"""
            background: {PRIMARY}; color: #fff; border-radius: 19px;
            font-size: 15px; font-weight: 700;
        """)

        name = QLabel(data.get("name", ""))
        name.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {TEXT};")
        name.setMaximumWidth(200)

        brief = QLabel(f"{data.get('title', '')}  ·  {data.get('company', '')}")
        brief.setStyleSheet(f"font-size: 12px; color: {TEXT_SEC};")
        brief.setMaximumWidth(200)

        info = QVBoxLayout()
        info.setSpacing(2)
        info.addWidget(name)
        info.addWidget(brief)

        # 岗位标签
        pos_id = data.get("position_id", "")
        if pos_id:
            pos = get_position(pos_id)
            if pos:
                pos_tag = QLabel(f"{pos.get('client_name','')}·{pos.get('position_title','')}")
                pos_tag.setStyleSheet(f"font-size: 11px; color: {PRIMARY}; background: {PRIMARY_LIGHT}; padding: 1px 6px; border-radius: 3px; font-weight: 500;")
                pos_tag.setMaximumWidth(200)
                info.addWidget(pos_tag)

        time_str = data.get("contact_time", "")
        time_label = QLabel(time_str[11:16] if len(time_str) >= 16 else "")
        time_label.setStyleSheet(f"font-size: 11px; color: {TEXT_HINT};")

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 10, 10, 10)
        row.addWidget(avatar)
        row.addLayout(info, 1)
        row.addWidget(time_label)

        self.setStyleSheet(f"""
            QFrame#contactCard {{
                background: {CARD_BG};
                border: 1px solid #f0f0f0;
                border-radius: 8px;
            }}
            QFrame#contactCard:hover {{
                border-color: {PRIMARY};
                background: {PRIMARY_LIGHT};
            }}
        """)

    def mousePressEvent(self, e):
        self._pressed = True
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pressed:
            self.clicked.emit(self._id)
        self._pressed = False
        super().mouseReleaseEvent(e)


# ============================================================
# 岗位卡片
# ============================================================

class PositionCard(QFrame):
    """岗位列表项"""
    changed = Signal()

    def __init__(self, data: dict, parent=None):
        super().__init__(parent)
        self._id = data.get("id", "")
        self.setObjectName("positionCard")
        self.setCursor(Qt.PointingHandCursor)

        # 活跃状态圆点（点击切换）
        self._active_dot = QLabel()
        self._active_dot.setFixedSize(10, 10)
        self._update_dot(data.get("is_active", 1))
        self._active_dot.setCursor(Qt.PointingHandCursor)
        self._active_dot.mousePressEvent = lambda e: self._toggle()

        # 客户名 + 岗位名
        client_label = QLabel(data.get("client_name", ""))
        client_label.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {TEXT};")
        title_label = QLabel(data.get("position_title", ""))
        title_label.setStyleSheet(f"font-size: 12px; color: {TEXT_SEC};")

        info_layout = QVBoxLayout()
        info_layout.setSpacing(1)
        info_layout.addWidget(client_label)
        info_layout.addWidget(title_label)

        # 进度
        stats = get_position_today_stats(self._id)
        self._progress_label = QLabel(f"{stats['total']}/{stats['target']}")
        self._progress_label.setStyleSheet(f"font-size: 12px; color: {PRIMARY}; font-weight: 600;")
        self._progress_label.setFixedWidth(50)
        self._progress_label.setAlignment(Qt.AlignCenter)

        # 进度条
        self._progress_bar = QProgressBar()
        self._progress_bar.setFixedSize(80, 4)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setMaximum(stats["target"] if stats["target"] > 0 else 1)
        self._progress_bar.setValue(stats["total"])
        self._progress_bar.setStyleSheet(f"""
            QProgressBar {{ border: none; border-radius: 2px; background: #f0f0f0; }}
            QProgressBar::chunk {{ background: {SUCCESS}; border-radius: 2px; }}
        """)

        # 操作按钮
        btn_style = f"""
            QPushButton {{ border: none; font-size: 12px; color: {TEXT_HINT}; background: transparent; padding: 2px 6px; }}
            QPushButton:hover {{ color: {PRIMARY}; }}
        """

        view_btn = QPushButton("查看JD")
        view_btn.setCursor(Qt.PointingHandCursor)
        view_btn.setStyleSheet(btn_style)
        view_btn.clicked.connect(lambda: self._view_detail())

        edit_btn = QPushButton("编辑")
        edit_btn.setCursor(Qt.PointingHandCursor)
        edit_btn.setStyleSheet(btn_style)
        edit_btn.clicked.connect(lambda: self._edit())

        del_btn = QPushButton("删除")
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.setStyleSheet(f"""
            QPushButton {{ border: none; font-size: 12px; color: {TEXT_HINT}; background: transparent; padding: 2px 6px; }}
            QPushButton:hover {{ color: {DANGER}; }}
        """)
        del_btn.clicked.connect(lambda: self._delete())

        btn_row = QHBoxLayout()
        btn_row.setSpacing(4)
        btn_row.addWidget(view_btn)
        btn_row.addWidget(edit_btn)
        btn_row.addWidget(del_btn)
        btn_row.addStretch()

        # 布局
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        top_row.addWidget(self._active_dot)
        top_row.addLayout(info_layout, 1)
        top_row.addWidget(self._progress_label)
        top_row.addWidget(self._progress_bar)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(6)
        outer.addLayout(top_row)
        outer.addLayout(btn_row)

        self.setStyleSheet(f"""
            QFrame#positionCard {{
                background: {CARD_BG};
                border: 1px solid #f0f0f0;
                border-radius: 8px;
            }}
            QFrame#positionCard:hover {{
                border-color: {PRIMARY};
                background: {PRIMARY_LIGHT};
            }}
        """)

    def _update_dot(self, is_active):
        c = SUCCESS if is_active else "#d9d9d9"
        self._active_dot.setStyleSheet(f"background: {c}; border-radius: 5px;")
        self._active_dot.setToolTip("点击切换活跃状态")

    def _toggle(self):
        new_state = toggle_position_active(self._id)
        if new_state is not None:
            self._update_dot(1 if new_state else 0)
            self.changed.emit()

    def _view_detail(self):
        pos = get_position(self._id)
        if pos:
            dlg = PositionDetailDialog(pos, self)
            dlg.exec()

    def _edit(self):
        pos = get_position(self._id)
        if pos:
            dlg = PositionDialog(pos, self)
            if dlg.exec() == QDialog.Accepted:
                dlg.save()
                self.changed.emit()

    def _delete(self):
        reply = QMessageBox.question(
            self, "确认删除", "确定要删除这个岗位吗？\n历史联系记录不会被删除。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            delete_position(self._id)
            self.changed.emit()

    def update_progress(self, stats: dict = None):
        """刷新进度显示"""
        if stats is None:
            stats = get_position_today_stats(self._id)
        self._progress_label.setText(f"{stats['total']}/{stats['target']}")
        self._progress_bar.setMaximum(stats["target"] if stats["target"] > 0 else 1)
        self._progress_bar.setValue(stats["total"])


# ============================================================
# 主窗口
# ============================================================

class XunFangPanel(QWidget):
    """寻访工具模式 — AI 对话 + BOSS自动化 + 岗位管理"""

    def __init__(self):
        super().__init__()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        self._chat_history = []
        self._loading_widget = None
        self._worker = None
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._poll_status)
        self._status_timer.start(3000)

        self._position_cards = {}

        self._build_ui()
        self._load_positions()
        self._load_contacts()
        self._load_stats()
        self._poll_status()

    # ============================================================
    # 构建 UI
    # ============================================================

    def _build_ui(self):
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)
        splitter.setStyleSheet(f"QSplitter::handle {{ background: {BORDER}; }}")

        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_right_panel())
        splitter.setSizes([760, 460])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)

        self._layout.addWidget(splitter)

    # ---- 左侧：AI 对话面板 ----

    def _build_left_panel(self):
        panel = QWidget()
        panel.setStyleSheet(f"background: {CARD_BG};")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 头部
        header = QWidget()
        header.setFixedHeight(50)
        header.setStyleSheet(f"border-bottom: 1px solid {BORDER};")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 0, 8, 0)

        ai_icon = QLabel("🤖")
        ai_icon.setStyleSheet("font-size: 18px;")

        title = QLabel("寻访 AI 助手")
        title.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {TEXT};")

        self._model_badge = QLabel(config.API_MODEL or "未配置")
        self._model_badge.setStyleSheet(f"""
            font-size: 11px; padding: 2px 8px; border-radius: 4px;
            background: {PRIMARY_LIGHT}; color: {PRIMARY}; font-weight: 500;
        """)

        hl.addWidget(ai_icon)
        hl.addWidget(title)
        hl.addSpacing(6)
        hl.addWidget(self._model_badge)
        hl.addStretch()

        settings_btn = QPushButton("⚙ API设置")
        settings_btn.setFixedSize(80, 28)
        settings_btn.setCursor(Qt.PointingHandCursor)
        settings_btn.setStyleSheet(f"""
            QPushButton {{ border: 1px solid {BORDER}; border-radius: 4px;
            font-size: 12px; color: {TEXT_HINT}; background: #fff; }}
            QPushButton:hover {{ color: {PRIMARY}; border-color: {PRIMARY}; }}
        """)
        settings_btn.clicked.connect(self._open_settings)
        hl.addWidget(settings_btn)

        clear_btn = QPushButton("清空")
        clear_btn.setFixedSize(48, 28)
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setStyleSheet(f"""
            QPushButton {{ border: 1px solid {BORDER}; border-radius: 4px;
            font-size: 12px; color: {TEXT_HINT}; background: #fff; }}
            QPushButton:hover {{ color: {TEXT}; border-color: #ccc; }}
        """)
        clear_btn.clicked.connect(self._clear_chat)
        hl.addWidget(clear_btn)

        layout.addWidget(header)

        # 对话区域
        self._chat_scroll = QScrollArea()
        self._chat_scroll.setWidgetResizable(True)
        self._chat_scroll.setStyleSheet("border: none;")

        self._chat_container = QWidget()
        self._chat_container.setStyleSheet("background: transparent;")
        self._chat_layout = QVBoxLayout(self._chat_container)
        self._chat_layout.setSpacing(12)
        self._chat_layout.setContentsMargins(20, 16, 20, 16)
        self._chat_layout.addStretch()

        self._chat_scroll.setWidget(self._chat_container)
        layout.addWidget(self._chat_scroll, 1)

        # 欢迎界面
        self._show_welcome()

        # 底部输入区
        input_bar = QWidget()
        input_bar.setFixedHeight(64)
        input_bar.setStyleSheet(f"border-top: 1px solid {BORDER}; background: {INPUT_BG};")
        il = QHBoxLayout(input_bar)
        il.setContentsMargins(16, 8, 16, 8)
        il.setSpacing(10)

        self._chat_input = QPlainTextEdit()
        self._chat_input.setPlaceholderText("输入消息，例如：帮我分析这份 JD 的关键要求...")
        self._chat_input.setStyleSheet(f"""
            QPlainTextEdit {{
                border: 1px solid {BORDER}; border-radius: 8px; padding: 8px 12px;
                font-size: 14px; background: #fff;
            }}
            QPlainTextEdit:focus {{ border-color: {PRIMARY}; }}
        """)
        self._chat_input.setMaximumHeight(100)
        self._chat_input.installEventFilter(self)

        send_btn = QPushButton("发送")
        send_btn.setFixedSize(64, 40)
        send_btn.setCursor(Qt.PointingHandCursor)
        send_btn.setStyleSheet(f"""
            QPushButton {{
                background: {PRIMARY}; color: #fff; border: none;
                border-radius: 8px; font-size: 14px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {PRIMARY_HOVER}; }}
            QPushButton:disabled {{ background: #d9d9d9; }}
        """)
        send_btn.clicked.connect(self._send_message)

        il.addWidget(self._chat_input, 1)
        il.addWidget(send_btn)
        layout.addWidget(input_bar)

        self._send_btn = send_btn
        return panel

    def eventFilter(self, obj, event):
        if obj == self._chat_input and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Return and not event.modifiers() & Qt.ShiftModifier:
                self._send_message()
                return True
        return super().eventFilter(obj, event)

    # ---- 右侧面板 ----

    def _build_right_panel(self):
        panel = QWidget()
        panel.setMinimumWidth(380)
        panel.setMaximumWidth(460)
        panel.setStyleSheet(f"background: transparent;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        layout.addWidget(self._build_control_section())
        layout.addWidget(self._build_tab_widget(), 1)
        return panel

    def _build_tab_widget(self):
        """构建岗位列表 / 今日联系 标签页"""
        self._tab_widget = QTabWidget()
        self._tab_widget.setStyleSheet(f"""
            QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 8px; background: {CARD_BG}; }}
            QTabBar::tab {{
                padding: 8px 16px; font-size: 13px; color: {TEXT_HINT};
                border-bottom: 2px solid transparent;
            }}
            QTabBar::tab:selected {{ color: {PRIMARY}; border-bottom: 2px solid {PRIMARY}; font-weight: 600; }}
            QTabBar::tab:hover {{ color: {PRIMARY}; }}
        """)

        # Tab 0: 岗位列表
        self._positions_tab = self._build_positions_tab()
        self._tab_widget.addTab(self._positions_tab, "岗位列表")

        # Tab 1: 今日联系
        self._contacts_tab = self._build_contacts_section()
        self._tab_widget.addTab(self._contacts_tab, "今日联系")

        return self._tab_widget

    def _build_positions_tab(self):
        """构建岗位列表标签页"""
        panel = QWidget()
        panel.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 新增按钮
        hdr = QWidget()
        hdr.setStyleSheet("background: transparent;")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(10, 8, 10, 4)
        self._positions_count_label = QLabel("0 个岗位")
        self._positions_count_label.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT}; font-weight: 500;")

        add_btn = QPushButton("+ 新增岗位")
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.setStyleSheet(f"""
            QPushButton {{ border: 1px solid {PRIMARY}; border-radius: 4px;
            font-size: 12px; color: {PRIMARY}; padding: 4px 12px; background: #fff; }}
            QPushButton:hover {{ background: {PRIMARY_LIGHT}; }}
        """)
        add_btn.clicked.connect(self._on_add_position)
        hl.addWidget(self._positions_count_label)
        hl.addStretch()
        hl.addWidget(add_btn)
        layout.addWidget(hdr)

        # 岗位卡片滚动区域
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: none;")

        self._positions_widget = QWidget()
        self._positions_widget.setStyleSheet("background: transparent;")
        self._positions_layout = QVBoxLayout(self._positions_widget)
        self._positions_layout.setContentsMargins(10, 0, 10, 8)
        self._positions_layout.setSpacing(6)
        self._positions_layout.addStretch()

        scroll.setWidget(self._positions_widget)
        layout.addWidget(scroll, 1)

        self._show_empty_positions()
        return panel

    def _build_control_section(self):
        group = QGroupBox(" 控制面板")
        g = QVBoxLayout(group)
        g.setSpacing(10)

        # 状态
        status_row = QHBoxLayout()
        self._status_dot = QLabel()
        self._status_dot.setFixedSize(8, 8)
        self._update_dot_style("ready")

        self._status_text = QLabel("就绪")
        self._status_text.setStyleSheet(f"font-size: 14px; font-weight: 500; color: {TEXT};")

        status_row.addWidget(self._status_dot)
        status_row.addWidget(self._status_text)
        status_row.addStretch()
        g.addLayout(status_row)

        # 进度
        self._progress_label = QLabel("")
        self._progress_label.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT};")
        g.addWidget(self._progress_label)

        # 按钮
        btn_row = QHBoxLayout()
        self._btn_start = QPushButton("▶  开始寻访")
        self._btn_start.setCursor(Qt.PointingHandCursor)
        self._btn_start.setStyleSheet(f"""
            QPushButton {{
                background: {PRIMARY}; color: #fff; border: none;
                border-radius: 8px; padding: 10px 0; font-size: 14px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {PRIMARY_HOVER}; }}
            QPushButton:disabled {{ background: #d9d9d9; color: #fff; }}
        """)
        self._btn_start.clicked.connect(self._start_automation)

        self._btn_stop = QPushButton("⏹  停止")
        self._btn_stop.setCursor(Qt.PointingHandCursor)
        self._btn_stop.setEnabled(False)
        self._btn_stop.setStyleSheet(f"""
            QPushButton {{
                background: #fff; color: {DANGER}; border: 1px solid {DANGER};
                border-radius: 8px; padding: 10px 0; font-size: 14px; font-weight: 600;
            }}
            QPushButton:hover {{ background: #fff1f0; }}
            QPushButton:disabled {{ border-color: #d9d9d9; color: #d9d9d9; }}
        """)
        self._btn_stop.clicked.connect(self._stop_automation)

        btn_row.addWidget(self._btn_start, 1)
        btn_row.addWidget(self._btn_stop, 1)
        g.addLayout(btn_row)

        # 测试模式开关
        self._test_mode_check = QCheckBox("测试模式 (仅打招呼1人后停止)")
        self._test_mode_check.setCursor(Qt.PointingHandCursor)
        self._test_mode_check.setStyleSheet(f"""
            QCheckBox {{ font-size: 12px; color: {TEXT_HINT}; spacing: 6px; }}
            QCheckBox:hover {{ color: {TEXT}; }}
            QCheckBox::indicator {{ width: 16px; height: 16px; }}
        """)
        g.addWidget(self._test_mode_check)

        # 统计
        stats_row = QHBoxLayout()
        self._stat_total = self._make_stat("0", "今日联系")
        self._stat_remain = self._make_stat("100", "剩余配额")
        self._stat_active = self._make_stat("0", "活跃岗位")
        stats_row.addWidget(self._stat_total, 1)
        stats_row.addWidget(self._stat_remain, 1)
        stats_row.addWidget(self._stat_active, 1)
        g.addLayout(stats_row)

        return group

    def _build_contacts_section(self):
        group = QGroupBox(" 今日联系记录")
        g = QVBoxLayout(group)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(0)

        # 头部计数
        hdr = QWidget()
        hdr.setStyleSheet("background: transparent;")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(14, 4, 14, 4)
        self._contact_count_label = QLabel("0 人")
        self._contact_count_label.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT}; font-weight: 500;")
        hl.addStretch()
        hl.addWidget(self._contact_count_label)
        g.addWidget(hdr)

        # 列表滚动区
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: none;")

        self._contacts_widget = QWidget()
        self._contacts_widget.setStyleSheet("background: transparent;")
        self._contacts_layout = QVBoxLayout(self._contacts_widget)
        self._contacts_layout.setContentsMargins(10, 0, 10, 8)
        self._contacts_layout.setSpacing(6)
        self._contacts_layout.addStretch()

        scroll.setWidget(self._contacts_widget)
        g.addWidget(scroll, 1)

        self._show_empty_contacts()
        return group

    @staticmethod
    def _make_stat(num: str, label: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet("QFrame { background: #fafafa; border-radius: 8px; }")
        l = QVBoxLayout(card)
        l.setContentsMargins(0, 10, 0, 10)
        num_lbl = QLabel(num)
        num_lbl.setAlignment(Qt.AlignCenter)
        num_lbl.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {PRIMARY};")
        text_lbl = QLabel(label)
        text_lbl.setAlignment(Qt.AlignCenter)
        text_lbl.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT}; margin-top: 2px;")
        l.addWidget(num_lbl)
        l.addWidget(text_lbl)
        return card

    # ============================================================
    # 对话功能
    # ============================================================

    def _show_welcome(self):
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        l = QVBoxLayout(w)
        l.setAlignment(Qt.AlignCenter)
        l.setSpacing(12)

        icon = QLabel("🎯")
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet("font-size: 40px;")
        title = QLabel("你好，我是你的寻访 AI 助手")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(f"font-size: 17px; font-weight: 600; color: {TEXT};")

        hints = QLabel(
            "<p style='margin-bottom:6px;'>我可以帮你：</p>"
            "<ul>"
            "<li>分析岗位 JD，提炼筛选关键词</li>"
            "<li>优化候选人打招呼话术</li>"
            "<li>评估候选人与岗位的匹配度</li>"
            "<li>提供行业洞察和招聘建议</li>"
            "</ul>"
            f"<p style='margin-top:10px;color:{PRIMARY};font-weight:500;'>试着粘贴一份 JD 或描述你正在寻找的岗位吧</p>"
        )
        hints.setStyleSheet(f"font-size: 13px; color: {TEXT_SEC}; line-height: 1.8; padding: 16px 20px; background: #fafafa; border-radius: 10px;")
        hints.setMaximumWidth(440)
        hints.setWordWrap(True)

        l.addStretch()
        l.addWidget(icon)
        l.addWidget(title)
        l.addWidget(hints, 0, Qt.AlignCenter)
        l.addStretch()

        self._welcome_widget = w
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, w)

    def _remove_welcome(self):
        if hasattr(self, '_welcome_widget') and self._welcome_widget:
            self._chat_layout.removeWidget(self._welcome_widget)
            self._welcome_widget.deleteLater()
            self._welcome_widget = None

    def _send_message(self):
        text = self._chat_input.toPlainText().strip()
        if not text or self._worker:
            return

        self._chat_input.clear()
        self._remove_welcome()
        self._chat_history.append({"role": "user", "content": text})
        self._add_bubble("user", text)

        # 加载动画
        self._loading_widget = LoadingDots()
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, self._loading_widget, 0, Qt.AlignLeft)
        self._scroll_chat_bottom()

        self._send_btn.setEnabled(False)
        self._worker = ChatWorker(self._chat_history)
        self._worker.finished.connect(self._on_reply)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_reply(self, reply: str):
        if self._loading_widget:
            self._loading_widget.stop()
            self._chat_layout.removeWidget(self._loading_widget)
            self._loading_widget.deleteLater()
            self._loading_widget = None

        self._chat_history.append({"role": "assistant", "content": reply})
        self._add_bubble("assistant", reply)
        self._worker = None
        self._send_btn.setEnabled(True)
        self._chat_input.setFocus()

    def _on_error(self, err: str):
        self._on_reply(f"AI 服务异常: {err}\n\n请检查 DeepSeek API Key 是否已正确配置。")

    def _add_bubble(self, role: str, content: str):
        bubble = MessageBubble(role, content)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if role == "user":
            row.addStretch()
            row.addWidget(bubble)
        else:
            row.addWidget(bubble)
            row.addStretch()

        wrapper = QWidget()
        wrapper.setLayout(row)
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, wrapper)
        self._scroll_chat_bottom()

    def _scroll_chat_bottom(self):
        QTimer.singleShot(50, lambda: self._chat_scroll.verticalScrollBar().setValue(
            self._chat_scroll.verticalScrollBar().maximum()
        ))

    def _clear_chat(self):
        self._chat_history = []
        while self._chat_layout.count() > 1:
            item = self._chat_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._show_welcome()

    def _open_settings(self):
        dlg = SettingsDialog(self)
        if dlg.exec() == QDialog.Accepted:
            dlg.save()

    # ============================================================
    # 联系人
    # ============================================================

    def _load_contacts(self):
        contacts = get_today_contacts()
        self._render_contacts(contacts)

    def _render_contacts(self, contacts):
        # 清除旧卡片
        for i in reversed(range(self._contacts_layout.count())):
            w = self._contacts_layout.itemAt(i).widget()
            if w:
                self._contacts_layout.removeWidget(w)
                w.deleteLater()
        self._contacts_layout.addStretch()

        if not contacts:
            self._show_empty_contacts()
        else:
            for c in contacts:
                card = ContactCard(c)
                card.clicked.connect(self._show_contact_detail)
                self._contacts_layout.insertWidget(self._contacts_layout.count() - 1, card)

        self._contact_count_label.setText(f"{len(contacts)} 人")

    def _show_empty_contacts(self):
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setAlignment(Qt.AlignCenter)
        icon = QLabel("📭")
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet("font-size: 32px;")
        txt = QLabel("暂无联系记录")
        txt.setAlignment(Qt.AlignCenter)
        txt.setStyleSheet(f"font-size: 13px; color: {TEXT_HINT};")
        sub = QLabel("开始寻访后，联系过的人会出现在这里")
        sub.setAlignment(Qt.AlignCenter)
        sub.setStyleSheet(f"font-size: 12px; color: #ccc;")
        el.addStretch()
        el.addWidget(icon)
        el.addWidget(txt)
        el.addWidget(sub)
        el.addStretch()
        self._contacts_layout.insertWidget(self._contacts_layout.count() - 1, empty)

    def _show_contact_detail(self, contact_id: str):
        contact = get_contact(contact_id)
        if contact:
            dlg = ContactDialog(contact, self)
            dlg.exec()

    # ============================================================
    # 统计
    # ============================================================

    def _load_stats(self):
        stats = get_today_stats()
        self._stat_total.findChild(QLabel).setText(str(stats["total"]))
        self._stat_remain.findChild(QLabel).setText(str(stats["remaining"]))
        active = get_active_count()
        self._stat_active.findChild(QLabel).setText(str(active))

    # ============================================================
    # 岗位管理
    # ============================================================

    def _load_positions(self):
        positions = get_all_positions()
        self._render_positions(positions)

    def _render_positions(self, positions):
        # 清除旧卡片
        self._position_cards.clear()
        for i in reversed(range(self._positions_layout.count())):
            w = self._positions_layout.itemAt(i).widget()
            if w:
                self._positions_layout.removeWidget(w)
                w.deleteLater()
        self._positions_layout.addStretch()

        if not positions:
            self._show_empty_positions()
        else:
            for pos in positions:
                card = PositionCard(pos)
                card.changed.connect(self._on_position_changed)
                self._positions_layout.insertWidget(self._positions_layout.count() - 1, card)
                self._position_cards[pos["id"]] = card

        self._positions_count_label.setText(f"{len(positions)} 个岗位")

    def _show_empty_positions(self):
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setAlignment(Qt.AlignCenter)
        icon = QLabel("📋")
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet("font-size: 32px;")
        txt = QLabel("暂无岗位")
        txt.setAlignment(Qt.AlignCenter)
        txt.setStyleSheet(f"font-size: 13px; color: {TEXT_HINT};")
        sub = QLabel("点击「+ 新增岗位」添加客户和 JD")
        sub.setAlignment(Qt.AlignCenter)
        sub.setStyleSheet(f"font-size: 12px; color: #ccc;")
        el.addStretch()
        el.addWidget(icon)
        el.addWidget(txt)
        el.addWidget(sub)
        el.addStretch()
        self._positions_layout.insertWidget(self._positions_layout.count() - 1, empty)

    def _on_add_position(self):
        dlg = PositionDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            dlg.save()
            self._load_positions()
            self._load_stats()

    def _on_position_changed(self):
        """岗位变动后刷新列表和统计"""
        self._load_positions()
        self._load_stats()

    # ============================================================
    # 自动化控制
    # ============================================================

    def _start_automation(self):
        active_positions = get_active_positions()
        if not active_positions:
            QMessageBox.warning(self, "无活跃岗位", "没有活跃的岗位，请先在「岗位列表」中激活至少一个岗位。")
            return

        test_mode = self._test_mode_check.isChecked()
        result = automation.start(active_positions, test_mode=test_mode)
        if result["ok"]:
            self._btn_start.setEnabled(False)
            self._btn_stop.setEnabled(True)
            self._test_mode_check.setEnabled(False)
            pos_names = "、".join(f"{p['client_name']}·{p['position_title']}" for p in active_positions[:3])
            if len(active_positions) > 3:
                pos_names += f" 等{len(active_positions)}个岗位"
            mode = "测试模式" if test_mode else "全自动模式"
            self._progress_label.setText(f"{mode} | {pos_names}")
        else:
            QMessageBox.warning(self, "启动失败", result.get("msg", "启动失败"))
        self._poll_status()

    def _stop_automation(self):
        automation.stop()
        self._btn_start.setEnabled(True)
        self._btn_stop.setEnabled(False)
        self._test_mode_check.setEnabled(True)
        self._poll_status()

    def _poll_status(self):
        status = automation.get_status()
        self._status_text.setText(status["status"])
        self._progress_label.setText(status.get("progress", ""))

        if status["running"]:
            self._update_dot_style("running")
            self._btn_start.setEnabled(False)
            self._btn_stop.setEnabled(True)
            # 更新岗位卡片进度
            pos_progress = status.get("position_progress", {})
            for pid, card in self._position_cards.items():
                if pid in pos_progress:
                    stats = get_position_today_stats(pid)
                    card.update_progress(stats)
        else:
            if status["status"] == "已停止":
                self._update_dot_style("stopped")
            else:
                self._update_dot_style("ready")
            self._btn_start.setEnabled(True)
            self._btn_stop.setEnabled(False)

            # 检查是否需要刷新
            if status.get("progress", "").endswith("完成") or status.get("progress", "").startswith("所有活跃岗位已达"):
                self._load_contacts()
                self._load_stats()
                self._load_positions()

    def _update_dot_style(self, state: str):
        colors = {"ready": "#d9d9d9", "running": SUCCESS, "stopped": DANGER}
        c = colors.get(state, "#d9d9d9")
        self._status_dot.setStyleSheet(f"background: {c}; border-radius: 4px;")


# ============================================================
# API 设置弹窗
# ============================================================

class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("API 设置")
        self.setMinimumWidth(480)
        self.setStyleSheet(f"background: {CARD_BG};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("API 配置")
        title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {TEXT};")

        subtitle = QLabel(
            '支持 OpenAI、DeepSeek、Ollama 等所有 OpenAI 兼容接口。\n'
            '请填入您的 API 密钥和端点信息。'
        )
        subtitle.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT}; line-height: 1.6;")

        layout.addWidget(title)
        layout.addWidget(subtitle)

        # 供应商选择
        provider_layout = QHBoxLayout()
        provider_label = QLabel("API 提供商")
        provider_label.setStyleSheet(f"font-size: 13px; color: {TEXT_SEC};")
        self._provider_combo = QComboBox()
        self._provider_combo.setStyleSheet(f"""
            QComboBox {{
                border: 1px solid {BORDER}; border-radius: 6px;
                padding: 8px 12px; font-size: 13px; background: #fff;
            }}
            QComboBox:hover {{ border-color: {PRIMARY}; }}
            QComboBox::drop-down {{ border: none; width: 24px; }}
            QComboBox QAbstractItemView {{
                selection-background-color: {PRIMARY_LIGHT};
                selection-color: {TEXT};
            }}
        """)
        for key, info in config.PROVIDER_PRESETS.items():
            self._provider_combo.addItem(info["label"], (info["base_url"], info["model"]))
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)

        provider_layout.addWidget(provider_label)
        provider_layout.addWidget(self._provider_combo, 1)
        layout.addLayout(provider_layout)

        # 表单
        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignRight)

        line_style = f"""
            QLineEdit {{
                border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 12px;
                font-size: 13px; background: #fff;
            }}
            QLineEdit:focus {{ border-color: {PRIMARY}; }}
        """

        self._key_input = QLineEdit()
        self._key_input.setEchoMode(QLineEdit.Password)
        self._key_input.setPlaceholderText("sk-...")
        self._key_input.setText(config.DEEPSEEK_API_KEY)
        self._key_input.setStyleSheet(line_style)
        self._key_input.textChanged.connect(self._on_fields_manual_edit)

        key_row = QHBoxLayout()
        key_row.setSpacing(0)
        key_row.addWidget(self._key_input, 1)
        self._toggle_btn = QPushButton("👁")
        self._toggle_btn.setFixedSize(36, 36)
        self._toggle_btn.setCursor(Qt.PointingHandCursor)
        self._toggle_btn.setStyleSheet(f"""
            QPushButton {{ border: 1px solid {BORDER}; border-radius: 6px;
            font-size: 14px; background: #fff; margin-left: 6px; }}
            QPushButton:hover {{ background: #f0f0f0; }}
        """)
        self._toggle_btn.clicked.connect(self._toggle_key_visibility)
        key_row.addWidget(self._toggle_btn)

        key_widget = QWidget()
        key_widget.setLayout(key_row)
        form.addRow(QLabel("API Key"), key_widget)

        self._url_input = QLineEdit()
        self._url_input.setText(config.DEEPSEEK_BASE_URL)
        self._url_input.setStyleSheet(line_style)
        self._url_input.textChanged.connect(self._on_fields_manual_edit)
        form.addRow(QLabel("Base URL"), self._url_input)

        self._model_input = QLineEdit()
        self._model_input.setText(config.DEEPSEEK_MODEL)
        self._model_input.setStyleSheet(line_style)
        self._model_input.textChanged.connect(self._on_fields_manual_edit)
        form.addRow(QLabel("模型"), self._model_input)

        for i in range(form.rowCount()):
            label = form.itemAt(i, QFormLayout.LabelRole)
            if label and label.widget():
                label.widget().setStyleSheet(f"font-size: 13px; color: {TEXT_SEC};")

        layout.addLayout(form)

        # 匹配初始供应商选择
        self._init_provider_selection()

        layout.addSpacing(8)

        # 状态提示
        self._status_label = QLabel("")
        self._status_label.setStyleSheet(f"font-size: 12px; color: {SUCCESS};")
        self._status_label.setVisible(False)
        layout.addWidget(self._status_label)

        # 按钮行: [测试连接] ... [取消] [保存]
        btn_layout = QHBoxLayout()

        self._test_btn = QPushButton("测试连接")
        self._test_btn.setCursor(Qt.PointingHandCursor)
        self._test_btn.setStyleSheet(f"""
            QPushButton {{
                border: 1px solid {PRIMARY}; border-radius: 6px;
                padding: 10px 20px; font-size: 13px;
                background: #fff; color: {PRIMARY};
            }}
            QPushButton:hover {{ background: {PRIMARY_LIGHT}; }}
        """)
        self._test_btn.clicked.connect(self._test_connection)

        cancel_btn = QPushButton("取消")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setStyleSheet(f"""
            QPushButton {{
                border: 1px solid {BORDER}; border-radius: 6px; padding: 10px 20px;
                font-size: 13px; background: #fff; color: {TEXT};
            }}
            QPushButton:hover {{ border-color: {PRIMARY}; color: {PRIMARY}; }}
        """)

        save_btn = QPushButton("保存")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setStyleSheet(f"""
            QPushButton {{
                background: {PRIMARY}; color: #fff; border: none;
                border-radius: 6px; padding: 10px 24px; font-size: 14px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {PRIMARY_HOVER}; }}
        """)

        btn_layout.addWidget(self._test_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(save_btn)
        layout.addLayout(btn_layout)

        save_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)

    def _init_provider_selection(self):
        """根据当前的 URL 和 model 匹配初始供应商"""
        current_url = self._url_input.text().strip()
        current_model = self._model_input.text().strip()
        for key, info in config.PROVIDER_PRESETS.items():
            if key != "custom" and info["base_url"] == current_url and info["model"] == current_model:
                self._provider_combo.setCurrentText(info["label"])
                return
        self._provider_combo.setCurrentText("自定义")

    def _on_provider_changed(self, idx):
        """供应商下拉切换时自动填充 Base URL 和模型"""
        label = self._provider_combo.currentText()
        for key, info in config.PROVIDER_PRESETS.items():
            if info["label"] == label and key != "custom":
                # 断开 textChanged 信号，避免触发手动编辑切换为自定义
                self._url_input.textChanged.disconnect(self._on_fields_manual_edit)
                self._model_input.textChanged.disconnect(self._on_fields_manual_edit)
                self._url_input.setText(info["base_url"])
                self._model_input.setText(info["model"])
                self._url_input.textChanged.connect(self._on_fields_manual_edit)
                self._model_input.textChanged.connect(self._on_fields_manual_edit)
                break

    def _on_fields_manual_edit(self):
        """用户手动修改 URL 或模型时，切换到自定义"""
        current_label = self._provider_combo.currentText()
        current_url = self._url_input.text().strip()
        current_model = self._model_input.text().strip()
        for key, info in config.PROVIDER_PRESETS.items():
            if key == "custom":
                continue
            if info["label"] == current_label and (info["base_url"] != current_url or info["model"] != current_model):
                self._provider_combo.blockSignals(True)
                self._provider_combo.setCurrentText("自定义")
                self._provider_combo.blockSignals(False)
                break

    def _toggle_key_visibility(self):
        if self._key_input.echoMode() == QLineEdit.Password:
            self._key_input.setEchoMode(QLineEdit.Normal)
            self._toggle_btn.setText("🙈")
        else:
            self._key_input.setEchoMode(QLineEdit.Password)
            self._toggle_btn.setText("👁")

    def _test_connection(self):
        self._test_btn.setEnabled(False)
        self._test_btn.setText("测试中...")
        self._status_label.setText("正在测试连接...")
        self._status_label.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT};")
        self._status_label.setVisible(True)
        QApplication.processEvents()

        api_key = self._key_input.text().strip()
        base_url = self._url_input.text().strip()
        model = self._model_input.text().strip()

        from core.ai_chat import test_connection
        ok, msg = test_connection(api_key, base_url, model)

        if ok:
            self._status_label.setStyleSheet(f"font-size: 12px; color: {SUCCESS};")
            self._status_label.setText(f"✓ {msg}")
        else:
            self._status_label.setStyleSheet(f"font-size: 12px; color: {DANGER};")
            self._status_label.setText(f"✗ {msg}")

        self._status_label.setVisible(True)
        self._test_btn.setEnabled(True)
        self._test_btn.setText("测试连接")

    def save(self):
        api_key = self._key_input.text().strip()
        base_url = self._url_input.text().strip() or "https://api.deepseek.com/v1"
        model = self._model_input.text().strip() or "deepseek-chat"

        config.save_settings(api_key, base_url, model)
        from core.ai_chat import reset_client
        reset_client()


# ============================================================
# 岗位新增/编辑弹窗
# ============================================================

class PositionDialog(QDialog):
    def __init__(self, position_data: dict = None, parent=None):
        super().__init__(parent)
        self._pos_id = position_data.get("id") if position_data else None
        is_edit = self._pos_id is not None
        self.setWindowTitle("编辑岗位" if is_edit else "新增岗位")
        self.setMinimumWidth(500)
        self.setStyleSheet(f"background: {CARD_BG};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("编辑岗位信息" if is_edit else "新增岗位")
        title.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {TEXT};")
        layout.addWidget(title)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignRight)

        line_style = f"""
            QLineEdit {{
                border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 12px;
                font-size: 13px; background: #fff;
            }}
            QLineEdit:focus {{ border-color: {PRIMARY}; }}
        """

        self._client_input = QLineEdit()
        self._client_input.setPlaceholderText("例如：腾讯科技")
        self._client_input.setStyleSheet(line_style)
        if position_data:
            self._client_input.setText(position_data.get("client_name", ""))
        form.addRow(QLabel("客户名称"), self._client_input)

        self._title_input = QLineEdit()
        self._title_input.setPlaceholderText("例如：高级后端开发工程师")
        self._title_input.setStyleSheet(line_style)
        if position_data:
            self._title_input.setText(position_data.get("position_title", ""))
        form.addRow(QLabel("岗位名称"), self._title_input)

        self._jd_input = QPlainTextEdit()
        self._jd_input.setPlaceholderText("粘贴岗位 JD 文本...")
        self._jd_input.setMinimumHeight(200)
        self._jd_input.setStyleSheet(f"""
            QPlainTextEdit {{
                border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 12px;
                font-size: 13px; background: #fff;
            }}
            QPlainTextEdit:focus {{ border-color: {PRIMARY}; }}
        """)
        if position_data:
            self._jd_input.setPlainText(position_data.get("jd_text", ""))
        form.addRow(QLabel("岗位 JD"), self._jd_input)

        self._target_spin = QSpinBox()
        self._target_spin.setRange(1, 100)
        self._target_spin.setValue(position_data.get("daily_target", 20) if position_data else 20)
        self._target_spin.setSuffix(" 人/天")
        self._target_spin.setStyleSheet(f"""
            QSpinBox {{
                border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 12px;
                font-size: 13px; background: #fff;
            }}
            QSpinBox:focus {{ border-color: {PRIMARY}; }}
        """)
        form.addRow(QLabel("每日目标"), self._target_spin)

        self._active_check = QCheckBox("今日活跃")
        self._active_check.setChecked(position_data.get("is_active", 1) == 1 if position_data else True)
        self._active_check.setStyleSheet(f"font-size: 13px; color: {TEXT_SEC};")
        form.addRow(QLabel(""), self._active_check)

        for i in range(form.rowCount()):
            label = form.itemAt(i, QFormLayout.LabelRole)
            if label and label.widget():
                label.widget().setStyleSheet(f"font-size: 13px; color: {TEXT_SEC};")

        layout.addLayout(form)
        layout.addSpacing(8)

        btn_layout = QHBoxLayout()
        cancel_btn = QPushButton("取消")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setStyleSheet(f"""
            QPushButton {{
                border: 1px solid {BORDER}; border-radius: 6px; padding: 10px 20px;
                font-size: 13px; background: #fff; color: {TEXT};
            }}
            QPushButton:hover {{ border-color: {PRIMARY}; color: {PRIMARY}; }}
        """)
        save_btn = QPushButton("保存")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setStyleSheet(f"""
            QPushButton {{
                background: {PRIMARY}; color: #fff; border: none;
                border-radius: 6px; padding: 10px 24px; font-size: 14px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {PRIMARY_HOVER}; }}
        """)
        btn_layout.addStretch()
        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(save_btn)
        layout.addLayout(btn_layout)

        save_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)

    def save(self):
        client_name = self._client_input.text().strip()
        position_title = self._title_input.text().strip()
        jd_text = self._jd_input.toPlainText().strip()
        daily_target = self._target_spin.value()
        is_active = 1 if self._active_check.isChecked() else 0

        if self._pos_id:
            update_position(self._pos_id, client_name=client_name, position_title=position_title,
                           jd_text=jd_text, daily_target=daily_target, is_active=is_active)
        else:
            add_position(client_name, position_title, jd_text, daily_target)
            # 新增后设置活跃状态
            from core.positions import get_all_positions
            positions = get_all_positions()
            if positions:
                latest = positions[0]
                if not is_active:
                    update_position(latest["id"], is_active=0)


# ============================================================
# 岗位详情弹窗
# ============================================================

class PositionDetailDialog(QDialog):
    def __init__(self, data: dict, parent=None):
        super().__init__(parent)
        self._pos_id = data.get("id", "")
        self.setWindowTitle("岗位详情")
        self.setMinimumWidth(500)
        self.setMaximumWidth(600)
        self.setStyleSheet(f"background: {CARD_BG};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        # 头部
        header = QHBoxLayout()
        avatar = QLabel(data.get("client_name", "?")[0])
        avatar.setFixedSize(48, 48)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setStyleSheet(f"background: {PRIMARY}; color: #fff; border-radius: 24px; font-size: 18px; font-weight: 700;")

        client_lbl = QLabel(data.get("client_name", ""))
        client_lbl.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {TEXT};")
        pos_lbl = QLabel(data.get("position_title", ""))
        pos_lbl.setStyleSheet(f"font-size: 13px; color: {TEXT_SEC};")

        v = QVBoxLayout()
        v.addWidget(client_lbl)
        v.addWidget(pos_lbl)
        header.addWidget(avatar)
        header.addLayout(v)
        header.addStretch()
        layout.addLayout(header)

        layout.addWidget(self._sep())

        # 寻访设置
        layout.addWidget(self._section_label("寻访设置"))
        stats = get_position_today_stats(self._pos_id)
        settings_grid = QGridLayout()
        settings_grid.setSpacing(8)
        settings_grid.addWidget(self._info_card("每日目标", f"{data.get('daily_target', 20)} 人"), 0, 0)
        settings_grid.addWidget(self._info_card("今日已联系", f"{stats['total']} 人"), 0, 1)
        settings_grid.addWidget(self._info_card("今日剩余", f"{stats['remaining']} 人"), 1, 0)
        active_text = "活跃中" if data.get("is_active", 1) else "已暂停"
        settings_grid.addWidget(self._info_card("状态", active_text), 1, 1)
        layout.addLayout(settings_grid)

        layout.addWidget(self._sep())

        # JD 内容
        jd_text = data.get("jd_text", "")
        if jd_text.strip():
            layout.addWidget(self._section_label("岗位 JD"))
            jd_label = QLabel(jd_text)
            jd_label.setWordWrap(True)
            jd_label.setStyleSheet(f"font-size: 13px; color: {TEXT}; line-height: 1.8; padding: 12px; background: #fafafa; border-radius: 6px;")
            jd_scroll = QScrollArea()
            jd_scroll.setWidgetResizable(True)
            jd_scroll.setStyleSheet("border: none;")
            jd_scroll.setWidget(jd_label)
            jd_scroll.setMinimumHeight(200)
            layout.addWidget(jd_scroll, 1)

        layout.addStretch()

        close_btn = QPushButton("关闭")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 0;
                font-size: 13px; background: #fff; color: {TEXT};
            }}
            QPushButton:hover {{ border-color: {PRIMARY}; color: {PRIMARY}; }}
        """)
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)

    @staticmethod
    def _sep() -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.HLine)
        f.setStyleSheet(f"color: {BORDER};")
        return f

    @staticmethod
    def _section_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"font-size: 11px; color: {TEXT_HINT}; font-weight: 600; letter-spacing: 0.5px;")
        return lbl

    @staticmethod
    def _info_card(lab: str, val: str) -> QFrame:
        f = QFrame()
        f.setStyleSheet("QFrame { background: #fafafa; border-radius: 6px; }")
        l = QVBoxLayout(f)
        l.setContentsMargins(10, 8, 10, 8)
        l.setSpacing(2)
        lb = QLabel(lab)
        lb.setStyleSheet(f"font-size: 11px; color: {TEXT_HINT};")
        vl = QLabel(val)
        vl.setStyleSheet(f"font-size: 14px; color: {TEXT}; font-weight: 500;")
        l.addWidget(lb)
        l.addWidget(vl)
        return f


# ============================================================
# 候选人详情弹窗
# ============================================================

class ContactDialog(QDialog):
    def __init__(self, data: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("候选人详情")
        self.setMinimumWidth(480)
        self.setMaximumWidth(560)
        self.setStyleSheet(f"background: {CARD_BG};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        # 头部：头像 + 名称
        header = QHBoxLayout()
        avatar = QLabel(data.get("name", "?")[0])
        avatar.setFixedSize(52, 52)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setStyleSheet(f"background: {PRIMARY}; color: #fff; border-radius: 26px; font-size: 20px; font-weight: 700;")

        name_lbl = QLabel(data.get("name", ""))
        name_lbl.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {TEXT};")
        title_lbl = QLabel(f"{data.get('title', '未知职位')}  ·  {data.get('company', '未知公司')}")
        title_lbl.setStyleSheet(f"font-size: 13px; color: {TEXT_SEC};")

        meta = QLabel(f"🕐 {data.get('contact_time', '')}    📌 {data.get('status', '已打招呼')}")
        meta.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT}; margin-top: 4px;")

        v = QVBoxLayout()
        v.addWidget(name_lbl)
        v.addWidget(title_lbl)
        v.addWidget(meta)

        header.addWidget(avatar)
        header.addLayout(v)
        header.addStretch()
        layout.addLayout(header)

        layout.addWidget(self._sep())

        # 基本信息网格
        layout.addWidget(self._section_label("基本信息"))
        grid = QGridLayout()
        grid.setSpacing(8)
        items = [
            ("工作经验", data.get("experience", "未知")),
            ("学历", data.get("education", "未知")),
            ("期望薪资", data.get("salary_expect", "未填写")),
            ("联系状态", data.get("status", "已打招呼")),
        ]
        for idx, (lab, val) in enumerate(items):
            card = self._info_card(lab, val)
            grid.addWidget(card, idx // 2, idx % 2)
        layout.addLayout(grid)

        # 技能标签
        skills = data.get("skills", "")
        if skills.strip():
            layout.addWidget(self._section_label("技能标签"))
            tags = QWidget()
            tl = QHBoxLayout(tags)
            tl.setContentsMargins(0, 0, 0, 0)
            tl.setSpacing(6)
            for s in skills.replace("，", ",").replace("、", ",").split(","):
                s = s.strip()
                if not s:
                    continue
                tag = QLabel(s)
                tag.setStyleSheet(f"font-size: 12px; padding: 4px 10px; background: {PRIMARY_LIGHT}; color: {PRIMARY}; border-radius: 4px; font-weight: 500;")
                tl.addWidget(tag)
            tl.addStretch()
            layout.addWidget(tags)

        # BOSS 链接
        boss_url = data.get("boss_url", "")
        if boss_url.strip():
            link = QLabel(f'🔗 <a href="{boss_url}" style="color:{PRIMARY};">在 BOSS 直聘中查看</a>')
            link.setOpenExternalLinks(True)
            link.setStyleSheet("font-size: 13px;")
            layout.addWidget(link)

        # AI 备注
        notes = data.get("notes", "")
        if notes.strip():
            layout.addWidget(self._section_label("AI 备注"))
            note = QLabel(notes)
            note.setWordWrap(True)
            note.setStyleSheet(f"font-size: 13px; color: #8c6d00; background: #fffbe6; border: 1px solid #ffe58f; border-radius: 6px; padding: 10px; line-height: 1.6;")
            layout.addWidget(note)

        layout.addStretch()

        # 关闭按钮
        close_btn = QPushButton("关闭")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 0;
                font-size: 13px; background: #fff; color: {TEXT};
            }}
            QPushButton:hover {{ border-color: {PRIMARY}; color: {PRIMARY}; }}
        """)
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)

    @staticmethod
    def _sep() -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.HLine)
        f.setStyleSheet(f"color: {BORDER};")
        return f

    @staticmethod
    def _section_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"font-size: 11px; color: {TEXT_HINT}; font-weight: 600; letter-spacing: 0.5px;")
        return lbl

    @staticmethod
    def _info_card(lab: str, val: str) -> QFrame:
        f = QFrame()
        f.setStyleSheet("QFrame { background: #fafafa; border-radius: 6px; }")
        l = QVBoxLayout(f)
        l.setContentsMargins(10, 8, 10, 8)
        l.setSpacing(2)
        lb = QLabel(lab)
        lb.setStyleSheet(f"font-size: 11px; color: {TEXT_HINT};")
        vl = QLabel(val)
        vl.setStyleSheet(f"font-size: 14px; color: {TEXT}; font-weight: 500;")
        l.addWidget(lb)
        l.addWidget(vl)
        return f
