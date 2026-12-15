# -*- coding: utf-8 -*-
"""
便笺贴 —— 伪装成 Windows 11 便签的单机小说阅读器
======================================================

表面是一台普通的便签应用（Sticky Notes），可以正常记笔记；
其中一条便签是"小说便签"，正文滚下去其实是小说全文。
不需要暗号，靠"内容看起来就是一条工作笔记"来隐蔽。

交互模型（对齐 Win11 真便签）：
- 主列表窗口：竖长条，显示便签条目 + 搜索框
- 点某条便签 → 弹出独立小窗口（正方形卡片，可拖动、叠放、单独开关）
- 普通便签窗口可正常记笔记；小说便签窗口正文是小说
"""

import os
import sys
import json

from PySide6.QtCore import Qt, QTimer, QPoint, QSize, QPointF
from PySide6.QtGui import (QFont, QColor, QIcon, QPixmap, QPainter,
                           QPen, QBrush, QTextCursor, QTextCharFormat,
                           QPalette, QCursor, QPolygonF)
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                               QHBoxLayout, QLabel, QPushButton, QLineEdit,
                               QListWidget, QListWidgetItem, QTextEdit,
                               QFrame, QMenu, QDialog, QSpinBox, QComboBox,
                               QScrollBar, QFileDialog, QMessageBox,
                               QToolButton, QCheckBox, QStyledItemDelegate)


APP_NAME = "便笺贴"
APP_VERSION = "v1.0"
WINDOW_TITLE = "便笺"  # 伪装成 Win11 便签

APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)

CONFIG_PATH = os.path.join(APP_DIR, "config.json")

# ----------------------------------------------------------------------
# 便签颜色（模拟 Win11 便签柔和色）
# ----------------------------------------------------------------------
NOTE_COLORS = [
    ("淡黄", "#FDF3C7", "#E9DBA8"),
    ("淡粉", "#FDE7EF", "#EBCFDB"),
    ("淡蓝", "#DBEDFB", "#C5DCEF"),
    ("淡绿", "#DDF2E3", "#C4E0CD"),
    ("淡紫", "#EBE3F7", "#D5CCE8"),
    ("淡橙", "#FCEBD8", "#ECD8BE"),
    ("淡青", "#D9F2F0", "#C0DEDC"),
]


def load_config():
    default = {
        "notes": [],            # 普通便签 [{title, content, color_index, time}]
        "novel_note": {         # 小说便签
            "title": "2026年1月 工作记录",
            "color_index": 0,
            "book_path": "",
            "font_size": 15,
            "line_spacing": 160,
            "auto_scroll": True,
            "auto_interval": 3000,
            "progress": {},
        },
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                d = json.load(f)
            for k, v in default.items():
                if k not in d:
                    d[k] = v
            if "novel_note" not in d:
                d["novel_note"] = default["novel_note"]
            return d
        except Exception:
            return default
    return default


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ----------------------------------------------------------------------
# 文本读取 / 分章
# ----------------------------------------------------------------------
def read_text_file(path):
    encodings = ["utf-8-sig", "utf-8", "gb18030", "gbk", "big5", "utf-16"]
    with open(path, "rb") as f:
        raw = f.read()
    for enc in encodings:
        try:
            return raw.decode(enc), enc
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("gb18030", errors="ignore"), "gb18030"


CHAPTER_RE_LIST = [
    r"^第[0-9零一二三四五六七八九十百千万]+[章节卷回部集](?:[\s:：、.-].*|$)",
    r"^Chapter\s+\d+(?:[\s:：.-].*|$)",
    r"^[0-9]+\s*[\.、](?:\s.*|$)",
    r"^(序章|楔子|前言|后记|番外|尾声)(?:[\s:：.-].*|$)",
]


def split_chapters(text):
    import re
    lines = text.splitlines()
    chapters = []
    cur_title = None
    cur_buf = []
    pat = re.compile("|".join("(?:%s)" % p for p in CHAPTER_RE_LIST),
                     re.IGNORECASE)

    def flush():
        nonlocal cur_title, cur_buf
        if cur_title is not None or cur_buf:
            title = cur_title if cur_title else "正文"
            content = "\n".join(cur_buf).strip()
            if content:
                chapters.append((title, content))
        cur_title = None
        cur_buf = []

    for line in lines:
        s = line.strip()
        if s and len(s) <= 40 and pat.match(s):
            flush()
            cur_title = s
        else:
            cur_buf.append(line)
    flush()
    if not chapters:
        chapters.append(("正文", text.strip()))
    return chapters


# ----------------------------------------------------------------------
# 自绘图标
# ----------------------------------------------------------------------
def make_icon(painter_fn, size=32, color="#5B5B5B"):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color), max(1, size // 16)))
    p.setBrush(Qt.NoBrush)
    painter_fn(p, size)
    p.end()
    return QIcon(pm)


def draw_plus(p, s):
    m = s // 4
    p.drawLine(m, s // 2, s - m, s // 2)
    p.drawLine(s // 2, m, s // 2, s - m)


def draw_gear(p, s):
    p.drawEllipse(s // 4, s // 4, s // 2, s // 2)


def draw_close(p, s):
    m = s // 4
    p.drawLine(m, m, s - m, s - m)
    p.drawLine(s - m, m, m, s - m)


def draw_more(p, s):
    r = max(1, s // 12)
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(QColor("#5B5B5B")))
    for i in range(3):
        cx = s // 2
        cy = s // 2 + (i - 1) * s // 5
        p.drawEllipse(cx - r, cy - r, r * 2, r * 2)


def draw_pause(p, s):
    w = s // 5
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(QColor("#5B5B5B")))
    p.drawRect(s // 3, s // 4, w, s // 2)
    p.drawRect(s * 2 // 3 - w, s // 4, w, s // 2)


def draw_play(p, s):
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(QColor("#5B5B5B")))
    pts = [QPoint(s // 3, s // 4), QPoint(s // 3, s * 3 // 4),
           QPoint(s * 3 // 4, s // 2)]
    p.drawPolygon(pts)


# ----------------------------------------------------------------------
# 便签列表项
# ----------------------------------------------------------------------
class NoteListItem(QListWidgetItem):
    def __init__(self, title, color_index, is_novel=False, time_str=""):
        super().__init__()
        self.title = title
        self.color_index = color_index
        self.is_novel = is_novel
        self.time_str = time_str
        self.setSizeHint(QSize(300, 96))


# ----------------------------------------------------------------------
# 便签卡片渲染（自定义 delegate，1:1 复刻色块卡片 + 折角 + 时间戳）
# ----------------------------------------------------------------------
class NoteCardDelegate(QStyledItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)

    def paint(self, painter, option, index):
        item = index.data(Qt.UserRole + 1) if index.data(Qt.UserRole + 1) else None
        # 从 QListWidget 取 item 对象
        lst = option.widget
        real_item = None
        if isinstance(lst, QListWidget):
            real_item = lst.itemFromIndex(index)
        title = ""
        color_index = 0
        time_str = ""
        if real_item is not None:
            title = real_item.title
            color_index = real_item.color_index
            time_str = real_item.time_str

        c1 = NOTE_COLORS[color_index % len(NOTE_COLORS)][1]
        c2 = NOTE_COLORS[color_index % len(NOTE_COLORS)][2]

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)

        rect = option.rect.adjusted(2, 4, -2, -4)

        # 卡片主体（圆角）
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(c1))
        painter.drawRoundedRect(rect, 8, 8)

        # 右下角折角
        fold = 18
        br = rect.bottomRight()
        fold_poly = QPolygonF([
            QPointF(br.x() - fold, br.y() + 1),
            QPointF(br.x() + 1, br.y() - fold),
            QPointF(br.x() + 1, br.y() + 1),
        ])
        painter.setBrush(QColor(c2))
        painter.drawPolygon(fold_poly)

        # 时间戳（右上角）
        if time_str:
            painter.setPen(QColor("#6b6b6b"))
            f = QFont("Microsoft YaHei", 9)
            painter.setFont(f)
            painter.drawText(rect.adjusted(0, 6, -8, 0),
                             Qt.AlignTop | Qt.AlignRight, time_str)

        # 正文预览（左下区域）
        preview = title if title else "记笔记..."
        if len(preview) > 12:
            preview = preview[:12] + "..."
        painter.setPen(QColor("#3b3b3b"))
        f2 = QFont("Microsoft YaHei", 10)
        painter.setFont(f2)
        painter.drawText(rect.adjusted(12, 0, -12, -8),
                         Qt.AlignBottom | Qt.AlignLeft, preview)

        painter.restore()

    def sizeHint(self, option, index):
        return QSize(300, 96)


# ----------------------------------------------------------------------
# 独立便签窗口（可拖动、叠放）
# ----------------------------------------------------------------------
class NoteWindow(QWidget):
    """单个便签卡片窗口。"""

    def __init__(self, cfg, kind, index, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.kind = kind
        self.index = index

        # 无边框 + 不显示在任务栏（避免"两层窗口"感觉）
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, False)

        if kind == "novel":
            self.resize(260, 300)
        else:
            self.resize(240, 240)

        self._drag_pos = None
        self._build_ui()

        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self._auto_scroll_tick)
        if kind == "novel":
            self._sync_auto_timer()

        self._book_chapters = []
        self._cur_chapter = 0
        self._chapter_title = ""
        self._reading = False

        self._load_content()

    # ---------- UI ----------
    def _build_ui(self):
        self._apply_color()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        top = QWidget()
        top_lay = QHBoxLayout(top)
        top_lay.setContentsMargins(8, 6, 8, 6)
        top_lay.setSpacing(6)

        btn_add = self._toolbtn(draw_plus, "新建便签", 20)
        btn_add.clicked.connect(self._on_add)
        top_lay.addWidget(btn_add)
        top_lay.addStretch(1)

        btn_more = self._toolbtn(draw_more, "更多", 20)
        btn_more.clicked.connect(self._on_more)
        top_lay.addWidget(btn_more)

        btn_close = self._toolbtn(draw_close, "关闭", 20)
        btn_close.clicked.connect(self.close)
        top_lay.addWidget(btn_close)

        lay.addWidget(top)

        self.editor = QTextEdit()
        self.editor.setFrameShape(QFrame.NoFrame)
        self.editor.setStyleSheet("""
            QTextEdit {
                background: transparent; border: none;
                padding: 6px 12px; color: #2b2b2b;
            }
            QScrollBar:vertical { background: transparent; width: 8px; }
            QScrollBar::handle:vertical {
                background: rgba(0,0,0,60); border-radius: 4px; min-height: 20px;
            }
            QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
        """)
        self.editor.textChanged.connect(self._on_text_changed)
        lay.addWidget(self.editor, 1)

        bar = QWidget()
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(12, 4, 12, 4)
        bar_lay.setSpacing(10)

        if self.kind == "novel":
            # 小说便签："开始"入口按钮（输入"开始"后出现）
            self.btn_start = QPushButton("开始")
            self.btn_start.setFixedHeight(24)
            self.btn_start.setCursor(QCursor(Qt.PointingHandCursor))
            self.btn_start.setStyleSheet("""
                QPushButton { background: #0078d4; border: none; border-radius: 4px;
                               font-size: 12px; color: #ffffff; padding: 0 12px; }
                QPushButton:hover { background: #106ebe; }
            """)
            self.btn_start.clicked.connect(self._start_reading)
            self.btn_start.setVisible(False)
            bar_lay.addWidget(self.btn_start)
            # 小说便签：上一章 / 目录 / 下一章 定位按钮
            for label, slot in [("上一章", self.prev_chapter),
                                ("目录", self.show_toc),
                                ("下一章", self.next_chapter)]:
                b = QPushButton(label)
                b.setFixedHeight(24)
                b.setCursor(QCursor(Qt.PointingHandCursor))
                b.setStyleSheet("""
                    QPushButton { background: transparent; border: none; border-radius: 3px;
                                   font-size: 12px; color: #4a4a4a; padding: 0 8px; }
                    QPushButton:hover { background: rgba(0,0,0,20); }
                """)
                b.clicked.connect(slot)
                bar_lay.addWidget(b)
        else:
            # 普通便签：格式按钮
            for label, slot in [("B", self.toggle_bold), ("I", self.toggle_italic),
                                ("U", self.toggle_underline), ("S", self.toggle_strike)]:
                b = QPushButton(label)
                b.setFixedSize(24, 24)
                b.setCursor(QCursor(Qt.PointingHandCursor))
                b.setStyleSheet("""
                    QPushButton { background: transparent; border: none; border-radius: 3px;
                                   font-size: 13px; color: #4a4a4a; font-weight: bold; }
                    QPushButton:hover { background: rgba(0,0,0,20); }
                """)
                b.clicked.connect(slot)
                bar_lay.addWidget(b)

        bar_lay.addStretch(1)

        self.btn_autoscroll = QPushButton()
        self.btn_autoscroll.setFixedSize(26, 24)
        self.btn_autoscroll.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_autoscroll.setStyleSheet("""
            QPushButton { background: transparent; border: none; }
            QPushButton:hover { background: rgba(0,0,0,20); }
        """)
        self.btn_autoscroll.clicked.connect(self.toggle_autoscroll)
        bar_lay.addWidget(self.btn_autoscroll)
        self.btn_autoscroll.setVisible(self.kind == "novel")
        if self.kind == "novel":
            self._update_autoscroll_icon()

        lay.addWidget(bar)

        self._top = top
        self._bar = bar

    def _apply_color(self):
        if self.kind == "novel":
            ci = self.cfg["novel_note"].get("color_index", 0)
        else:
            ci = self.cfg["notes"][self.index].get("color_index", 0)
        c1 = NOTE_COLORS[ci % len(NOTE_COLORS)][1]
        c2 = NOTE_COLORS[ci % len(NOTE_COLORS)][2]
        self._c1 = c1
        self._c2 = c2
        self.setStyleSheet(f"background: {c1};")

    def _toolbtn(self, fn, tip, size):
        btn = QToolButton()
        btn.setIcon(make_icon(fn, size))
        btn.setFixedSize(size + 6, size + 6)
        btn.setToolTip(tip)
        btn.setCursor(QCursor(Qt.PointingHandCursor))
        btn.setStyleSheet("""
            QToolButton { background: transparent; border: none; border-radius: 3px; }
            QToolButton:hover { background: rgba(0,0,0,20); }
        """)
        return btn

    # ---------- 内容加载 ----------
    def _load_content(self):
        if self.kind == "normal":
            n = self.cfg["notes"][self.index]
            self.editor.blockSignals(True)
            self.editor.setPlainText(n.get("content", ""))
            self.editor.blockSignals(False)
            self.editor.setReadOnly(False)
        else:
            # 小说便签：默认显示伪装文本，可编辑（等待用户输入"开始"），
            # 不自动加载小说。
            self._book_chapters = []
            self._reading = False
            self.editor.setReadOnly(False)
            self.editor.blockSignals(True)
            self.editor.setPlainText(self._build_disguise_text())
            self.editor.blockSignals(False)
            self._update_start_button()

    def _load_novel(self):
        nn = self.cfg["novel_note"]
        book = nn.get("book_path", "")
        if not book or not os.path.exists(book):
            self.editor.blockSignals(True)
            self.editor.setPlainText(self._build_disguise_text())
            self.editor.blockSignals(False)
            self._book_chapters = []
            return
        text, _ = read_text_file(book)
        self._book_chapters = split_chapters(text)
        prog = nn.get("progress", {}).get(book, {})
        self._cur_chapter = prog.get("chapter", 0)
        if self._cur_chapter >= len(self._book_chapters):
            self._cur_chapter = 0
        self._render_novel()

    def _build_disguise_text(self):
        nn = self.cfg["novel_note"]
        title = nn.get("title", "2026年1月 工作记录")
        return (f"{title}\n\n"
                "本周工作：\n1. 整理资料\n2. 跟进客户\n3. 月度汇报")

    def _has_start_line(self):
        """检测正文里是否存在单独一行的「开始」（忽略首尾空白）。"""
        for line in self.editor.toPlainText().splitlines():
            if line.strip() == "开始":
                return True
        return False

    def _update_start_button(self):
        """根据正文是否含「开始」行，控制"开始"按钮显隐。"""
        if self.kind != "novel" or getattr(self, "_reading", True):
            if hasattr(self, "btn_start"):
                self.btn_start.setVisible(False)
            return
        self.btn_start.setVisible(self._has_start_line())

    def _start_reading(self):
        """点击"开始"按钮：进入小说阅读模式。"""
        self._reading = True
        self.editor.setReadOnly(True)
        self.btn_start.setVisible(False)
        self._load_novel()

    def _render_novel(self):
        if not self._book_chapters:
            return
        title = self._book_chapters[self._cur_chapter][0]
        content = self._book_chapters[self._cur_chapter][1]
        self._chapter_title = title
        # 先应用字号，再写入文本，避免 setPlainText 重置为默认字号
        self._apply_reading_format()
        self.editor.blockSignals(True)
        self.editor.setPlainText(title + "\n\n" + content)
        self.editor.blockSignals(False)
        self._apply_char_size()

    def _apply_char_size(self):
        """把全文字符格式的字号强制设为用户设定值，防止 setPlainText 后字体跳回默认。"""
        nn = self.cfg["novel_note"]
        size = nn.get("font_size", 15)
        cursor = self.editor.textCursor()
        cursor.select(QTextCursor.Document)
        fmt = QTextCharFormat()
        fmt.setFontPointSize(size)
        cursor.mergeCharFormat(fmt)
        self.editor.setTextCursor(cursor)

    def _apply_reading_format(self):
        nn = self.cfg["novel_note"]
        size = nn.get("font_size", 15)
        spacing = nn.get("line_spacing", 160)
        self.editor.setStyleSheet(f"""
            QTextEdit {{
                background: transparent; border: none;
                padding: 6px 12px; color: #2b2b2b;
                line-height: {spacing}%;
            }}
            QScrollBar:vertical {{ background: transparent; width: 8px; }}
            QScrollBar::handle:vertical {{
                background: rgba(0,0,0,60); border-radius: 4px; min-height: 20px;
            }}
            QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
        """)
        self.editor.setFontPointSize(size)

    # ---------- 滚动 ----------
    def wheelEvent(self, e):
        if self.kind == "novel" and self._book_chapters:
            sb = self.editor.verticalScrollBar()
            step = sb.singleStep()
            if e.angleDelta().y() > 0:
                sb.setValue(sb.value() - step * 3)
            else:
                sb.setValue(sb.value() + step * 3)
            self._update_progress()
            e.accept()
            return
        super().wheelEvent(e)

    def _auto_scroll_tick(self):
        if self.kind != "novel" or not self._book_chapters:
            return
        sb = self.editor.verticalScrollBar()
        if sb.value() >= sb.maximum():
            if self._cur_chapter + 1 < len(self._book_chapters):
                self._cur_chapter += 1
                self._render_novel()
                self.editor.verticalScrollBar().setValue(0)
            else:
                self._cur_chapter = 0
                self._render_novel()
                self.editor.verticalScrollBar().setValue(0)
            return
        sb.setValue(sb.value() + sb.singleStep() * 2)
        self._update_progress()

    def _update_progress(self):
        nn = self.cfg["novel_note"]
        book = nn.get("book_path", "")
        if not book:
            return
        prog = nn.setdefault("progress", {})
        prog[book] = {"chapter": self._cur_chapter,
                      "pos": self.editor.verticalScrollBar().value()}
        save_config(self.cfg)

    # ---------- 章节定位 ----------
    def _goto_chapter(self, idx):
        if not self._book_chapters:
            return
        if idx < 0 or idx >= len(self._book_chapters):
            return
        self._cur_chapter = idx
        self._render_novel()
        self.editor.verticalScrollBar().setValue(0)
        self._update_progress()

    def prev_chapter(self):
        self._goto_chapter(self._cur_chapter - 1)

    def next_chapter(self):
        self._goto_chapter(self._cur_chapter + 1)

    def show_toc(self):
        if not self._book_chapters:
            return
        # 用小巧的可滚动目录窗口，而不是把几百章塞进一个铺满屏的右键菜单
        dlg = TocDialog(self._book_chapters, self._cur_chapter,
                        self._goto_chapter, self)
        # 定位在小说便签窗口右侧，不居中、不遮挡
        x = self.x() + self.width() + 12
        y = self.y() + 40
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = min(x, avail.right() - dlg.width() - 8)
            y = min(y, avail.bottom() - dlg.height() - 8)
        dlg.move(max(8, x), max(8, y))
        dlg.exec()

    # ---------- 自动翻页 ----------
    def toggle_autoscroll(self):
        nn = self.cfg["novel_note"]
        nn["auto_scroll"] = not nn.get("auto_scroll", True)
        save_config(self.cfg)
        self._sync_auto_timer()
        self._update_autoscroll_icon()

    def _sync_auto_timer(self):
        nn = self.cfg["novel_note"]
        if nn.get("auto_scroll", True):
            self.auto_timer.start(nn.get("auto_interval", 3000))
        else:
            self.auto_timer.stop()

    def _update_autoscroll_icon(self):
        nn = self.cfg["novel_note"]
        if nn.get("auto_scroll", True):
            self.btn_autoscroll.setIcon(make_icon(draw_pause, 18))
        else:
            self.btn_autoscroll.setIcon(make_icon(draw_play, 18))

    # ---------- 格式 ----------
    def toggle_bold(self):
        if self.kind != "novel":
            self.editor.setFontWeight(
                QFont.Normal if self.editor.fontWeight() == QFont.Bold else QFont.Bold)

    def toggle_italic(self):
        if self.kind != "novel":
            self.editor.setFontItalic(not self.editor.fontItalic())

    def toggle_underline(self):
        if self.kind != "novel":
            self.editor.setFontUnderline(not self.editor.fontUnderline())

    def toggle_strike(self):
        if self.kind != "novel":
            fmt = self.editor.currentCharFormat()
            fmt.setFontStrikeOut(not fmt.fontStrikeOut())
            self.editor.mergeCurrentCharFormat(fmt)

    # ---------- 事件 ----------
    def _on_text_changed(self):
        if self.kind == "novel":
            # 小说便签：未进入阅读模式时，检测是否输入了"开始"，控制开始按钮显隐
            if not self._reading:
                self._update_start_button()
            return
        n = self.cfg["notes"][self.index]
        n["content"] = self.editor.toPlainText()
        # 首行自动作为标题
        text = self.editor.toPlainText()
        first_line = ""
        for line in text.splitlines():
            s = line.strip()
            if s:
                first_line = s
                break
        n["title"] = first_line
        save_config(self.cfg)
        # 轻量更新主列表对应项标题（不重建整个列表，避免抢焦点）
        if self.parent() is not None and hasattr(self.parent(), "update_item_title"):
            self.parent().update_item_title(self.index, first_line)

    def _on_add(self):
        if self.parent() is not None and hasattr(self.parent(), "add_note"):
            self.parent().add_note()

    def _on_more(self):
        if self.kind == "novel":
            menu = QMenu(self)
            # 顶部颜色条
            menu.addAction(self._make_color_bar_widget(is_novel=True))
            menu.addSeparator()
            act_settings = menu.addAction("阅读设置…")
            act_settings.triggered.connect(self._open_novel_settings)
            menu.exec(QCursor.pos())
        else:
            menu = QMenu(self)
            # 顶部颜色条
            menu.addAction(self._make_color_bar_widget(is_novel=False))
            menu.addSeparator()
            act_del = menu.addAction("删除笔记")
            act_del.setStyleSheet("color: #d13438;")
            act_del.triggered.connect(self._delete_self)
            menu.exec(QCursor.pos())

    def _make_color_bar_widget(self, is_novel):
        """生成菜单顶部的颜色条（一排色块，选中带勾）。"""
        from PySide6.QtWidgets import QWidgetAction
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(6)

        if is_novel:
            current_ci = self.cfg["novel_note"].get("color_index", 0)
        else:
            current_ci = self.cfg["notes"][self.index].get("color_index", 0)

        for i, (name, c1, c2) in enumerate(NOTE_COLORS):
            b = QPushButton()
            b.setFixedSize(28, 28)
            b.setCursor(QCursor(Qt.PointingHandCursor))
            # 当前选中色块显示勾
            mark = "✓" if i == current_ci else ""
            b.setText(mark)
            b.setStyleSheet(f"""
                QPushButton {{
                    background: {c1}; border: 2px solid #e0e0e0;
                    border-radius: 14px; font-size: 13px;
                    color: #333; font-weight: bold;
                }}
                QPushButton:hover {{ border: 2px solid #0078d4; }}
            """)
            b.clicked.connect(
                lambda checked=False, idx=i: self._set_color(idx, is_novel))
            lay.addWidget(b)

        act = QWidgetAction(self)
        act.setDefaultWidget(bar)
        return act

    def _set_color(self, color_index, is_novel):
        if is_novel:
            self.cfg["novel_note"]["color_index"] = color_index
        else:
            self.cfg["notes"][self.index]["color_index"] = color_index
        save_config(self.cfg)
        self._apply_color()
        if self.parent() is not None and hasattr(self.parent(), "reload_list"):
            self.parent().reload_list()

    def _open_novel_settings(self):
        dlg = NovelSettingsDialog(self.cfg, self)
        if dlg.exec() == QDialog.Accepted:
            self._apply_color()
            # 只有已经在阅读模式时才重新加载小说；否则保持伪装文本，
            # 等待用户通过"开始"按钮进入。
            if getattr(self, "_reading", False):
                self._load_novel()
                self._sync_auto_timer()
                self._update_autoscroll_icon()
            if self.parent() is not None and hasattr(self.parent(), "reload_list"):
                self.parent().reload_list()

    def _delete_self(self):
        if self.parent() is not None and hasattr(self.parent(), "delete_note"):
            self.parent().delete_note(self.index)
        self.close()

    # ---------- 关闭处理 ----------
    def closeEvent(self, e):
        # 普通便签关闭时，若无文字则自动删除（只保留有内容的便签）
        if self.kind == "normal":
            content = self.cfg["notes"][self.index].get("content", "").strip()
            if not content:
                if self.parent() is not None and hasattr(self.parent(), "delete_note"):
                    self.parent().delete_note(self.index)
        super().closeEvent(e)

    # ---------- 无边框拖动 ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            e.accept()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton and self._drag_pos is not None:
            self.move(e.globalPosition().toPoint() - self._drag_pos)
            e.accept()

    def mouseReleaseEvent(self, e):
        self._drag_pos = None


# ----------------------------------------------------------------------
# 主列表窗口
# ----------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.setWindowTitle(WINDOW_TITLE)
        self.setFixedSize(340, 640)  # 竖长条，对齐真便签列表

        # 无边框，去掉系统标题栏，营造原生便签观感
        self.setWindowFlags(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._build_ui()
        self.reload_list()

        self._open_windows = {}
        self._drag_pos = None

    def event(self, e):
        # 主窗口被激活（点标题栏/点任意位置）时，关闭小说便签窗口
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.WindowActivate:
            self._close_novel_window()
        return super().event(e)

    # 无边框拖动
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            e.accept()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton and self._drag_pos is not None:
            self.move(e.globalPosition().toPoint() - self._drag_pos)
            e.accept()

    def mouseReleaseEvent(self, e):
        self._drag_pos = None

    def _build_ui(self):
        central = QWidget()
        central.setStyleSheet("""
            background: #ffffff; border-radius: 12px;
        """)
        self.setCentralWidget(central)
        lay = QVBoxLayout(central)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        btn_add = self._toolbtn(draw_plus, "新建便签", 26)
        btn_add.clicked.connect(self.add_note)
        top.addWidget(btn_add)

        lbl = QLabel("便笺")
        lbl.setStyleSheet("font-size: 20px; font-weight: bold; color: #1a1a1a;")
        top.addWidget(lbl)
        top.addStretch(1)

        btn_gear = self._toolbtn(draw_gear, "设置", 26)
        btn_gear.clicked.connect(self.open_settings)
        top.addWidget(btn_gear)

        btn_close = self._toolbtn(draw_close, "关闭", 26)
        btn_close.clicked.connect(self.close)
        top.addWidget(btn_close)
        lay.addLayout(top)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("搜索...")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.textChanged.connect(self._filter)
        self.search_box.setStyleSheet("""
            QLineEdit { background: #f3f3f3; border: none; border-radius: 8px;
                        padding: 8px 10px; font-size: 13px; color: #1a1a1a; }
        """)
        lay.addWidget(self.search_box)

        self.note_list = QListWidget()
        self.note_list.setFrameShape(QFrame.NoFrame)
        self.note_list.setStyleSheet("""
            QListWidget { background: #ffffff; border: none; }
            QListWidget::item { border: none; margin: 0; padding: 0; }
        """)
        # 自定义 delegate 渲染色块卡片
        self.note_delegate = NoteCardDelegate(self.note_list)
        self.note_list.setItemDelegate(self.note_delegate)
        self.note_list.itemClicked.connect(self._on_item_clicked)
        lay.addWidget(self.note_list, 1)

    def _toolbtn(self, fn, tip, size):
        btn = QToolButton()
        btn.setIcon(make_icon(fn, size))
        btn.setFixedSize(size + 6, size + 6)
        btn.setToolTip(tip)
        btn.setCursor(QCursor(Qt.PointingHandCursor))
        btn.setStyleSheet("""
            QToolButton { background: transparent; border: none; border-radius: 4px; }
            QToolButton:hover { background: rgba(0,0,0,20); }
        """)
        return btn

    # ---------- 列表刷新 ----------
    def reload_list(self):
        self.note_list.clear()
        nn = self.cfg["novel_note"]
        novel_item = NoteListItem(nn["title"], nn.get("color_index", 0),
                                  is_novel=True)
        novel_item.setData(Qt.UserRole, "novel")
        self.note_list.addItem(novel_item)

        for i, n in enumerate(self.cfg.get("notes", [])):
            # 优先用 title（首行），空则用 content 首行
            title = n.get("title", "")
            if not title:
                title = n.get("content", "").strip().splitlines()
                title = title[0] if title else ""
            item = NoteListItem(title, n.get("color_index", 0),
                                is_novel=False, time_str=n.get("time", ""))
            item.setData(Qt.UserRole, i)
            self.note_list.addItem(item)

    def _filter(self, text):
        for i in range(self.note_list.count()):
            item = self.note_list.item(i)
            item.setHidden(text.lower() not in item.title.lower())

    def update_item_title(self, index, title):
        """轻量更新普通便签在列表里的标题（不重建列表）。"""
        row = index + 1  # 第 0 位是小说便签
        item = self.note_list.item(row)
        if item is not None:
            item.title = title
            # 触发重绘
            self.note_list.viewport().update()

    # ---------- 打开便签 ----------
    def _on_item_clicked(self, item):
        data = item.data(Qt.UserRole)
        if data == "novel":
            self._open_novel_window()
        else:
            # 打开普通便签前，先关闭小说便签窗口
            self._close_novel_window()
            self._open_normal_window(data)

    def _close_novel_window(self):
        """关闭小说便签窗口（如果打开着）。"""
        key = "novel"
        if key in self._open_windows:
            win = self._open_windows[key]
            if win.isVisible():
                win._update_progress()  # 保存阅读进度
                win.close()
            del self._open_windows[key]

    def _open_novel_window(self):
        key = "novel"
        if key in self._open_windows and self._open_windows[key].isVisible():
            self._open_windows[key].raise_()
            self._open_windows[key].activateWindow()
            return
        win = NoteWindow(self.cfg, "novel", -1, parent=self)
        win.show()
        self._open_windows[key] = win
        self._position_note_window(win)

    def _open_normal_window(self, index):
        key = f"n{index}"
        if key in self._open_windows and self._open_windows[key].isVisible():
            self._open_windows[key].raise_()
            self._open_windows[key].activateWindow()
            return
        win = NoteWindow(self.cfg, "normal", index, parent=self)
        win.show()
        self._open_windows[key] = win
        self._position_note_window(win)

    def _position_note_window(self, win):
        """把便签窗口定位到主窗口右侧、顶部平齐（肩并肩），多个便签略微错开。"""
        # 主窗口右边、顶部平齐
        x = self.x() + self.width() + 12
        y = self.y()
        # 若已打开的便签窗口数量较多，依次向右下错开一点，避免完全重叠
        offset = 0
        for key, w in self._open_windows.items():
            if w is not win and w.isVisible():
                offset += 24
        # 屏幕边界保护（不超过屏幕右侧）
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            if x + win.width() > avail.right():
                x = avail.right() - win.width() - 8
            if y + win.height() > avail.bottom():
                y = avail.bottom() - win.height() - 8
        win.move(x, y + offset)

    # ---------- 增删 ----------
    def add_note(self):
        import datetime
        notes = self.cfg.get("notes", [])
        now = datetime.datetime.now().strftime("%H:%M")
        # 新建便签继承上一个便签的颜色（没有上一个则用默认色）
        if notes:
            color_index = notes[-1].get("color_index", 0)
        else:
            color_index = 0
        notes.append({"title": "", "content": "", "color_index": color_index, "time": now})
        save_config(self.cfg)
        self.reload_list()
        self._open_normal_window(len(notes) - 1)

    def delete_note(self, index):
        notes = self.cfg.get("notes", [])
        if index < len(notes):
            del notes[index]
            save_config(self.cfg)
            self.reload_list()

    def open_settings(self):
        dlg = AppSettingsDialog(self.cfg, self)
        if dlg.exec() == QDialog.Accepted:
            self.reload_list()


# ----------------------------------------------------------------------
# 小说设置
# ----------------------------------------------------------------------
class TocDialog(QDialog):
    """小巧的章节目录窗口：固定大小、可滚动、带搜索，避免占满屏幕。"""

    def __init__(self, chapters, current, goto_callback, parent=None):
        super().__init__(parent)
        self._chapters = chapters
        self._goto = goto_callback
        self.setWindowTitle("目录")
        self.setWindowFlags(Qt.Tool)  # 不进任务栏，和便签窗口一致
        self.setFixedSize(260, 380)   # 和便签窗口相称，绝不满屏

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        # 顶部搜索框：550 章快速定位
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索章节…")
        lay.addWidget(self.search)

        # 章节列表
        self.listw = QListWidget()
        self.listw.setStyleSheet("""
            QListWidget { background: #ffffff; border: 1px solid #e0e0e0; border-radius: 4px; }
            QListWidget::item { padding: 6px; }
            QListWidget::item:selected { background: #cce4f7; color: #000; }
            QListWidget::item:hover { background: #f0f6fc; }
        """)
        for i, (t, _) in enumerate(chapters):
            it = QListWidgetItem(f"{i + 1}. {t[:32]}")
            it.setData(Qt.UserRole, i)
            self.listw.addItem(it)
        # 当前章高亮并滚动可见
        if 0 <= current < self.listw.count():
            it = self.listw.item(current)
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            self.listw.setCurrentItem(it)
        lay.addWidget(self.listw, 1)

        # 底部提示
        hint = QLabel("单击章节跳转")
        hint.setStyleSheet("color: #999; font-size: 11px;")
        hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(hint)

        self.search.textChanged.connect(self._filter)
        self.listw.itemClicked.connect(self._on_click)

    def _filter(self, text):
        """按章节名或序号实时过滤。"""
        text = text.strip().lower()
        for i in range(self.listw.count()):
            it = self.listw.item(i)
            idx = it.data(Qt.UserRole)
            title = self._chapters[idx][0].lower()
            match = (not text) or (text in title) or (str(idx + 1) == text)
            it.setHidden(not match)

    def _on_click(self, item):
        idx = item.data(Qt.UserRole)
        self.accept()
        self._goto(idx)


# ----------------------------------------------------------------------
# 小说设置
# ----------------------------------------------------------------------
class NovelSettingsDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        nn = cfg["novel_note"]
        self.setWindowTitle("便签设置")
        self.setMinimumWidth(340)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        lay.addWidget(QLabel("表面显示文字（伪装标题）"))
        self.title_edit = QLineEdit(nn.get("title", "2026年1月 工作记录"))
        lay.addWidget(self.title_edit)

        btn_book = QPushButton("打开小说文件…")
        btn_book.clicked.connect(self._open_book)
        lay.addWidget(btn_book)

        book = nn.get("book_path", "")
        self.lbl_book = QLabel(f"当前：{os.path.basename(book) if book else '未选择'}")
        self.lbl_book.setWordWrap(True)
        self.lbl_book.setStyleSheet("color: #666; font-size: 12px;")
        lay.addWidget(self.lbl_book)

        lay.addWidget(QLabel("文字大小"))
        self.spin_size = QSpinBox()
        self.spin_size.setRange(10, 30)
        self.spin_size.setValue(nn.get("font_size", 15))
        lay.addWidget(self.spin_size)

        lay.addWidget(QLabel("行距"))
        self.spin_spacing = QSpinBox()
        self.spin_spacing.setRange(120, 250)
        self.spin_spacing.setSuffix(" %")
        self.spin_spacing.setValue(nn.get("line_spacing", 160))
        lay.addWidget(self.spin_spacing)

        self.chk_auto = QCheckBox("自动翻页")
        self.chk_auto.setChecked(nn.get("auto_scroll", True))
        lay.addWidget(self.chk_auto)

        lay.addWidget(QLabel("翻页速度（秒）"))
        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(1, 10)
        self.spin_interval.setValue(nn.get("auto_interval", 3000) // 1000)
        lay.addWidget(self.spin_interval)

        lay.addWidget(QLabel("章节跳转"))
        self.chapter_combo = QComboBox()
        self._book_chapters = []
        self._load_chapters()
        lay.addWidget(self.chapter_combo)

        btn_lay = QHBoxLayout()
        btn_lay.addStretch(1)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_lay.addWidget(btn_cancel)
        btn_ok = QPushButton("完成")
        btn_ok.clicked.connect(self._on_ok)
        btn_lay.addWidget(btn_ok)
        lay.addLayout(btn_lay)

    def _load_chapters(self):
        self.chapter_combo.clear()
        book = self.cfg["novel_note"].get("book_path", "")
        if book and os.path.exists(book):
            text, _ = read_text_file(book)
            self._book_chapters = split_chapters(text)
            for i, (t, _) in enumerate(self._book_chapters):
                self.chapter_combo.addItem(f"{i + 1}. {t[:20]}")
        else:
            self._book_chapters = []

    def _open_book(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择小说文件", "", "文本文件 (*.txt);;所有文件 (*.*)")
        if path:
            self.cfg["novel_note"]["book_path"] = path
            self.lbl_book.setText(f"当前：{os.path.basename(path)}")
            self._load_chapters()

    def _on_ok(self):
        nn = self.cfg["novel_note"]
        nn["title"] = self.title_edit.text().strip() or "2026年1月 工作记录"
        nn["font_size"] = self.spin_size.value()
        nn["line_spacing"] = self.spin_spacing.value()
        nn["auto_scroll"] = self.chk_auto.isChecked()
        nn["auto_interval"] = self.spin_interval.value() * 1000
        if self._book_chapters and self.chapter_combo.currentIndex() >= 0:
            book = nn.get("book_path", "")
            if book:
                nn.setdefault("progress", {})[book] = {
                    "chapter": self.chapter_combo.currentIndex(), "pos": 0}
        self.accept()


# ----------------------------------------------------------------------
# 应用设置
# ----------------------------------------------------------------------
class AppSettingsDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(300)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("应用设置"))
        lay.addWidget(QLabel("这里可配置便签默认行为（后续版本扩展）。"))
        lay.addStretch(1)
        btn_lay = QHBoxLayout()
        btn_lay.addStretch(1)
        ok = QPushButton("完成")
        ok.clicked.connect(self.accept)
        btn_lay.addWidget(ok)
        lay.addLayout(btn_lay)


# ----------------------------------------------------------------------
# 主题 / 入口
# ----------------------------------------------------------------------
def force_light_theme(app):
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#ffffff"))
    pal.setColor(QPalette.WindowText, QColor("#1a1a1a"))
    pal.setColor(QPalette.Base, QColor("#ffffff"))
    pal.setColor(QPalette.AlternateBase, QColor("#f5f5f5"))
    pal.setColor(QPalette.Text, QColor("#1a1a1a"))
    pal.setColor(QPalette.Button, QColor("#f0f0f0"))
    pal.setColor(QPalette.ButtonText, QColor("#1a1a1a"))
    pal.setColor(QPalette.Highlight, QColor("#0078d4"))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipText, QColor("#1a1a1a"))
    app.setPalette(pal)


def main():
    app = QApplication(sys.argv)
    force_light_theme(app)
    _f = QFont("Microsoft YaHei", 10)
    _f.setFamilies(["Microsoft YaHei", "微软雅黑", "SimSun", "sans-serif"])
    app.setFont(_f)

    if "--selftest" in sys.argv:
        print("SELFTEST OK")
        return 0

    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
