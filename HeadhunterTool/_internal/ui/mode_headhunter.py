"""候选人管理系统 — 简历导入 + AI识别 + 人才库（性能优化版）"""

import os
from datetime import datetime

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QLineEdit, QSplitter, QDialog,
    QPlainTextEdit, QFileDialog, QMessageBox, QComboBox, QProgressBar,
)
from PySide6.QtCore import Qt, Signal, QThread, QTimer
from PySide6.QtGui import QFont

from core.resume_db import (
    add_raw_resume, get_raw_resumes, get_raw_resume, delete_raw_resume,
    update_raw_resume, get_raw_resume_count,
    add_talent, get_talent_list, get_talent, delete_talent,
    get_talent_count, get_talent_stats,
)
from core.resume_parser import parse_resume_with_ai
from core.ai_chat import test_connection, reset_client
from ui.main_window import SettingsDialog
import config

PRIMARY = "#1677ff"
PRIMARY_HOVER = "#4096ff"
PRIMARY_LIGHT = "#e6f4ff"
SUCCESS = "#00b96b"
DANGER = "#ff4d4f"
WARNING = "#faad14"
BG = "#f5f6f8"
CARD_BG = "#ffffff"
BORDER = "#e0e0e0"
TEXT = "#1a1a1a"
TEXT_SEC = "#666666"
TEXT_HINT = "#999999"

RESUME_EXTENSIONS = frozenset({'.pdf', '.docx', '.doc', '.txt', '.md'})

CARD_STYLE = f"background: {CARD_BG}; border: 1px solid #f0f0f0; border-radius: 8px;"
CARD_STYLE_HOVER = f"background: {PRIMARY_LIGHT}; border-color: {PRIMARY};"


def _read_file_text(path: str, ext: str) -> str:
    """读取文件文本（纯函数，可在后台线程调用）"""
    try:
        if ext in ('.txt', '.md'):
            with open(path, 'r', encoding='utf-8', errors='ignore') as fh:
                return fh.read()
        elif ext == '.docx':
            try:
                from docx import Document
                return "\n".join(p.text for p in Document(path).paragraphs)
            except ImportError:
                return f"[需要 python-docx]\n文件: {path}"
        elif ext == '.pdf':
            try:
                import pdfplumber
                with pdfplumber.open(path) as pdf:
                    parts = []
                    for page in pdf.pages:
                        t = page.extract_text()
                        if t:
                            parts.append(t)
                    return "\n".join(parts) if parts else "[PDF 无法提取文字]"
            except ImportError:
                return f"[无法读取 PDF，缺少 pdfplumber]\n文件: {path}"
            except Exception as e:
                return f"[PDF 读取失败: {e}]\n文件: {path}"
    except Exception as e:
        return f"[读取失败: {e}]"
    return ""


class ResumeFileRow(QFrame):
    selected = Signal(str)
    deleted = Signal(str)

    def __init__(self, data: dict):
        super().__init__()
        self._id = data.get("id", "")
        self.setObjectName("resumeRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(44)
        self._status = data.get("status", "pending")

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 6, 4)
        row.setSpacing(8)

        icon = QLabel("📑" if data.get("file_type") == "pdf" else "📄")
        icon.setStyleSheet("font-size: 14px;")
        row.addWidget(icon)

        self._name = QLabel(data.get("file_name", ""))
        self._name.setStyleSheet(f"font-size: 12px; color: {TEXT};")
        self._name.setFixedWidth(150)
        row.addWidget(self._name)

        ftype = QLabel(data.get("file_type", ""))
        ftype.setStyleSheet(f"font-size: 10px; color: {TEXT_HINT}; padding: 1px 5px; background: #f5f5f5; border-radius: 2px;")
        row.addWidget(ftype)

        self._status_label = QLabel()
        self._update_status_label()
        row.addWidget(self._status_label)

        row.addStretch()

        view_btn = QPushButton("查看")
        view_btn.setFixedSize(36, 22)
        view_btn.setCursor(Qt.PointingHandCursor)
        view_btn.setStyleSheet(self._btn_style(TEXT_HINT))
        view_btn.clicked.connect(lambda: self.selected.emit(self._id))
        row.addWidget(view_btn)

        del_btn = QPushButton("删")
        del_btn.setFixedSize(28, 22)
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.setStyleSheet(self._btn_style(TEXT_HINT, DANGER))
        del_btn.clicked.connect(lambda: self.deleted.emit(self._id))
        row.addWidget(del_btn)

        self.setStyleSheet(f"QFrame#resumeRow {{ {CARD_STYLE} }} QFrame#resumeRow:hover {{ {CARD_STYLE_HOVER} }}")

    def _update_status_label(self):
        if self._status == "parsed":
            self._status_label.setText("已识别")
            self._status_label.setStyleSheet(f"font-size: 10px; color: {SUCCESS}; font-weight: 500;")
        elif self._status == "non_resume":
            self._status_label.setText("非简历")
            self._status_label.setStyleSheet(f"font-size: 10px; color: {DANGER}; font-weight: 500; padding: 1px 4px; background: #fff0f0; border-radius: 2px;")
        else:
            self._status_label.setText("待识别")
            self._status_label.setStyleSheet(f"font-size: 10px; color: {WARNING}; font-weight: 500;")

    def set_status(self, status: str):
        self._status = status
        self._update_status_label()

    def set_selected(self, sel):
        if sel:
            self._name.setStyleSheet(f"font-size: 12px; color: {PRIMARY}; font-weight: 600;")
        else:
            self._name.setStyleSheet(f"font-size: 12px; color: {TEXT};")

    @staticmethod
    def _btn_style(color, hover_color=PRIMARY):
        return f"QPushButton {{ border:1px solid {BORDER}; border-radius:3px; font-size:10px; color:{color}; background:#fff; }} QPushButton:hover {{ color:{hover_color}; border-color:{hover_color}; }}"


class TalentRow(QFrame):
    def __init__(self, data: dict):
        super().__init__()
        self._id = data.get("id", "")
        self.setObjectName("talentRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(44)

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 10, 4)
        row.setSpacing(6)

        avatar = QLabel(data.get("name", "?")[0])
        avatar.setFixedSize(28, 28)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setStyleSheet(f"background: {PRIMARY}; color: #fff; border-radius: 14px; font-size: 12px; font-weight: 700;")
        row.addWidget(avatar)

        name = QLabel(data.get("name", "?")[:6])
        name.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {TEXT};")
        name.setFixedWidth(55)
        row.addWidget(name)

        tech = data.get("tech_direction", "")
        if tech:
            tc = QLabel(tech)
            tc.setStyleSheet(f"font-size: 10px; color: {PRIMARY}; padding: 1px 5px; background: {PRIMARY_LIGHT}; border-radius: 2px;")
            row.addWidget(tc)

        company = data.get("current_company", "")[:8]
        cl = QLabel(company or "-")
        cl.setStyleSheet(f"font-size: 11px; color: {TEXT_SEC};")
        cl.setFixedWidth(65)
        row.addWidget(cl)

        bg = data.get("company_bg", "")
        if bg and bg != "其他公司":
            bg_label = QLabel(bg.replace("大厂", ""))
            bg_label.setStyleSheet(f"font-size: 10px; color: {SUCCESS}; padding: 1px 4px; background: #e6fff0; border-radius: 2px;")
            row.addWidget(bg_label)

        hopping = data.get("job_hopping", "")
        if "频繁" in hopping:
            hw = QLabel("⚠")
            hw.setStyleSheet(f"font-size: 10px; color: {DANGER};")
            row.addWidget(hw)

        row.addStretch()

        score = data.get("ai_score", 0)
        score_label = QLabel(str(score))
        score_label.setStyleSheet(f"font-size: 11px; color: {PRIMARY}; font-weight: 600;")
        row.addWidget(score_label)

        self.setStyleSheet(f"QFrame#talentRow {{ {CARD_STYLE} }} QFrame#talentRow:hover {{ {CARD_STYLE_HOVER} }}")


class ParseWorker(QThread):
    finished = Signal(str, object)
    error = Signal(str, str)

    def __init__(self, resume_id: str, raw_text: str):
        super().__init__()
        self._rid = resume_id
        self._text = raw_text

    def run(self):
        data, err = parse_resume_with_ai(self._text)
        if data:
            self.finished.emit(self._rid, data)
        else:
            self.error.emit(self._rid, err)


class ImportWorker(QThread):
    """后台线程：扫描文件夹 + 读取文件 + 批量写入DB"""
    progress = Signal(int, str)
    done = Signal(int, int)

    def __init__(self, paths: list):
        super().__init__()
        self._paths = paths

    def run(self):
        count = 0
        skipped = 0
        all_files = []
        for p in self._paths:
            if os.path.isdir(p):
                for root, dirs, files in os.walk(p):
                    for f in files:
                        ext = os.path.splitext(f)[1].lower()
                        if ext in RESUME_EXTENSIONS:
                            all_files.append((os.path.join(root, f), f, ext, os.path.getsize(os.path.join(root, f))))
                        else:
                            skipped += 1
            elif os.path.isfile(p):
                f = os.path.basename(p)
                ext = os.path.splitext(f)[1].lower()
                if ext in RESUME_EXTENSIONS:
                    all_files.append((p, f, ext, os.path.getsize(p)))
                else:
                    skipped += 1

        total = len(all_files)
        for i, (full_path, fname, ext, size) in enumerate(all_files):
            self.progress.emit(i + 1, f"读取中 ({i+1}/{total}): {fname}")
            raw_text = _read_file_text(full_path, ext)
            add_raw_resume(full_path, fname, ext, size, raw_text[:20000])
            count += 1

        self.done.emit(count, skipped)


class BatchParseWorker(QThread):
    """后台线程：批量解析所有待处理简历"""
    progress = Signal(int, int, str)  # done, total, message
    one_done = Signal(str, str, bool)  # resume_id, name/err, is_resume
    finished_batch = Signal(int, int, int)  # parsed, non_resume, errors

    def __init__(self, pending_resumes: list):
        super().__init__()
        self._resumes = pending_resumes  # list of (id, raw_text)

    def run(self):
        parsed = 0
        non_resume = 0
        errors = 0
        total = len(self._resumes)
        for i, (rid, raw_text) in enumerate(self._resumes):
            if not raw_text or len(raw_text.strip()) < 20:
                update_raw_resume(rid, status="non_resume")
                self.one_done.emit(rid, "内容太短", False)
                non_resume += 1
                self.progress.emit(i + 1, total, f"跳过 ({i+1}/{total})")
                continue

            self.progress.emit(i + 1, total, f"AI解析中 ({i+1}/{total})...")
            data, err = parse_resume_with_ai(raw_text[:4000])

            if data and data.get("name") and data.get("name") != "未知":
                data["resume_file_id"] = rid
                data["raw_text"] = raw_text[:5000]
                add_talent(data)
                update_raw_resume(rid, status="parsed")
                self.one_done.emit(rid, data.get("name", ""), True)
                parsed += 1
            elif err and ("格式" in err or "太短" in err):
                update_raw_resume(rid, status="non_resume")
                self.one_done.emit(rid, "非简历", False)
                non_resume += 1
            else:
                # 解析失败但可能是简历，保持 pending
                errors += 1
                self.one_done.emit(rid, err or "解析失败", False)

        self.finished_batch.emit(parsed, non_resume, errors)


class HeadhunterPanel(QWidget):
    """候选人管理系统 — 性能优化版"""

    def __init__(self):
        super().__init__()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._selected_resume_id = None
        self._parse_result = None
        self._worker = None
        self._import_worker = None
        self._batch_worker = None
        self._row_widgets = {}
        self._build_ui()
        self._refresh_raw()
        self._refresh_talent()

    def _build_ui(self):
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)
        splitter.setStyleSheet(f"QSplitter::handle {{ background: {BORDER}; }}")
        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_right_panel())
        splitter.setSizes([600, 500])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        self._layout.addWidget(splitter)

    # ==================== 左侧面板 ====================

    def _build_left_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QWidget()
        toolbar.setFixedHeight(44)
        toolbar.setStyleSheet(f"background: {BG}; border-bottom: 1px solid {BORDER};")
        tl = QHBoxLayout(toolbar)
        tl.setContentsMargins(12, 6, 12, 6)
        tl.setSpacing(6)

        title = QLabel("候选人管理系统")
        title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {TEXT};")
        tl.addWidget(title)

        for text, cb, style_type in [
            ("📁 导入文件夹", self._import_folder, "primary"),
            ("📄 导入文件", self._import_files, "normal"),
            ("⚡ 一键解析全部", self._batch_parse_all, "action"),
        ]:
            btn = QPushButton(text)
            btn.setCursor(Qt.PointingHandCursor)
            if style_type == "primary":
                btn.setStyleSheet(f"QPushButton {{ border:1px solid {PRIMARY}; border-radius:6px; padding:5px 12px; font-size:11px; color:{PRIMARY}; background:#fff; font-weight:500; }} QPushButton:hover {{ background:{PRIMARY_LIGHT}; }}")
            elif style_type == "action":
                btn.setStyleSheet(f"QPushButton {{ border:none; border-radius:6px; padding:5px 14px; font-size:11px; color:#fff; background:{SUCCESS}; font-weight:600; }} QPushButton:hover {{ background:#00a85a; }} QPushButton:disabled {{ background:#d9d9d9; }}")
                self._batch_btn = btn
            else:
                btn.setStyleSheet(f"QPushButton {{ border:1px solid {BORDER}; border-radius:6px; padding:5px 10px; font-size:11px; color:{TEXT}; background:#fff; }} QPushButton:hover {{ border-color:{PRIMARY}; color:{PRIMARY}; }}")
            btn.clicked.connect(cb)
            tl.addWidget(btn)

        # API 设置按钮
        api_btn = QPushButton("⚙ API设置")
        api_btn.setCursor(Qt.PointingHandCursor)
        api_btn.setStyleSheet(f"QPushButton {{ border:1px solid {BORDER}; border-radius:6px; padding:5px 10px; font-size:11px; color:{TEXT_HINT}; background:#fff; }} QPushButton:hover {{ border-color:{PRIMARY}; color:{PRIMARY}; }}")
        api_btn.clicked.connect(self._open_api_settings)
        tl.addWidget(api_btn)

        tl.addStretch()

        self._stat_label = QLabel("")
        self._stat_label.setStyleSheet(f"font-size: 11px; color: {TEXT_HINT};")
        tl.addWidget(self._stat_label)
        layout.addWidget(toolbar)

        v_split = QSplitter(Qt.Vertical)
        v_split.setHandleWidth(1)
        v_split.setStyleSheet(f"QSplitter::handle {{ background: {BORDER}; }}")
        v_split.addWidget(self._build_raw_list())
        v_split.addWidget(self._build_talent_list())
        v_split.setSizes([300, 350])
        layout.addWidget(v_split, 1)
        return panel

    def _build_raw_list(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setFixedHeight(28)
        header.setStyleSheet(f"background: {BG};")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(12, 2, 12, 2)
        hlbl = QLabel("📋 未识别简历库")
        hlbl.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {TEXT};")
        self._raw_count_label = QLabel("")
        self._raw_count_label.setStyleSheet(f"font-size: 11px; color: {TEXT_HINT};")
        hl.addWidget(hlbl)
        hl.addWidget(self._raw_count_label)
        hl.addStretch()

        # 批量进度
        self._batch_progress = QLabel("")
        self._batch_progress.setStyleSheet(f"font-size: 11px; color: {PRIMARY};")
        hl.addWidget(self._batch_progress)
        layout.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: none;")
        self._raw_widget = QWidget()
        self._raw_widget.setStyleSheet("background: transparent;")
        self._raw_layout = QVBoxLayout(self._raw_widget)
        self._raw_layout.setContentsMargins(8, 4, 8, 4)
        self._raw_layout.setSpacing(3)
        scroll.setWidget(self._raw_widget)
        layout.addWidget(scroll, 1)
        return panel

    def _build_talent_list(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header row 1: title + search
        header = QWidget()
        header.setFixedHeight(28)
        header.setStyleSheet(f"background: {BG};")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(12, 2, 12, 2)
        hl.setSpacing(6)
        hlbl = QLabel("🏆 人才库")
        hlbl.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {TEXT};")
        self._talent_count_label = QLabel("")
        self._talent_count_label.setStyleSheet(f"font-size: 11px; color: {TEXT_HINT};")
        hl.addWidget(hlbl)
        hl.addWidget(self._talent_count_label)
        hl.addStretch()

        self._talent_search = QLineEdit()
        self._talent_search.setFixedWidth(110)
        self._talent_search.setPlaceholderText("搜索...")
        self._talent_search.setStyleSheet(f"font-size: 10px; border:1px solid {BORDER}; border-radius:4px; padding:1px 6px;")
        self._talent_search.textChanged.connect(self._refresh_talent)
        hl.addWidget(self._talent_search)
        layout.addWidget(header)

        # Filter row 2: 技术方向 | 工作年限 | 工作背景 | 跳槽频率
        filter_bar = QWidget()
        filter_bar.setFixedHeight(28)
        filter_bar.setStyleSheet(f"background: {BG};")
        fl = QHBoxLayout(filter_bar)
        fl.setContentsMargins(12, 0, 12, 2)
        fl.setSpacing(4)

        filter_style = f"font-size: 10px; border:1px solid {BORDER}; border-radius:4px; padding:1px 4px;"

        self._tech_filter = QComboBox()
        self._tech_filter.setStyleSheet(filter_style)
        self._tech_filter.addItem("全部方向", "")
        for d in ["后端", "前端", "算法/AI", "测试", "数据", "运维/DevOps", "移动端", "嵌入式", "产品", "设计"]:
            self._tech_filter.addItem(d, d)
        self._tech_filter.currentIndexChanged.connect(self._refresh_talent)
        fl.addWidget(self._tech_filter)

        self._duration_filter = QComboBox()
        self._duration_filter.setStyleSheet(filter_style)
        self._duration_filter.addItem("全部年限", "")
        for d in ["1-3年", "3-5年", "5-10年", "10年以上"]:
            self._duration_filter.addItem(d, d)
        self._duration_filter.currentIndexChanged.connect(self._refresh_talent)
        fl.addWidget(self._duration_filter)

        self._bg_filter = QComboBox()
        self._bg_filter.setStyleSheet(filter_style)
        self._bg_filter.addItem("全部背景", "")
        for d in ["软件大厂", "硬件大厂", "其他公司"]:
            self._bg_filter.addItem(d, d)
        self._bg_filter.currentIndexChanged.connect(self._refresh_talent)
        fl.addWidget(self._bg_filter)

        self._hopping_filter = QComboBox()
        self._hopping_filter.setStyleSheet(filter_style)
        self._hopping_filter.addItem("全部频率", "")
        for d in ["正常", "频繁"]:
            self._hopping_filter.addItem(d, d)
        self._hopping_filter.currentIndexChanged.connect(self._refresh_talent)
        fl.addWidget(self._hopping_filter)

        fl.addStretch()
        layout.addWidget(filter_bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: none;")
        self._talent_widget = QWidget()
        self._talent_widget.setStyleSheet("background: transparent;")
        self._talent_layout = QVBoxLayout(self._talent_widget)
        self._talent_layout.setContentsMargins(8, 4, 8, 4)
        self._talent_layout.setSpacing(3)
        scroll.setWidget(self._talent_widget)
        layout.addWidget(scroll, 1)
        return panel

    # ==================== 右侧面板 ====================

    def _build_right_panel(self):
        panel = QWidget()
        panel.setStyleSheet(f"background: {CARD_BG};")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setFixedHeight(40)
        header.setStyleSheet(f"background: {BG}; border-bottom: 1px solid {BORDER};")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 6, 16, 6)
        hlbl = QLabel("🤖 AI 简历识别")
        hlbl.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {TEXT};")
        hl.addWidget(hlbl)
        hl.addStretch()
        layout.addWidget(header)

        self._selected_file_label = QLabel("← 请从左侧简历库选择文件")
        self._selected_file_label.setWordWrap(True)
        self._selected_file_label.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT}; padding: 10px 16px; background: #fafafa;")
        layout.addWidget(self._selected_file_label)

        preview_label = QLabel("简历预览")
        preview_label.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {TEXT_SEC}; padding: 6px 16px 0;")
        layout.addWidget(preview_label)

        self._preview_text = QPlainTextEdit()
        self._preview_text.setReadOnly(True)
        self._preview_text.setPlaceholderText("选择简历文件后，内容将显示在这里...")
        self._preview_text.setStyleSheet(f"QPlainTextEdit {{ border:1px solid {BORDER}; border-radius:6px; padding:8px 12px; font-size:12px; background:#fafafa; margin:6px 12px; }}")
        self._preview_text.setMaximumHeight(180)
        layout.addWidget(self._preview_text)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(16, 6, 16, 6)
        self._parse_btn = QPushButton("🔍 一键AI识别")
        self._parse_btn.setCursor(Qt.PointingHandCursor)
        self._parse_btn.setEnabled(False)
        self._parse_btn.setStyleSheet(f"QPushButton {{ background:{PRIMARY}; color:#fff; border:none; border-radius:8px; padding:10px 0; font-size:13px; font-weight:600; }} QPushButton:hover {{ background:{PRIMARY_HOVER}; }} QPushButton:disabled {{ background:#d9d9d9; }}")
        self._parse_btn.clicked.connect(self._do_parse)
        btn_row.addWidget(self._parse_btn, 1)
        layout.addLayout(btn_row)

        self._parse_progress = QProgressBar()
        self._parse_progress.setVisible(False)
        self._parse_progress.setTextVisible(False)
        self._parse_progress.setFixedHeight(3)
        self._parse_progress.setStyleSheet(f"QProgressBar {{ border:none; background:#f0f0f0; }} QProgressBar::chunk {{ background:{PRIMARY}; }}")
        layout.addWidget(self._parse_progress)

        result_header = QLabel("识别结果")
        result_header.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {TEXT_SEC}; padding: 6px 16px 0;")
        layout.addWidget(result_header)

        self._result_widget = QWidget()
        self._result_layout = QVBoxLayout(self._result_widget)
        self._result_layout.setContentsMargins(10, 6, 10, 6)
        self._result_layout.setSpacing(4)
        self._result_placeholder = None
        self._show_result_placeholder()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: none;")
        scroll.setWidget(self._result_widget)
        layout.addWidget(scroll, 1)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(16, 6, 16, 10)
        self._add_talent_btn = QPushButton("✓ 加入人才库")
        self._add_talent_btn.setCursor(Qt.PointingHandCursor)
        self._add_talent_btn.setEnabled(False)
        self._add_talent_btn.setStyleSheet(f"QPushButton {{ background:{SUCCESS}; color:#fff; border:none; border-radius:8px; padding:10px 0; font-size:13px; font-weight:600; }} QPushButton:hover {{ background:#00a85a; }} QPushButton:disabled {{ background:#d9d9d9; }}")
        self._add_talent_btn.clicked.connect(self._add_to_talent)
        action_row.addWidget(self._add_talent_btn, 1)
        layout.addLayout(action_row)

        return panel

    # ==================== 导入（后台线程） ====================

    def _import_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择简历文件夹")
        if not folder:
            return
        self._start_import([folder])

    def _import_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "选择简历文件", "",
            "简历文件 (*.pdf *.docx *.doc *.txt *.md);;所有文件 (*.*)")
        if files:
            self._start_import(files)

    def _open_api_settings(self):
        dlg = SettingsDialog(self)
        if dlg.exec() == QDialog.Accepted:
            dlg.save()

    def _start_import(self, paths):
        self._import_worker = ImportWorker(paths)
        self._import_worker.progress.connect(self._on_import_progress)
        self._import_worker.done.connect(self._on_import_done)
        self._import_worker.start()

    def _on_import_progress(self, current, msg):
        self._stat_label.setText(msg)

    def _on_import_done(self, count, skipped):
        self._import_worker = None
        self._refresh_raw()
        QMessageBox.information(self, "导入完成", f"已导入 {count} 份简历\n跳过 {skipped} 个非简历格式文件")

    # ==================== 批量解析 ====================

    def _batch_parse_all(self):
        resumes = get_raw_resumes()
        pending = [(r["id"], r.get("raw_text", "")) for r in resumes if r.get("status") == "pending"]
        if not pending:
            QMessageBox.information(self, "提示", "没有待处理的简历")
            return

        self._batch_btn.setEnabled(False)
        self._batch_btn.setText("解析中...")
        self._batch_progress.setText(f"0/{len(pending)}")

        self._batch_worker = BatchParseWorker(pending)
        self._batch_worker.progress.connect(self._on_batch_progress)
        self._batch_worker.one_done.connect(self._on_batch_one_done)
        self._batch_worker.finished_batch.connect(self._on_batch_done)
        self._batch_worker.start()

    def _on_batch_progress(self, done, total, msg):
        self._batch_progress.setText(f"{done}/{total}")
        self._stat_label.setText(msg)

    def _on_batch_one_done(self, rid, display, is_resume):
        if rid in self._row_widgets:
            row = self._row_widgets[rid]
            row.set_status("parsed" if is_resume else "non_resume")
        self._update_stats()

    def _on_batch_done(self, parsed, non_resume, errors):
        self._batch_worker = None
        self._batch_btn.setEnabled(True)
        self._batch_btn.setText("⚡ 一键解析全部")
        self._batch_progress.setText("")
        self._refresh_talent()
        self._update_stats()
        QMessageBox.information(self, "批量解析完成",
            f"✅ 已录入人才库: {parsed} 人\n❌ 非简历标记: {non_resume} 份\n⚠ 解析失败: {errors} 份")

    # ==================== 刷新（减少全量重建） ====================

    def _refresh_raw(self):
        """全量刷新简历库（仅在导入后调用）"""
        for i in reversed(range(self._raw_layout.count())):
            w = self._raw_layout.itemAt(i).widget()
            if w:
                self._raw_layout.removeWidget(w)
                w.deleteLater()
        self._row_widgets.clear()

        resumes = get_raw_resumes()
        if not resumes:
            empty = QLabel("暂无简历，点击「导入文件夹」添加")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT}; padding: 30px;")
            self._raw_layout.addWidget(empty)
            self._parse_btn.setEnabled(False)
            self._selected_resume_id = None
        else:
            for r in resumes:
                row = ResumeFileRow(r)
                row.selected.connect(self._on_resume_selected)
                row.deleted.connect(self._on_resume_deleted)
                self._raw_layout.addWidget(row)
                self._row_widgets[r["id"]] = row

        self._raw_count_label.setText(f"({len(resumes)})")
        self._update_stats()

    def _refresh_talent(self):
        for i in reversed(range(self._talent_layout.count())):
            w = self._talent_layout.itemAt(i).widget()
            if w:
                self._talent_layout.removeWidget(w)
                w.deleteLater()

        search = self._talent_search.text().strip() if self._talent_search else ""
        tech = self._tech_filter.currentData() or "" if self._tech_filter else ""
        dur = self._duration_filter.currentData() or "" if self._duration_filter else ""
        bg = self._bg_filter.currentData() or "" if self._bg_filter else ""
        hop = self._hopping_filter.currentData() or "" if self._hopping_filter else ""
        talents = get_talent_list(search=search, tech_filter=tech,
                                  duration_filter=dur, bg_filter=bg,
                                  hopping_filter=hop)

        if not talents:
            empty = QLabel("人才库为空，请先识别简历")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT}; padding: 30px;")
            self._talent_layout.addWidget(empty)
        else:
            for t in talents:
                self._talent_layout.addWidget(TalentRow(t))

        self._talent_count_label.setText(f"({len(talents)})")
        self._update_stats()

    def _update_stats(self):
        raw = get_raw_resume_count()
        talent = get_talent_count()
        self._stat_label.setText(f"未识别: {raw}  |  人才库: {talent}")

    # ==================== 交互逻辑 ====================

    def _on_resume_selected(self, rid):
        self._selected_resume_id = rid
        self._parse_result = None
        self._add_talent_btn.setEnabled(False)
        self._clear_result()

        resume = get_raw_resume(rid)
        if not resume:
            return

        for rid2, row in self._row_widgets.items():
            row.set_selected(rid2 == rid)

        self._selected_file_label.setText(f"📄 {resume['file_name']}  ({resume['file_type']}, {resume['file_size']} bytes)")
        self._selected_file_label.setStyleSheet(f"font-size: 12px; color: {TEXT}; padding: 10px 16px; background: {PRIMARY_LIGHT}; font-weight: 500;")
        self._preview_text.setPlainText(resume.get("raw_text", "")[:3000])
        self._parse_btn.setEnabled(True)
        self._parse_btn.setText("🔄 重新识别" if resume.get("status") == "parsed" else "🔍 一键AI识别")

    def _on_resume_deleted(self, rid):
        """精确删除：只移除目标行，不重建全部 —— 解决卡顿核心"""
        delete_raw_resume(rid)

        if rid in self._row_widgets:
            w = self._row_widgets.pop(rid)
            self._raw_layout.removeWidget(w)
            w.deleteLater()

        if self._selected_resume_id == rid:
            self._selected_resume_id = None
            self._parse_btn.setEnabled(False)
            self._selected_file_label.setText("← 请从左侧简历库选择文件")
            self._preview_text.clear()
            self._clear_result()

        count = len(self._row_widgets)
        self._raw_count_label.setText(f"({count})")
        self._update_stats()

        if count == 0:
            empty = QLabel("暂无简历，点击「导入文件夹」添加")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT}; padding: 30px;")
            self._raw_layout.addWidget(empty)

    def _do_parse(self):
        if not self._selected_resume_id:
            return
        resume = get_raw_resume(self._selected_resume_id)
        if not resume:
            return
        raw_text = resume.get("raw_text", "")
        if not raw_text or len(raw_text.strip()) < 20:
            QMessageBox.warning(self, "无法识别", "简历文本内容太少")
            return

        self._parse_btn.setEnabled(False)
        self._parse_btn.setText("识别中...")
        self._parse_progress.setVisible(True)
        self._parse_progress.setRange(0, 0)

        self._worker = ParseWorker(self._selected_resume_id, raw_text)
        self._worker.finished.connect(self._on_parse_done)
        self._worker.error.connect(self._on_parse_error)
        self._worker.start()

    def _on_parse_done(self, rid, data):
        self._parse_progress.setVisible(False)
        self._parse_btn.setText("🔍 一键AI识别")
        self._parse_btn.setEnabled(True)
        self._parse_result = data
        self._add_talent_btn.setEnabled(True)
        update_raw_resume(rid, status="parsed")

        if rid in self._row_widgets:
            self._row_widgets[rid].set_status("parsed")

        self._show_result(data)

    def _on_parse_error(self, rid, err):
        self._parse_progress.setVisible(False)
        self._parse_btn.setText("🔍 一键AI识别")
        self._parse_btn.setEnabled(True)
        QMessageBox.warning(self, "识别失败", f"AI 简历识别出错：\n{err}")

    def _show_result(self, data):
        self._clear_result()

        def add_field(label, value, color=TEXT):
            if not value:
                return
            f = QFrame()
            f.setStyleSheet("QFrame { background: #fafafa; border-radius: 6px; }")
            fl = QHBoxLayout(f)
            fl.setContentsMargins(10, 6, 10, 6)
            lb = QLabel(label)
            lb.setStyleSheet(f"font-size: 10px; color: {TEXT_HINT};")
            lb.setFixedWidth(65)
            vl = QLabel(str(value))
            vl.setWordWrap(True)
            vl.setStyleSheet(f"font-size: 12px; color: {color}; font-weight: 500;")
            fl.addWidget(lb)
            fl.addWidget(vl, 1)
            self._result_layout.addWidget(f)

        add_field("姓名", data.get("name", ""), PRIMARY)
        add_field("手机", data.get("phone", ""))
        add_field("邮箱", data.get("email", ""))
        add_field("当前公司", data.get("current_company", ""))
        add_field("当前职位", data.get("current_title", ""))
        add_field("学历", data.get("education", ""))
        add_field("学校", data.get("school", ""))
        add_field("技术方向", data.get("tech_direction", ""), PRIMARY)
        hopping = data.get("job_hopping", "")
        add_field("跳槽频率", hopping, DANGER if "频繁" in hopping else SUCCESS)
        add_field("工作时长", data.get("work_duration", ""))
        bg = data.get("company_bg", "")
        add_field("工作背景", bg, SUCCESS if "大厂" in bg else TEXT)
        add_field("技能", data.get("skills", "")[:200])
        add_field("AI评分", f"{data.get('ai_score', 0)} 分", PRIMARY)

        summary = data.get("summary", "")
        if summary:
            s = QFrame()
            s.setStyleSheet("QFrame { background: #fffbe6; border: 1px solid #ffe58f; border-radius: 6px; }")
            sl = QVBoxLayout(s)
            sl.setContentsMargins(10, 6, 10, 6)
            st = QLabel("💡 AI评估")
            st.setStyleSheet("font-size: 10px; color: #8c6d00; font-weight: 600;")
            sc = QLabel(summary)
            sc.setWordWrap(True)
            sc.setStyleSheet("font-size: 11px; color: #8c6d00;")
            sl.addWidget(st)
            sl.addWidget(sc)
            self._result_layout.addWidget(s)

    def _show_result_placeholder(self):
        if self._result_placeholder:
            self._result_layout.removeWidget(self._result_placeholder)
            self._result_placeholder.deleteLater()
        self._result_placeholder = QLabel("识别结果将显示在这里")
        self._result_placeholder.setAlignment(Qt.AlignCenter)
        self._result_placeholder.setStyleSheet(f"font-size: 12px; color: {TEXT_HINT}; padding: 30px;")
        self._result_layout.addWidget(self._result_placeholder)

    def _clear_result(self):
        while self._result_layout.count():
            item = self._result_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._show_result_placeholder()

    def _add_to_talent(self):
        if not self._parse_result:
            return
        data = dict(self._parse_result)
        data["resume_file_id"] = self._selected_resume_id or ""
        data["raw_text"] = self._preview_text.toPlainText()[:5000]
        add_talent(data)
        self._add_talent_btn.setEnabled(False)
        self._add_talent_btn.setText("✓ 已加入人才库")
        self._refresh_talent()
        QMessageBox.information(self, "成功",
            f"{data.get('name', '候选人')} 已加入人才库！\n技术方向: {data.get('tech_direction', '')}\n工作背景: {data.get('company_bg', '')}")
