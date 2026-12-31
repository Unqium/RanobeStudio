"""Run against synthetic data, with private temporary storage. Never use real endpoints."""

from pathlib import Path
from statistics import median
from time import perf_counter, sleep
from zipfile import ZipFile

from downloader import main as down
from editor.book import Book
from interaction import defer
from novel_translator.engine import package_text
from panorama import SCENES, photo, lunar_disc
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QPainter, QPixmap, QShortcut
from PyQt6.QtWidgets import QMessageBox


def verify_subpixel(home):
    # Compare sprite pixels alone so that the pulsing halo cannot mask a
    # regression to whole-pixel translation. Sample twelve steps within one physical pixel.
    for layer, point, area in home.layers:
        dpr = home.devicePixelRatioF()
        sample = QPixmap(round(area.width() * dpr), round(area.height() * dpr))
        sample.setDevicePixelRatio(dpr)
        frames = set()
        for i in range(12):
            sample.fill(Qt.GlobalColor.transparent)
            painter = QPainter(sample)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            pos = point - QPointF(area.topLeft()) + QPointF(0, i / (12 * dpr))
            painter.drawPixmap(pos, layer)
            painter.end()
            image = sample.toImage()
            frames.add(hash(image.constBits().asstring(image.sizeInBytes())))
        assert len(frames) >= 10, "Subpixel animation was rounded to integer positions"


def verify_portrait(home):
    # Test the wing colour without counting the gold halo as a reflection.
    jade = home.jade.toImage()
    assert jade.pixelColor(32, 32).alpha() < 12
    for x, y in ((14, 30), (50, 43)):
        tint = jade.pixelColor(x, y)
        assert tint.alpha() > 25 and tint.green() > tint.red()

    hair = home.hair
    assert hair.cascade and hair.loose
    pivot = home.origin + QPointF(777, 643) * home.unit

    def pose(t):
        sample = QPixmap(96, 96)
        sample.fill(Qt.GlobalColor.transparent)
        p = QPainter(sample)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(QPointF(48, 48) - pivot)
        hair.paint(p, t)
        p.end()
        return sample.toImage()

    assert pose(1.7) != pose(4.5)
    assert pose(1.7) == pose(1.7)


def verify_guide(app, w, root):
    from hashlib import sha256

    import guide
    from novel_translator.terms import format_local_glossary, parse_glossary

    digests = (
        "07c9b154d1537f83ec36a4357dd5c87ca5beac0cb837925aa6fcda06a8c5dc65",
        "b9c65bf7f17c3aaf9c3d0fa35e9c06c87d99f07e4fa6e80950b807d961bea5ae",
    )
    h = w.home
    fixed = h.actions.geometry()
    for _ in range(80):
        h.follow(QPointF(1, -1), 1 / 120)
    assert 0.98 < h.depth.x() <= 1 and -0.98 > h.depth.y() >= -1
    assert h.actions.geometry() == fixed
    w.home.guide.click()
    g = w.guide
    assert g and w.index == 4 and not w.home.sparkle.isActive()
    for n in range(6):
        assert g.page == n and g.links[n].isChecked()
        app.processEvents()
        assert g.scene.isVisible() and not g.scene.grab().isNull()
        if n < 5:
            g.next.click()
    g.prev.click()
    assert g.page == 4
    for key in range(7):
        name = guide.resource(key)[1]
        dest = root / name
        guide.save_resource(key, dest)
        assert dest.read_bytes() == guide.resource(key)[2]
        if key < 2:
            assert sha256(dest.read_bytes()).hexdigest() == digests[key]
        modal = guide.Material(g, key)
        assert (
            modal.view.isReadOnly()
            and modal.view.toPlainText().strip()
            == guide.content(key).replace("\r\n", "\n").strip()
        )
        modal.deleteLater()
    assert "м. р." in format_local_glossary(parse_glossary(guide.content(5)))
    g.links[2].click()
    w.switch(0)
    assert not w.spaces and g.page == 2


def verify_transitions(w):
    # Exercise the compositor even when the automated window has no focus.
    layer = w.transitions
    assert layer.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    for direction in (1, 0, -1):
        layer.stop()
        area = w.rect()
        blank = QPixmap(
            round(area.width() * w.devicePixelRatioF()),
            round(area.height() * w.devicePixelRatioF()),
        )
        blank.fill(Qt.GlobalColor.black)
        layer.play((area, blank, direction))
        layer.prepare()
        assert layer.after and layer.direction == direction
        layer.clock.stop()
        layer.progress = 0.5
        half = layer.grab().toImage()
        assert half != layer.before.toImage() and half != layer.after.toImage()
        layer.start -= 1
        layer.advance()
        assert layer.before is None and layer.after is None and not layer.isVisible()
    assert not layer.clock.isActive()


def verify_entrance(app, w):
    from math import tau

    from entrance import DURATION, LAND, attitude, flight, wing_phase

    # Check the two bursts of faster wingbeats and the return to the art.
    def rate(t):
        return (wing_phase(t + 0.01, t + 0.01) - wing_phase(t, t)) / (0.01 * tau)

    assert 6 < rate(1.55) < 7
    assert 8 < rate(0.9) < 10 and 8 < rate(2.23) < 10
    for target in (QPointF(-0.1, -0.20), QPointF(-0.26, -0.16)):
        angles = []
        for i in range(330):
            t = i / 120
            _, k = flight(t, QPointF(), target, 1)
            yaw, bank = attitude(t, k, target, 0, 0)
            angles.append(yaw)
        assert min(angles) < -60
        assert max(abs(a - b) for a, b in zip(angles, angles[1:])) < 3
        assert abs(yaw - 25) < 0.01 and abs(bank) < 0.01

    s = w.entrance
    assert s.active and s.isVisible() and not s.playing
    assert not w.home.sparkle.isActive() and not w.tools.isVisible()
    assert s.hit(QPointF(s.width() / 2, s.height() / 2)) and not s.hit(QPointF(5, 5))
    s.timer.stop()
    first = s.grab().toImage()
    assert first.pixelColor(4, 4).value() == 0
    assert first.pixelColor(first.width() // 2, first.height() // 2).value() > 170
    s.ignite()
    s.timer.stop()
    assert s.playing
    s.elapsed = 1.77
    s.ignite()
    assert s.elapsed == 1.77
    mid = s.grab().toImage()
    center = (s.scene.goal * s.devicePixelRatioF()).toPoint()
    assert mid.pixelColor(center).green() < 140
    assert flight(LAND, QPointF(), s.scene.goal, s.height())[0] == s.scene.goal
    for t in (LAND - 0.12, LAND, LAND + 0.22, DURATION):
        s.elapsed = t
        image = s.grab().toImage()
        assert image != first
    assert image.pixelColor(center).green() > 145
    target = w.home.grab().toImage()
    rgb = image.Format.Format_RGB888
    assert image.convertToFormat(rgb) == target.convertToFormat(rgb)
    s.step()
    assert not s.active and not s.timer.isActive() and s.menu is None
    s.begin()
    w.exit_full.activated.emit()
    assert w.isFullScreen() and not s.active
    home = w.home
    target = home.grab().toImage()
    rest = home.cicada_center()
    for _ in range(60):
        home.respond(rest + QPointF(home.unit * 46, 0), 1 / 60)
    assert (
        home.attention > 0.95
        and home.turn > 0.4
        and home.cicada_center().y() < rest.y()
    )
    assert home.grab().toImage() != target
    for _ in range(60):
        home.respond(rest - QPointF(home.unit * 46, 0), 1 / 60)
    assert home.turn < -0.4
    for _ in range(110):
        home.respond(QPointF(-1000, -1000), 1 / 60)
    assert home.cicada_center() == rest and home.attention == 0
    home.respond(rest, 0.04)
    w.toggle_motion()
    assert home.attention == home.turn == 0
    s.begin()
    assert not s.active
    w.toggle_motion()
    app.processEvents()


def verify(app, w, root, start):
    app.processEvents()
    stats = {"ready_ms": round((perf_counter() - start) * 1000)}
    assert (
        w.index == 0
        and all(not photo(i).isNull() for i in SCENES)
        and not lunar_disc().isNull()
        and not app.windowIcon().isNull()
    )
    assert w.home.actions.isVisible() and not w.spaces
    assert [tab.label for tab in w.tabs] == [
        "Сборщик",
        "Публикация",
        "Редактор",
        "Загрузчик",
    ]
    assert w.home.cards[1].label == w.tabs[0].label
    verify_entrance(app, w)
    assert len(w.home.layers) == 3
    assert all(not layer.isNull() for layer, _, _ in w.home.layers)
    assert w.isFullScreen() and w.exit_full.isEnabled()
    w.exit_full.activated.emit()
    app.processEvents()
    assert not w.isFullScreen()
    verify_portrait(w.home)
    verify_subpixel(w.home)
    verify_transitions(w)
    verify_guide(app, w, root)
    w.toggle_screen()
    app.processEvents()
    assert w.isFullScreen() and w.exit_full.isEnabled()
    w.toggle_screen()
    app.processEvents()
    assert not w.isFullScreen() and not w.exit_full.isEnabled()
    assert w.home.frame and not w.home.frame.isNull()

    def wait(i):
        until = perf_counter() + 12
        while w.busy(i):
            app.processEvents()
            if isinstance(app.activeModalWidget(), QMessageBox):
                raise AssertionError(app.activeModalWidget().text())
            if perf_counter() > until:
                raise RuntimeError("timeout in module " + str(i))
            sleep(0.006)
        app.processEvents()

    w.home.toggle.click()
    assert not w.motion
    w.home.toggle.click()
    assert w.motion

    # Offline catalogue and chapter responses. Run the normal downloader and EPUB writer.
    class Local(down.Client):
        def catalog(self, link):
            rows = [dict(n=str(n), v="1", b="8", id=n * 100) for n in range(10, 18)]
            return (
                dict(
                    id=100,
                    slug="100--demo",
                    team="Тест",
                    author="Автор",
                    title="Книга",
                    cover="",
                ),
                {"8": dict(title="Тест", rows=rows)},
                "8",
            )

        def chapter(self, m, r):
            sleep(0.04)
            text = "青天。風雨。Оригинал " + r["n"]
            return dict(
                name="Начало " + r["n"],
                content=dict(
                    type="doc",
                    content=[
                        dict(type="paragraph", content=[dict(type="text", text=text)])
                    ],
                ),
                attachments=[],
            )

        def request(self, *a, **kw):
            raise AssertionError("Network calls forbidden")

    down.Client = Local
    w.home.cards[0].click()
    d = w.spaces[1]
    d.token = "down-test"
    d.opts["folder"] = str(root)
    d.url.setText("https://ranobelib.me/ru/book/100--demo?bid=8")
    d.findbtn.click()
    wait(1)
    assert d.meta and len(d.selection()) == 8
    completions = []
    d.completed.connect(lambda: completions.append(1))
    d.start.click()
    assert w.busy(1) and w.tabs[3].busy and w.home.cards[0].busy
    assert not w.tabs[0].busy
    assert w.feedback[1].phase is None
    w.tabs[0].click()
    t = w.spaces[2]
    t.completed.connect(lambda: completions.append(2))
    assert not w.home.sparkle.isActive()
    w.tabs[2].click()
    e = w.spaces[3]
    assert not e.token
    e.token = "editor-test"
    e.a.setText("10")
    calls = []
    assert defer(d, lambda: calls.append(1))
    assert w.tabs[3].pending
    wait(1)
    assert not w.tabs[3].busy
    w.tabs[3].click()
    assert calls == [1] and not w.tabs[3].pending
    d.go(2)
    d.grid.selectRow(0)
    d.configure_menu()
    assert d.selected() and d.selected()["path"], d.db.jobs()
    assert d.transfer_actions[1].isVisible()
    assert d.transfer_actions[1].text() == "Открыть в сборщике"
    band = d.grid.viewport().grab().toImage()
    y = round(band.devicePixelRatio() * 4)
    assert (
        band.pixelColor(round(band.width() * 0.06), y).red()
        > band.pixelColor(round(band.width() * 0.95), y).red() + 30
    )
    d.transfer_actions[1].trigger()
    wait(2)
    assert w.index == 2 and t.book and len(t.book.files) == 8
    from guide import content

    w.guide_btn.click()
    assert w.index == 4 and w.guide.page == 2 and t.book
    w.guide.buttons[0].click()
    assert w.index == 2 and t.prompt == content(0).strip() and t.book
    t.set_text(2, "青天 → Небо\n风雨 → Ветер и дождь", "")
    assert t.auto_timer.isActive()
    t.primary.click()
    assert t.job
    w.switch(1)
    d.transfer_actions[2].trigger()
    assert w.index == 3
    wait(3)
    wait(2)
    assert len(e.book) == 8 and e.table.rowCount() == 8
    assert t.result and t.result.count == 8
    assert completions == [1, 2]
    path = t.result.path
    raw = package_text(path, 10)
    assert "ПРОМПТ ПЕРЕВОДЧИКА" in raw and "ПРОТОКОЛ КООРДИНАТОРА" not in raw
    assert "Небо" in raw and "青天" in raw and "Ветер и дождь" in raw
    with ZipFile(path) as z:
        assert not z.testzip()
    try:
        Book(path)
    except ValueError as ex:
        assert "задание" in str(ex)
    else:
        raise AssertionError("A prompt must not be used as a Russian chapter")
    w.switch(2)
    t.navigate(1)
    wait(2)
    assert t.page_data.text == raw
    t.navigate(2)
    ru = root / "chapter_0010_ru.txt"
    ru.write_text("Небо.", encoding="utf-8")
    t.translation.setText(str(ru))
    t.validate()
    wait(2)
    assert t.checks.rowCount() == 2
    t.navigate(3)
    assert t.recent.rowCount() == 1
    from publisher.chapters import epub
    from publisher.core import Project
    from publisher.dialogs import Preview

    w.home.cards[3].click()
    u = w.spaces[5]
    assert w.index == 5 and u.isVisible() and not u.items
    from publisher.dialogs import Confirm, TokenDialog
    from PyQt6.QtWidgets import QLineEdit

    assert u.token_btn.isVisible() and u.token_btn.isEnabled() and not u.token
    entry = TokenDialog(u, False)
    entry.token.setText("Bearer sample-local")
    assert entry.token.echoMode() == QLineEdit.EchoMode.Password
    entry.apply.click()
    u.set_token(entry.value)
    assert u.token == "sample-local"
    entry.deleteLater()
    assert w.adjacent(1) == 3 and w.adjacent(-1) == 2
    u.store.configure(u.pid, Project("Тест", "100", "45", "8"))
    u.switch_project(u.pid)
    chapters = epub(Path(d.selected()["path"]))
    assert len(chapters) == 8 and chapters[0].num == "10", [
        (c.num, c.title) for c in chapters
    ]
    confirm = Confirm(u, u.project, chapters, u.token)
    assert (
        confirm.token.text() == u.token
        and confirm.token.echoMode() == QLineEdit.EchoMode.Password
    )
    confirm.reject()
    confirm.deleteLater()
    preview = Preview(u, chapters)
    preview.span.lo.setText("2")
    preview.span.hi.setText("6")
    preview.span.choose()
    preview.commit()
    assert len(preview.picked) == 5
    u.append(preview.picked)
    u.span.lo.setText("12")
    u.span.hi.setText("14")
    u.span.choose()
    assert sum(c.selected for c in u.store.load(u.pid)) == 3
    u.check.click()
    assert w.busy(5) and not u.token_btn.isEnabled()
    w.switch(2)
    wait(5)
    w.tabs[1].click()
    assert "Проверено 3" in u.info.full, u.info.full
    assert u.token_btn.isEnabled() and u.token == "sample-local"
    assert w.feedback[5].phase is None
    u.set_token("")
    u.links[1].click()
    assert u.page == 1 and not u.visible_rows
    u.links[0].click()
    assert u.grid.rowCount() == 5
    u.grid.selectRow(0)
    assert len(u.selection()) == 1 and u.remove.text().strip() == "Убрать 1"
    u.mark(lambda n: True)
    assert not u.selection() and u.remove.text().strip() == "Убрать 5"
    u.span.choose()
    assert not u.selection() and u.remove.text().strip() == "Убрать 3"
    try:
        epub(path)
    except ValueError as ex:
        assert "Сборщика" in str(ex)
    else:
        raise AssertionError("prompt EPUB in publication")
    w.switch(3)
    e.search.setText("Начало")
    e.navigate(1)
    w.switch(2)
    t.navigate(0)
    t.all.setCurrentIndex(1)
    t.start.setText("12")
    for dims in [(954, 625), (1220, 787)]:
        w.resize(*dims)
        for i in [3, 0, 4, 2, 5, 1]:
            w.switch(i)
            app.processEvents()
            assert w.size().width() <= dims[0] and w.size().height() <= dims[1]
            assert not w.grab().isNull()
    samples = []
    order = [2, 5, 3, 1]
    for i in order * 15:
        start = perf_counter()
        w.switch(i)
        app.processEvents()
        samples.append(1000 * (perf_counter() - start))
        assert w.spaces[i].isVisible()
        assert [tab.i for tab in w.tabs if tab.current] == [i]
        assert w.adjacent(1) == order[(order.index(i) + 1) % len(order)]
        assert w.adjacent(-1) == order[order.index(i) - 1]
        for idx, panel in w.spaces.items():
            assert all(
                key.isEnabled() == (i == idx) for key in panel.findChildren(QShortcut)
            )
        assert w.index == i
    assert w.spaces[1] is d and w.spaces[2] is t and w.spaces[3] is e
    assert t.start.text() == "12" and t.prompt and t.gloss and t.result is None
    assert (
        e.stack.currentIndex() == 1 and e.search.text() == "Начало" and len(e.book) == 8
    )
    assert d.token == "down-test" and e.token == "editor-test" and d.page == 2
    stats.update(
        switch_ms=round(median(samples), 2),
        max_ms=round(max(samples), 2),
        switches=len(samples),
    )
    # Closing during a background operation must wait for its thread.
    import studio

    original = studio.message
    try:
        studio.message = lambda *args: 1
        t.run("Проверка", lambda worker: worker.stop.wait(2), lambda result: None)
        assert w.busy(2)
        w.close()
        assert w.closing
        wait(2)
        app.processEvents()
    finally:
        studio.message = original
    assert not w.isVisible()
    assert "editor-test" not in e.cfgfile.read_text("utf8")
    return stats
