"""One AI settings window: the default, each feature's AI, and agent hosts."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from paper_daily.desktop.settings_style import apply as style_settings

DEFAULT, FEATURES, HOSTS = range(3)


# (aspect, the in-app AI, an agent host)
COMPARISON = (
    ("", "app 內的 AI", "外部 agent"),
    ("是哪些", "Claude、Codex、API 端點（前兩頁設定）", "agy、Claude Code、Codex 等"),
    ("怎麼開始", "按按鈕就開始", "按按鈕交出工作，再到 agent 說一句話"),
    ("誰啟動 AI", "Paperfact", "你自己；Paperfact 不能替你啟動 agy"),
    ("結果", "自動出現", "agent 存回後自動出現"),
    ("額度", "前兩頁選的帳號", "agent 自己的方案；Gemini 訂閱只能這樣用"),
    ("能做的事", "所有 AI 功能", "深度講解、引用分析、回答問題、整理筆記與重點"),
)


def comparison_html() -> str:
    rows = []
    for index, cells in enumerate(COMPARISON):
        tag = "th" if index == 0 else "td"
        rows.append(
            "<tr>"
            + "".join(
                f"<{tag} align='left' style='padding:3px 14px 3px 0;'>"
                + (f"<b>{cell}</b>" if column == 0 else cell)
                + f"</{tag}>"
                for column, cell in enumerate(cells)
            )
            + "</tr>"
        )
    return "<table cellspacing='0'>" + "".join(rows) + "</table>"


class AgentHostPanel(QWidget):
    """How an agent host reaches Paperfact. It is not a source for the app's buttons."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from paper_daily.config import DATA_DIR
        from paper_daily.integration_config import host_config

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)
        title = QLabel("連接外部 agent")
        title.setStyleSheet("font-size:22px;font-weight:600;")
        layout.addWidget(title)
        intro = QLabel(
            "Paperfact 有兩種用 AI 的方式。產出的格式與檢查相同，差別在誰啟動 AI、用誰的額度。"
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.compare = QLabel(comparison_html())
        self.compare.setTextFormat(Qt.TextFormat.RichText)
        self.compare.setWordWrap(True)
        layout.addWidget(self.compare)
        step = QLabel(
            "連接方式：把下方設定加入 agent 的 MCP 設定（mcpServers 格式；"
            "其他格式使用相同的 command 與 args），然後重新開啟該 agent。"
            "由 agent 啟動本機程序，不開公開連接埠，也不需要一直開著 Paperfact。"
        )
        step.setWordWrap(True)
        layout.addWidget(step)
        self.config = QPlainTextEdit(json.dumps(host_config(), ensure_ascii=False, indent=2))
        self.config.setReadOnly(True)
        self.config.setMinimumHeight(110)
        layout.addWidget(self.config, 1)
        row = QHBoxLayout()
        self.copy_button = QPushButton("複製 MCP 連線設定")
        self.copy_button.clicked.connect(self._copy)
        row.addWidget(self.copy_button)
        self.copied = QLabel()
        self.copied.setProperty("role", "muted")
        row.addWidget(self.copied, 1)
        layout.addLayout(row)
        agy = QHBoxLayout()
        self.agy_button = QPushButton("連接 Antigravity（agy）")
        self.agy_button.setToolTip("把上方設定與一份使用說明寫進 agy 自己的設定資料夾")
        self.agy_button.clicked.connect(self._connect_agy)
        agy.addWidget(self.agy_button)
        self.agy_status = QLabel("不想手動貼上時用這個；寫入前會先列出要動的檔案。")
        self.agy_status.setWordWrap(True)
        self.agy_status.setProperty("role", "muted")
        self.agy_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        agy.addWidget(self.agy_status, 1)
        layout.addLayout(agy)
        from paper_daily.desktop import host_handoff

        self.hand_over = QCheckBox("「深入分析」按鈕交給外部 agent（不使用 app 內的 AI）")
        self.hand_over.setChecked(host_handoff.enabled())
        layout.addWidget(self.hand_over)
        self.open_agy = QCheckBox("交出工作時，替我開一個 agy 視窗（已開著就不再開）")
        self.open_agy.setChecked(host_handoff.opens_agy())
        layout.addWidget(self.open_agy)
        self.hand_over_note = QLabel(
            "開啟後，按「深入分析」只會把工作記下來並複製一句話；你到 agent 貼上"
            f"「{host_handoff.SENTENCE}」送出，它用自己的帳號寫好深度講解與引用分析，"
            "存回後自動出現。Paperfact 只開視窗，不會替你輸入或送出。"
            "原文重點與後續研究仍由 app 內的 AI 處理：兩項都存回後再按一次按鈕才會開始。"
        )
        self.hand_over_note.setWordWrap(True)
        self.hand_over_note.setProperty("role", "muted")
        layout.addWidget(self.hand_over_note)
        self.hand_over.toggled.connect(self._save_hand_over)
        self.open_agy.toggled.connect(self._save_hand_over)
        self.open_agy.setEnabled(self.hand_over.isChecked())
        workspace = QLabel("資料夾：" + str(DATA_DIR.resolve()))
        workspace.setWordWrap(True)
        workspace.setProperty("role", "muted")
        workspace.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(workspace)

    def _save_hand_over(self):
        from paper_daily.desktop import host_handoff

        self.open_agy.setEnabled(self.hand_over.isChecked())
        host_handoff.save(
            enabled=self.hand_over.isChecked(), open_agy=self.open_agy.isChecked()
        )

    def _copy(self):
        QApplication.clipboard().setText(self.config.toPlainText())
        self.copied.setText("已複製。")

    def _connect_agy(self):
        from paper_daily.agent_host_setup import (
            UnreadableHostConfig,
            antigravity_paths,
            connect_antigravity,
        )

        config_path, skill_path = antigravity_paths()
        box = QMessageBox(self)
        box.setWindowTitle("連接 Antigravity")
        box.setText(
            "會寫入 Antigravity 自己的設定，不改 Paperfact 的任何設定：\n\n"
            f"• {config_path}\n  加入或更新「paperfact」這一項，其他項目不動，原檔會先備份。\n\n"
            f"• {skill_path}\n  教 agy 怎麼使用 Paperfact 工具的說明。\n\n"
            "Paperfact 不會啟動 agy，也不會讀取它的登入資料。"
        )
        write = box.addButton("寫入", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not write:
            return
        try:
            done = connect_antigravity()
        except UnreadableHostConfig:
            self.agy_status.setText(
                f"讀不懂 {config_path}，沒有寫入任何東西。請用上方設定手動加入。"
            )
            return
        except OSError as error:
            self.agy_status.setText(f"無法寫入：{error}")
            return
        if not (done.config_written or done.skill_written):
            self.agy_status.setText("agy 的設定已是最新，沒有變更。")
            return
        kept = f"原設定備份在 {done.backup_path}。" if done.backup_path else ""
        self.agy_status.setText(
            "已連接。重新開啟 agy，對它說「處理 Paperfact 的待辦」或"
            "「幫我寫正在讀的這篇的深入分析」。" + kept
        )


class AISettingsPage(QDialog):
    def __init__(self, parent=None, *, tab=DEFAULT):
        super().__init__(parent)
        from paper_daily.desktop.ai_picker import AIPickerDialog
        from paper_daily.desktop.ai_tasks import AITasksDialog
        from paper_daily.desktop.main import palette

        style_settings(self)
        p = palette()
        self.setStyleSheet(
            self.styleSheet()
            + f"""
            QTabWidget::pane {{ border:1px solid {p["border"]}; border-radius:8px;
                background:{p["ground"]}; top:-1px; }}
            QTabBar::tab {{ color:{p["muted"]}; background:transparent; padding:9px 18px;
                border:0; border-bottom:2px solid transparent; font-size:14px; }}
            QTabBar::tab:selected {{ color:{p["ink"]}; font-weight:600;
                border-bottom:2px solid {p["accent"]}; }}
            QTabBar::tab:hover {{ color:{p["ink"]}; }}
        """
        )
        self.setWindowTitle("Paperfact · AI 設定")
        self.resize(940, 820)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.default = AIPickerDialog(self, show_advanced=False, embedded=True)
        self.features = AITasksDialog(self, embedded=True)
        self.hosts = AgentHostPanel(self)
        self.tabs.addTab(self.default, "全域預設")
        self.tabs.addTab(self.features, "各功能的 AI")
        self.tabs.addTab(self.hosts, "連接外部 agent")
        self.default.saved.connect(self.features.default_changed)
        self.features.default_requested.connect(lambda: self.tabs.setCurrentIndex(DEFAULT))
        footer = QHBoxLayout()
        footer.addStretch(1)
        self.close_button = QPushButton("關閉")
        self.close_button.setMinimumHeight(34)
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        footer.addWidget(self.close_button)
        layout.addLayout(footer)
        self.tabs.setCurrentIndex(tab)

    def _keep_changes(self):
        """Ask about unsaved feature choices; False means stay open."""
        if not self.features.dirty:
            return True
        self.tabs.setCurrentIndex(FEATURES)
        box = QMessageBox(self)
        box.setWindowTitle("各功能的 AI")
        box.setText("各功能的 AI 有尚未儲存的變更。")
        save = box.addButton("儲存分配", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("不儲存", QMessageBox.ButtonRole.DestructiveRole)
        stay = box.addButton("繼續編輯", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is stay:
            return False
        return box.clickedButton() is not save or self.features.save()

    def reject(self):
        if self.default.auth_runner.busy:
            self.tabs.setCurrentIndex(DEFAULT)
            self.default.notice.setText("正在完成帳號登入，請稍候。")
            return
        if not self._keep_changes():
            return
        self.default.shutdown()
        self.features.shutdown()
        super().reject()
