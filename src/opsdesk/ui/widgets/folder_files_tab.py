"""Pestaña genérica para ver y borrar los archivos de una carpeta.

Se usa para las pestañas «Errores» y «Auditoría» que no tenían opciones de
borrado. Solo borra archivos que estén directamente dentro de la carpeta
(nunca subcarpetas ni accesos directos) y siempre pide confirmación.

Uso en una página:

    add_folder_tab(self, self.tabs, "Errores", lambda: load_config().error_dir)
    ...
    refresh_folder_tabs(self)            # al comienzo de refresh_status()
    set_folder_tabs_busy(self, active)   # en set_execution_active()
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


def list_folder_files(directory, suffixes=None) -> list[Path]:
    directory = Path(directory)
    if not directory.is_dir():
        return []
    files = []
    for path in directory.iterdir():
        try:
            if path.is_symlink() or not path.is_file() or path.name.startswith("~$"):
                continue
        except OSError:
            continue
        if suffixes and path.suffix.lower() not in suffixes:
            continue
        files.append(path)
    return sorted(files, key=lambda p: (p.stat().st_mtime, p.name.lower()), reverse=True)


def delete_folder_file(path, directory) -> str:
    """'deleted', 'missing', 'invalid' o 'error'."""
    path = Path(path)
    try:
        if path.parent.resolve() != Path(directory).resolve() or path.is_symlink():
            return "invalid"
        if not path.exists():
            return "missing"
        if not path.is_file():
            return "invalid"
        path.unlink()
        return "deleted"
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "error"


def _size_text(size):
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size / 1024 / 1024:.1f} MB"


class FolderFilesTab(QWidget):
    count_changed = Signal(int)

    def __init__(self, title, directory_fn, suffixes=None, description="", parent=None):
        super().__init__(parent)
        self.title = title
        self.directory_fn = directory_fn
        self.suffixes = {s.lower() for s in suffixes} if suffixes else None
        self.busy = False

        layout = QVBoxLayout(self)
        self.label = QLabel("")
        self.label.setStyleSheet("color: gray;")
        layout.addWidget(self.label)
        if description:
            note = QLabel(description)
            note.setWordWrap(True)
            note.setStyleSheet("color: gray;")
            layout.addWidget(note)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Archivo", "Fecha", "Tamaño"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setToolTip("Usa Ctrl o Mayús para seleccionar varios archivos.")
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self.update_buttons)
        self.table.itemDoubleClicked.connect(lambda *_: self.open_selected())
        layout.addWidget(self.table)

        buttons = QHBoxLayout()
        self.open_button = QPushButton("Abrir")
        self.delete_button = QPushButton("Eliminar seleccionados")
        self.clean_button = QPushButton(f"Limpiar {title.lower()}")
        self.refresh_button = QPushButton("Actualizar")
        self.open_button.clicked.connect(self.open_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.clean_button.clicked.connect(self.clean_all)
        self.refresh_button.clicked.connect(self.refresh)
        for button in (self.open_button, self.delete_button, self.clean_button, self.refresh_button):
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.update_buttons()

    def directory(self):
        return Path(self.directory_fn())

    def refresh(self):
        try:
            files = list_folder_files(self.directory(), self.suffixes)
        except Exception as exc:
            print(f"No se pudo leer {self.title}: {exc}")
            files = []
            self.label.setText("No disponible")
        else:
            self.label.setText(f"{len(files)} archivos")
        self.table.setRowCount(0)
        for path in files:
            row = self.table.rowCount()
            self.table.insertRow(row)
            item = QTableWidgetItem(path.name)
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setToolTip(str(path))
            self.table.setItem(row, 0, item)
            stat = path.stat()
            self.table.setItem(
                row, 1, QTableWidgetItem(datetime.fromtimestamp(stat.st_mtime).strftime("%d-%m-%Y %H:%M"))
            )
            self.table.setItem(row, 2, QTableWidgetItem(_size_text(stat.st_size)))
        self.update_buttons()
        self.count_changed.emit(len(files))
        return len(files)

    def set_busy(self, busy):
        self.busy = bool(busy)
        self.update_buttons()

    def selected_paths(self):
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        return [Path(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)) for row in rows]

    def update_buttons(self):
        selected = len(self.table.selectionModel().selectedRows())
        self.open_button.setEnabled(selected == 1)
        self.delete_button.setEnabled(selected > 0 and not self.busy)
        self.delete_button.setText(
            f"Eliminar seleccionados ({selected})" if selected > 1 else "Eliminar seleccionados"
        )
        self.clean_button.setEnabled(self.table.rowCount() > 0 and not self.busy)

    def open_selected(self):
        paths = self.selected_paths()
        if len(paths) != 1:
            return
        if not paths[0].exists():
            QMessageBox.information(self, self.title, "El archivo ya no existe.")
            self.refresh()
            return
        try:
            os.startfile(str(paths[0]))  # type: ignore[attr-defined]
        except Exception as exc:
            QMessageBox.warning(self, self.title, f"No fue posible abrir el archivo.\n\n{exc}")

    def confirm(self, heading, files):
        names = "\n".join(path.name for path in files[:10])
        if len(files) > 10:
            names += f"\n… y {len(files) - 10} más"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(heading)
        box.setText(
            f"Se eliminarán {len(files)} archivos de {self.title}:\n\n{names}\n\n"
            "El historial de ejecuciones se conserva.\n\n¿Deseas continuar?"
        )
        cancel = box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        accept = box.addButton("Eliminar", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is accept

    def delete_files(self, heading, files):
        if not files or self.busy or not self.confirm(heading, files):
            return
        directory = self.directory()
        deleted = failed = 0
        for path in files:
            status = delete_folder_file(path, directory)
            if status == "deleted":
                deleted += 1
            elif status != "missing":
                failed += 1
        self.refresh()
        if failed:
            QMessageBox.warning(
                self, heading,
                f"Se eliminaron {deleted} archivos.\n{failed} no pudieron eliminarse; "
                "comprueba que no estén abiertos.",
            )
        else:
            QMessageBox.information(self, heading, f"Se eliminaron {deleted} archivos.")

    def delete_selected(self):
        self.delete_files(f"Eliminar de {self.title}", self.selected_paths())

    def clean_all(self):
        self.delete_files(
            f"Limpiar {self.title.lower()}",
            list_folder_files(self.directory(), self.suffixes),
        )


def add_folder_tab(page, tabs, title, directory_fn, suffixes=None, description=""):
    tab = FolderFilesTab(title, directory_fn, suffixes, description, parent=page)
    index = tabs.addTab(tab, f"{title} (0)")
    tab.count_changed.connect(lambda count, i=index: tabs.setTabText(i, f"{title} ({count})"))
    if not hasattr(page, "folder_tabs"):
        page.folder_tabs = []
    page.folder_tabs.append(tab)
    return tab


def refresh_folder_tabs(page):
    for tab in getattr(page, "folder_tabs", []):
        tab.refresh()


def set_folder_tabs_busy(page, busy):
    for tab in getattr(page, "folder_tabs", []):
        tab.set_busy(busy)


class DeleteButtons:
    """Agrega «Eliminar seleccionadas» y «Limpiar …» a una tabla existente.

    La tabla debe guardar la ruta del archivo en la columna 0
    (Qt.ItemDataRole.UserRole), como hacen las pestañas de Auditoría.
    """

    def __init__(self, page, table, buttons_layout, title, directory_fn,
                 suffixes=None, refresh_fn=None, clean_text=None, insert_at=1,
                 delete_text="Eliminar seleccionadas", with_delete=True, with_clean=True,
                 multi=True):
        self.page = page
        self.table = table
        self.title = title
        self.directory_fn = directory_fn
        self.suffixes = {s.lower() for s in suffixes} if suffixes else None
        self.refresh_fn = refresh_fn
        self.delete_text = delete_text
        self.busy = False
        if multi:
            table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            table.setToolTip("Usa Ctrl o Mayús para seleccionar varios archivos.")
        self.delete_button = QPushButton(delete_text)
        self.clean_button = QPushButton(clean_text or f"Limpiar {title.lower()}")
        position = insert_at
        for button, wanted in ((self.delete_button, with_delete), (self.clean_button, with_clean)):
            if wanted:
                buttons_layout.insertWidget(position, button)
                position += 1
            else:
                button.setParent(page)
                button.hide()
        self.delete_button.clicked.connect(self.delete_selected)
        self.clean_button.clicked.connect(self.clean_all)
        table.itemSelectionChanged.connect(self.update_buttons)
        table.model().rowsInserted.connect(lambda *_: self.update_buttons())
        table.model().rowsRemoved.connect(lambda *_: self.update_buttons())
        if not hasattr(page, "folder_tabs"):
            page.folder_tabs = []
        page.folder_tabs.append(self)
        self.update_buttons()

    def refresh(self):
        self.update_buttons()

    def set_busy(self, busy):
        self.busy = bool(busy)
        self.update_buttons()

    def selected_paths(self):
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        paths = []
        for row in rows:
            item = self.table.item(row, 0)
            if item and item.data(Qt.ItemDataRole.UserRole):
                paths.append(Path(item.data(Qt.ItemDataRole.UserRole)))
        return paths

    def update_buttons(self):
        selected = len(self.table.selectionModel().selectedRows())
        self.delete_button.setEnabled(selected > 0 and not self.busy)
        self.delete_button.setText(
            f"{self.delete_text} ({selected})" if selected > 1 else self.delete_text
        )
        self.clean_button.setEnabled(self.table.rowCount() > 0 and not self.busy)

    def _run(self, heading, files):
        if not files or self.busy:
            return
        names = "\n".join(path.name for path in files[:10])
        if len(files) > 10:
            names += f"\n… y {len(files) - 10} más"
        box = QMessageBox(self.page)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(heading)
        box.setText(
            f"Se eliminarán {len(files)} archivos de {self.title}:\n\n{names}\n\n"
            "El historial de ejecuciones se conserva.\n\n¿Deseas continuar?"
        )
        cancel = box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        accept = box.addButton("Eliminar", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(cancel)
        box.exec()
        if box.clickedButton() is not accept:
            return
        directory = Path(self.directory_fn())
        deleted = failed = 0
        for path in files:
            status = delete_folder_file(path, directory)
            if status == "deleted":
                deleted += 1
            elif status != "missing":
                failed += 1
        if self.refresh_fn:
            self.refresh_fn()
        if failed:
            QMessageBox.warning(
                self.page, heading,
                f"Se eliminaron {deleted} archivos.\n{failed} no pudieron eliminarse; "
                "comprueba que no estén abiertos.",
            )
        else:
            QMessageBox.information(self.page, heading, f"Se eliminaron {deleted} archivos.")

    def delete_selected(self):
        self._run(f"Eliminar de {self.title}", self.selected_paths())

    def clean_all(self):
        self._run(
            self.clean_button.text(),
            list_folder_files(Path(self.directory_fn()), self.suffixes),
        )
