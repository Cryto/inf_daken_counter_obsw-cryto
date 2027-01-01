"""Tool > Plugins: turn plugin loading on, and choose which plugins load."""

import os
import sys

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)


class PluginDialog(QDialog):
    action_finished = Signal(str, bool)

    def __init__(self, config, plugin_manager, ui, parent=None):
        super().__init__(parent)
        self.config = config
        self.manager = plugin_manager
        self.text = ui.plugins
        self.setWindowTitle(self.text.title)
        self.resize(640, 420)

        layout = QVBoxLayout(self)
        description = QLabel(self.text.description)
        description.setWordWrap(True)
        layout.addWidget(description)

        self.enable_check = QCheckBox(self.text.enable)
        self.enable_check.setChecked(bool(config.enable_plugins))
        layout.addWidget(self.enable_check)

        layout.addWidget(QLabel(self.text.list_label))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([self.text.name, self.text.file, self.text.status])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self._fill_table()

        # Actions that plugins offer (run only when pressed).
        self.action_buttons = []
        actions_row = QHBoxLayout()
        for info in self.manager.plugins.values():
            if not info.loaded:
                continue
            for label in info.actions:
                button = QPushButton(f"{info.name}: {label}")
                button.clicked.connect(lambda _=False, i=info.plugin_id, l=label, b=button: self._run_action(i, l, b))
                actions_row.addWidget(button)
                self.action_buttons.append(button)
        actions_row.addStretch()
        layout.addLayout(actions_row)
        self.action_status = QLabel("")
        self.action_status.setWordWrap(True)
        layout.addWidget(self.action_status)
        self.action_finished.connect(self._action_done)

        row = QHBoxLayout()
        open_button = QPushButton(self.text.open_folder)
        open_button.clicked.connect(self._open_folder)
        row.addWidget(open_button)
        row.addStretch()
        layout.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.enable_check.toggled.connect(self._update_enabled)
        self._update_enabled(self.enable_check.isChecked())

    def _status(self, info, checked):
        if not checked or not self.enable_check.isChecked():
            return self.text.status_off
        if info.error:
            return self.text.status_error.format(error=info.error)
        if info.loaded:
            return self.text.status_loaded
        return self.text.status_not_loaded

    def _fill_table(self):
        plugins = self.manager.discover(self.config.disabled_plugins)
        self.table.setRowCount(len(plugins) or 1)
        self._checks = {}
        if not plugins:
            self.table.setItem(0, 0, QTableWidgetItem(self.text.none_found))
            return
        for row, info in enumerate(plugins):
            name = QTableWidgetItem(info.name)
            name.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            name.setCheckState(Qt.Checked if info.enabled else Qt.Unchecked)
            name.setToolTip(info.description)
            self.table.setItem(row, 0, name)
            self.table.setItem(row, 1, QTableWidgetItem(info.path.name))
            self.table.setItem(row, 2, QTableWidgetItem(self._status(info, info.enabled)))
            self._checks[info.plugin_id] = name
        self.table.resizeColumnsToContents()
        self.table.itemChanged.connect(lambda _item: self._refresh_status())

    def _refresh_status(self):
        for row, (plugin_id, item) in enumerate(self._checks.items()):
            info = self.manager.plugins[plugin_id]
            self.table.item(row, 2).setText(self._status(info, item.checkState() == Qt.Checked))

    def _update_enabled(self, enabled):
        self.table.setEnabled(enabled)
        if self._checks:
            self._refresh_status()

    def _run_action(self, plugin_id, label, button):
        button.setEnabled(False)
        self._running_button = button
        self.action_status.setText(self.text.action_running)
        # on_done runs on the action's thread; the signal hands the result to the UI thread.
        self.manager.run_action(plugin_id, label, lambda message, ok: self.action_finished.emit(message, ok))

    def _action_done(self, message, ok):
        self._running_button.setEnabled(True)
        self.action_status.setText(message if ok else self.text.action_failed.format(error=message))

    def _open_folder(self):
        self.manager.plugins_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.manager.plugins_dir)))

    def _accept(self):
        self.config.enable_plugins = self.enable_check.isChecked()
        self.config.disabled_plugins = [
            plugin_id for plugin_id, item in self._checks.items() if item.checkState() != Qt.Checked
        ]
        self.config.save_config()
        QMessageBox.information(self, self.text.title, self.text.restart_required)
        self.accept()
