"""Continuous sync with optional, explicitly authorized device-local startup."""

import sqlite3
import time

from PySide6.QtCore import QEvent, QObject, QTimer, Signal, Slot

COPY = {
    "en": {
        "connecting": "Connecting saved device",
        "off": "Automatic sync off", "waiting": "Waiting to sync",
        "working": "Syncing", "idle": "Automatic sync on",
        "files_pending": "Files pending",
        "files_retry": "Retrying files",
        "offline": "Offline; local changes retained", "paused": "Sync paused; reconnect or retry",
        "changed": "Connection changed; enable sync again", "closing": "Stopping sync",
    },
    "zh-TW": {
        "connecting": "正在核對已儲存裝置連線",
        "off": "自動同步已關閉", "waiting": "等待同步", "working": "同步中",
        "idle": "自動同步已開啟", "offline": "離線；本機變更已保留",
        "paused": "同步已暫停；請重新連線或重試", "changed": "連線已變更；請重新開啟同步",
        "closing": "正在停止同步",
        "files_pending": "附件待同步",
        "files_retry": "附件重試中",
    },
}


COPY["en"]["format"] = "Sync paused: unsupported research format; check compatible Paperfact builds"
COPY["zh-TW"]["format"] = (
    "\u540c\u6b65\u66ab\u505c\uff1a\u7814\u7a76\u683c\u5f0f\u4e0d\u76f8\u5bb9\uff1b"
    "\u8acb\u78ba\u8a8d Paperfact \u7248\u672c"
)


COPY["en"]["history"] = "Sync paused: preserve local work and review service history"
COPY["zh-TW"]["history"] = (
    "\u540c\u6b65\u66ab\u505c\uff1a\u4fdd\u7559\u672c\u6a5f\u8cc7\u6599\u4e26"
    "\u6aa2\u67e5\u670d\u52d9\u6b77\u53f2"
)


COPY["en"]["history"] += " Check matching app/service versions before reconnecting."
COPY["zh-TW"]["history"] += (
    "\uff1b\u91cd\u65b0\u9023\u7dda\u524d\uff0c\u8acb\u78ba\u8a8d"
    " app \u8207\u670d\u52d9\u7248\u672c\u76f8\u7b26\u3002"
)


def status_text(value, language="en"):
    locale = language if language in COPY else "en"
    text = COPY[locale][value["state"]]
    attachments = (value.get("result") or {}).get("attachments")
    if attachments:
        pending, failed = attachments.get("pending"), attachments.get("failed")
        if type(pending) is int and type(failed) is int:
            text += (f"；附件待處理 {pending}、失敗 {failed}" if locale == "zh-TW"
                     else f"; files pending {pending}, failed {failed}")
        text += ("；離線可用性請另行核對" if locale == "zh-TW"
                 else "; verify offline availability separately")
    history = (value.get("result") or {}).get("lineage_history")
    if isinstance(history, dict) and history.get("more"):
        from paper_daily.desktop.history_index_text import progress_text

        text += "; " + progress_text(history, locale)
    return text


class ContinuousSync(QObject):
    changed = Signal(object)
    settled = Signal()

    def __init__(self, session, parent=None, *, blocked=lambda: False,
                 clock=time.monotonic, poll_seconds=30, debounce_seconds=2):
        super().__init__(parent)
        if not 1 <= poll_seconds <= 300 or not 0 < debounce_seconds <= poll_seconds:
            raise ValueError("Invalid continuous sync intervals")
        self.session, self.blocked, self.clock = session, blocked, clock
        self.poll_seconds, self.debounce_seconds = poll_seconds, debounce_seconds
        self.enabled, self.state = False, "off"
        self.worker = None
        self._epoch = None
        self._next = 0
        self._failures = 0
        self._dirty = False
        self._closing = False
        self._startup_vault = self._startup_stamp = None
        self._starting = False
        self._result = None
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.tick)
        if parent is not None:
            parent.installEventFilter(self)

    @property
    def busy(self):
        return self.worker is not None

    def summary(self):
        return {"enabled": self.enabled, "state": self.state, "busy": self.busy,
                "retry_in": (max(0, int(self._next - self.clock()))
                             if self.enabled or self._startup_vault is not None else None),
                "result": {**self._result, "attachments": dict(self._result["attachments"]),
                           **({"lineage_history": dict(self._result["lineage_history"])}
                              if "lineage_history" in self._result else {})}
                if self._result else None}

    def _report(self, state):
        self.state = state
        self.changed.emit(self.summary())

    def enable(self):
        """Enable after explicit consent and successful connection verification."""
        if self._closing or not self.session.summary()["authenticated"]:
            return False
        if self.enabled:
            return True
        if self.busy:
            return False
        self._startup_vault = self._startup_stamp = None
        self.enabled, self._epoch = True, self.session.generation
        self._result = None
        self.timer.start()
        self._next, self._failures = self.clock(), 0
        self._report("waiting")
        return True

    def stop(self):
        self.timer.stop()
        self._startup_vault = self._startup_stamp = None
        self.enabled = False
        self._epoch = None
        if self.worker is not None:
            self.worker.ticket.cancel()
        self._report("off")

    def resume_saved(self, vault):
        """Called on startup; the local marker must exist before any vault access."""
        if self._closing or self.busy or self.enabled or self._startup_vault is not None:
            return False
        stamp = vault.startup_record()
        if stamp is None:
            return False
        self._startup_vault, self._startup_stamp = vault, stamp
        self.timer.start()
        self._next, self._failures = self.clock(), 0
        self._report("waiting")
        return True

    def _start_saved(self):
        if (self.busy or self.session.busy or self.clock() < self._next or self.blocked()):
            return
        from paper_daily.desktop.sync_connection_dialog import SyncWorker

        vault, stamp = self._startup_vault, self._startup_stamp
        if vault.startup_record() != stamp:
            self.stop()
            self._report("changed")
            return
        self._starting = True
        self.worker = SyncWorker(
            lambda ticket, _progress: vault.reconnect_startup(self.session, stamp, ticket), self
        )
        self.worker.finished.connect(self._finished)
        self._report("connecting")
        self.worker.start()

    def _saved_finished(self, worker):
        self._starting = False
        vault, stamp = self._startup_vault, self._startup_stamp
        current = (not self._closing and not worker.ticket.cancelled and vault is not None
                   and vault.current() and vault.startup_record() == stamp)
        if current and worker.error == "offline":
            self._failures += 1
            self._next = self.clock() + min(300, 10 * 2 ** min(self._failures - 1, 5))
            self._report("offline")
        elif (current and not worker.error and worker.result is not None
              and self.session.generation == worker.result["generation"]
              and self.session.summary()["authenticated"]):
            self._startup_vault = self._startup_stamp = None
            self.enable()
        else:
            if (worker.result is not None
                    and self.session.generation == worker.result["generation"]):
                self.session.disconnect()
            self.stop()
            if current:
                self._report("paused")
        worker.deleteLater()
        self.settled.emit()
        if self._closing and self.parent() is not None:
            QTimer.singleShot(0, self.parent().close)

    @Slot()
    def local_changed(self):
        if not self.enabled:
            return
        self._dirty = True
        # Never postpone an existing due poll, or defeat an offline retry backoff.
        if not self._failures:
            self._next = min(self._next, self.clock() + self.debounce_seconds)
            if not self.busy:
                self._report("waiting")

    @Slot()
    def tick(self):
        if self._startup_vault is not None and not self._closing:
            self._start_saved()
            return
        if not self.enabled or self._closing:
            return
        if (self.session.generation != self._epoch
                or not self.session.summary()["authenticated"]):
            self.stop()
            self._report("changed")
            return
        if self.busy or self.session.busy or self.clock() < self._next or self.blocked():
            return
        from paper_daily.desktop.sync_connection_dialog import SyncWorker

        self._dirty = False
        self.worker = SyncWorker(self.session.sync, self)
        self.worker.finished.connect(self._finished)
        self._report("working")
        self.worker.start()

    @Slot()
    def _finished(self):
        worker, self.worker = self.worker, None
        if worker is None:
            return
        if self._starting:
            self._saved_finished(worker)
            return
        current = (self.enabled and self._epoch == self.session.generation
                   and self.session.summary()["authenticated"] and not worker.ticket.cancelled)
        if self.enabled and worker.error == "authorization" and not worker.ticket.cancelled:
            self.stop()
            self._report("paused")
        elif current:
            if worker.error == "offline":
                self._failures += 1
                self._next = self.clock() + min(300, 10 * 2 ** min(self._failures - 1, 5))
                self._report("offline")
            elif worker.error:
                self.stop()
                self._report(worker.error if worker.error in {"history", "format"} else "paused")
            else:
                result = worker.result
                self._result = {key: result[key] for key in (
                    "pushed", "received", "pending", "awaiting_receipts", "conflicts")}
                attachments = result.get("attachments") or {}
                self._result["attachments"] = {
                    key: attachments[key] for key in (
                        "pending", "failed", "steps", "storage_registered",
                        "complete_offline_verified"
                    ) if key in attachments
                }
                history = result.get("lineage_history")
                if isinstance(history, dict):
                    self._result["lineage_history"] = {key: history[key] for key in (
                        "through", "target", "remaining", "more", "restored", "scanned")}
                files_pending = bool(attachments.get("pending"))
                files_failed = bool(attachments.get("failed"))
                more = (not result["caught_up"] or bool(result["pending"])
                        or bool(result["awaiting_receipts"])
                        or bool(history and history.get("more")))
                if files_failed:
                    self._failures += 1
                    self._next = self.clock() + min(300, 10 * 2 ** min(self._failures - 1, 5))
                    self._report("files_retry")
                else:
                    self._failures = 0
                    self._next = self.clock() + (
                        self.debounce_seconds if self._dirty or more or files_pending
                        else self.poll_seconds)
                    self._report(
                        "files_pending" if files_pending else "waiting" if more else "idle")
        elif self.enabled:
            self.stop()
            self._report("changed")
        worker.deleteLater()
        self.settled.emit()
        if self._closing and self.parent() is not None:
            QTimer.singleShot(0, self.parent().close)

    def eventFilter(self, obj, event):
        if obj is self.parent() and event.type() == QEvent.Type.Close:
            self._closing = self.busy
            self.stop()
            self.timer.stop()
            if self.busy:
                self._report("closing")
                event.ignore()
                return True
        return False


def controller_for(owner, session, *, blocked=lambda: False):
    """Reuse the owner window's single controller; a new session needs new consent."""
    existing = getattr(owner, "_continuous_sync", None)
    if existing is not None and existing.session is session:
        return existing
    if existing is not None:
        existing.stop()
        if existing.busy:
            raise RuntimeError("Previous workspace sync is stopping")
        existing.timer.stop()
        owner.removeEventFilter(existing)
        existing.deleteLater()
    controller = ContinuousSync(session, owner, blocked=blocked)
    owner._continuous_sync = controller
    changes = getattr(owner, "workspace_changes", None)
    if changes is not None:
        signal = getattr(changes, "local_operations", changes.changed)
        signal.connect(controller.local_changed)
    button = getattr(owner, "sync_status_btn", None)
    if button is not None:
        def display(value):
            library = getattr(owner, "_saved_list_sync", None)
            if value["state"] == "off" and library is not None and library.state != "off":
                library._display()
                return
            copy = COPY["zh-TW"]
            button.setText(copy[value["state"]])
            result = value["result"]
            text = status_text(value, "zh-TW")
            if result:
                text += (f"；上次同步：待送 {result['pending']}，"
                         f"待確認 {result['awaiting_receipts']}，衝突 {result['conflicts']}")
            button.setToolTip(text)
        controller.changed.connect(display)
        display(controller.summary())
    return controller


def resume_on_open(owner, database, *, current_path, vault_factory=None):
    """Wire the normal owner session without reading a native vault absent opt-in."""
    from pathlib import Path

    from paper_daily.connection_vault import ConnectionVault
    from paper_daily.desktop.sync_connection_dialog import _background_busy
    from paper_daily.workspace_sync import SyncSession

    try:
        session = getattr(owner, "_workspace_sync_session", None)
        path = Path(database).resolve(strict=True)
        if Path(current_path()).resolve() != path:
            return None
        info = path.stat()
        if (session is None or session.workspace.path != path
                or session.workspace.identity != (info.st_dev, info.st_ino)):
            session = SyncSession(path, current_path=current_path)
        vault = (vault_factory or ConnectionVault)(session.workspace)
        if vault.startup_record() is None:
            return None
        owner._workspace_sync_session = session
        controller = controller_for(owner, session, blocked=lambda: _background_busy(owner))
        controller.resume_saved(vault)
        return controller
    except (OSError, ValueError, sqlite3.Error):
        # Inaccessible or replaced research must remain local and manually recoverable.
        return None
