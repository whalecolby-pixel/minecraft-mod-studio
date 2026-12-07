def test_painter_draws_fills_undoes_and_saves(tmp_path):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication

    from modstudio.core import pixel_art
    from modstudio.ui.texture_painter import TexturePainter

    app = QApplication.instance() or QApplication([])
    painter = TexturePainter()
    painter.resize(940, 680)
    painter.show()
    app.processEvents()
    canvas = painter.canvas
    c, o = canvas.cell(), canvas.origin()

    def at(x, y):
        return QPoint(o.x() + x * c + c // 2, o.y() + y * c + c // 2)

    painter.set_color(QColor("#3fa34d"))
    canvas.remember()
    canvas._apply(at(1, 2), Qt.LeftButton)
    assert canvas.image.pixelColor(1, 2).name() == "#3fa34d"
    canvas.tool = "fill"
    painter.set_color(QColor("#ffd34f"))
    canvas.remember()
    canvas._apply(at(10, 10), Qt.LeftButton)
    assert canvas.image.pixelColor(15, 15).name() == "#ffd34f"
    assert canvas.image.pixelColor(1, 2).name() == "#3fa34d"  # fill stops at other colours
    canvas.undo()
    assert canvas.image.pixelColor(15, 15).alpha() == 0
    canvas.mirror = True
    canvas.tool = "pencil"
    canvas._apply(at(0, 0), Qt.LeftButton)
    assert canvas.image.pixelColor(15, 0).name() == "#ffd34f"
    out = tmp_path / "t.png"
    painter.save_to(out)
    assert QImage(str(out)).pixelColor(1, 2).name() == "#3fa34d"
    pixels = pixel_art.decode_png(out.read_bytes()) if out.read_bytes()[25] in (2, 6) else None
    assert pixels is None or pixels[2][1][:3] == (0x3f, 0xa3, 0x4d)
    painter.close()
