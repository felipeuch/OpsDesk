from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout


class ExcelDropZone(QFrame):
    files_dropped = Signal(list)

    def __init__(
        self,
        title="Arrastra tu Excel aquí",
        detail='o usa "+ Agregar Excel"',
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("excelDropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(72)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 9, 16, 9)
        layout.setSpacing(3)

        title_label = QLabel(title)
        title_label.setObjectName("dropTitle")
        detail_label = QLabel(detail)
        detail_label.setObjectName("dropDetail")
        for label in (title_label, detail_label):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                True,
            )
        layout.addWidget(title_label)
        layout.addWidget(detail_label)
        self.set_drag_active(False)

    @staticmethod
    def local_paths(mime_data):
        if not mime_data.hasUrls():
            return []
        return [
            url.toLocalFile()
            for url in mime_data.urls()
            if url.isLocalFile() and url.toLocalFile()
        ]

    @staticmethod
    def accept_copy(event):
        if event.possibleActions() & Qt.DropAction.CopyAction:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.acceptProposedAction()

    def set_drag_active(self, active):
        self.setProperty("dragActive", bool(active))
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def dragEnterEvent(self, event):
        if self.local_paths(event.mimeData()):
            self.set_drag_active(True)
            self.accept_copy(event)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self.local_paths(event.mimeData()):
            self.accept_copy(event)
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.set_drag_active(False)
        event.accept()

    def dropEvent(self, event):
        self.set_drag_active(False)
        paths = self.local_paths(event.mimeData())
        if not paths:
            event.ignore()
            return
        self.files_dropped.emit(paths)
        self.accept_copy(event)

