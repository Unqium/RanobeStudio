"""The small light over the palm, drawn in the coordinate system of moon.jpg.
The wing roots stay attached to the thorax in both the open and folded pose.
"""

from math import cos, pi, radians, sin

from appearance import gradient, halo
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QImage,
    QColor,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)


def radial(x, y, r, *stops):
    g = QRadialGradient(x, y, r)
    for k, color in stops:
        g.setColorAt(k, QColor(color))
    return g


def curve(points):
    path = QPainterPath(QPointF(*points[0]))
    for pt in points[1:]:
        if len(pt) == 6:
            path.cubicTo(*pt)
        elif len(pt) == 4:
            path.quadTo(*pt)
        else:
            path.lineTo(*pt)
    return path


def outline(p, points, fill):
    path = curve(points)
    path.closeSubpath()
    p.fillPath(path, QColor(fill) if isinstance(fill, str) else fill)


def line(p, points, tint, width):
    p.strokePath(
        curve(points),
        QPen(QColor(tint), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap),
    )


# The asymmetry here is intentional: the left wing of the painted cicada
# is closer to the viewer. The resting pose uses the same 25 degree tilt.
def body(p):
    gold = gradient(-10, -5, 9, 3, (0, "#ecda73"), (0.45, "#fff8c6"), (1, "#e7d36b"))
    outline(
        p,
        [
            (-10, -13),
            (-10, -18, -9, -22, -5.7, -23),
            (-5.4, -25, -4, -24, -3, -23.9),
            (0, -24.4, 1, -23.6),
            (5, -24, 5.8, -19, 6.6, -14),
            (9, -8, 10, 5, 6.1, 11.7),
            (4.8, 16, 1.3, 21, -1.2, 24.8),
            (-7, 19, -12, 13, -12, 4),
            (-12, -7, -10, -13),
        ],
        gold,
    )
    jade_tail(p)
    for side in (-1, 1):
        p.save()
        p.translate(-1.6, -14)
        p.scale(side, 1)
        outline(
            p,
            [(7.2, 1.5), (10, -2, 11.5, -5, 10.4, -11.7), (12.8, -7, 11.5, -0.5, 8, 2)],
            gold,
        )
        p.restore()
    line(p, [(-9, -16), (-1, -18, 6, -16)], "#45fffbe0", 0.33)
    outline(p, [(-2.2, -17), (-3, -8, -1, 2), (0.4, -6, -2.2, -17)], "#84fffde2")


def wing_path(near, back):
    if back:
        tip = (9.4, 30.5) if near else (4.7, 30.6)
        return [(0, 0), (7, 5, 13, 16, *tip), (4, 25, -5, 23, -6, 9), (-5, 1, 0, 0)]
    tip = (19.8, 26.8) if near else (18.9, 26.1)
    return [
        (-2, -0.4),
        (7, 2, 13, 6.5, 15.2, 12.6),
        (18.9, 20, *tip),
        (12, 25.9, 2, 19.5, -3, 12.3),
        (-7, 6, -5, 1, -2, -0.4),
    ]


def jade_tail(p):
    outline(
        p,
        [(-6.3, 1), (-6, 10, -4, 18, -1.2, 24.3), (2, 19, 3, 7, 2.5, 2)],
        gradient(
            -1, 4, -1, 24, (0, "#00dfff89"), (0.78, "#409be88e"), (1, "#60baffaf")
        ),
    )


def jade_wing(p, near, back):
    # The same colour remains when the fine tracery fades with distance.
    tint = gradient(
        0,
        3,
        10 if back else 17,
        26,
        (0, "#00cdf69d"),
        (0.35, "#10daff95"),
        (0.69, "#709de799"),
        (0.89, "#9c70dfa0"),
        (1, "#4ddffff1"),
    )
    outline(p, wing_path(near, back), tint)


def resting_jade():
    # Only the reflected colour and two tiny highlights are overlaid.
    # The silhouette and soft aureole still come from the painting.
    pix = QPixmap(256, 256)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(128, 128)
    p.scale(4, 4)
    p.rotate(25)
    jade_tail(p)
    for back in (True, False):
        for side in (-1, 1):
            p.save()
            p.translate(-9 if side < 0 else 6, -13.6)
            p.scale(side, 1)
            jade_wing(p, side < 0, back)
            if not back:
                halo(p, 13, 17.4, 4.7, "#b0ffca", 91)
                halo(p, 13, 17.4, 1.65, "#f1fff0", 145)
            p.restore()
    p.end()
    return pix.scaledToWidth(64, Qt.TransformationMode.SmoothTransformation)


def wing(p, near, back):
    if back:
        film = gradient(-4, 0, 9, 32, (0, "#fff4b1"), (1, "#e7d475"))
    else:
        film = gradient(
            0,
            0,
            16,
            27,
            (0, "#fffad1"),
            (0.34, "#f8eb9e"),
            (0.72, "#f6e68a"),
            (1, "#ebd97b"),
        )
    outline(p, wing_path(near, back), film)
    jade_wing(p, near, back)


def shell_detail(p):
    # The eyes sit just outside the curved crown, with the same warm
    # reflection on both sides. All highlights are local to the shell.
    for side in (-1, 1):
        p.save()
        p.translate(-1.6, -14)
        p.scale(side, 1)
        line(p, [(2.8, -9.1), (3.4, -11.9, 6.4, -13.1, 7.8, -14.2)], "#efefda7a", 0.44)
        line(p, [(7.6, 1.1), (10.4, -2.6, 11.6, -5.3, 10.4, -11.6)], "#e8fffcec", 0.31)
        line(p, [(9.9, -3.4), (10.75, -3.8)], "#87ab7427", 0.48)
        eye = [
            (3.9, -9.2),
            (5.0, -10.6, 7.8, -8.7, 7.3, -6.4),
            (6.2, -5.6, 3.5, -7.7, 3.9, -9.2),
        ]
        outline(
            p,
            eye,
            radial(5.65, -8.9, 2.8, (0, "#ffe495"), (0.57, "#ce8e34"), (1, "#f5cf66")),
        )
        line(p, [(3.8, -9.2), (3.6, -7.4, 6.1, -5.4, 7.4, -6.4)], "#fffff8c9", 0.37)
        line(p, [(4.8, -8.94), (5.3, -9.23, 5.7, -8.87)], "#fffffff2", 0.57)
        outline(
            p,
            [
                (7.6, -4.8),
                (5.5, -2, 5.6, 1.3, 4.2, 3.8),
                (7.7, 2.5, 8.8, -1, 7.6, -4.8),
            ],
            "#4ac78328",
        )
        line(p, [(7.3, -4.7), (6.1, -3.3, 6.0, -1.7, 6.3, -0.4)], "#aafffdeb", 0.51)
        p.restore()
    for y, width, sag in [
        (-20.1, 5.3, -3.1),
        (-15.3, 7.15, -2.7),
        (-12.7, 6.9, -2.3),
        (-4.2, 6.3, 2.4),
    ]:
        path = [(-1.6 - width, y), (-1.6, y + sag, -1.6 + width, y)]
        line(p, path, "#50c6892d", 0.62)
        line(
            p,
            [(-1.6 - width, y + 0.4), (-1.6, y + sag + 0.46, -1.6 + width, y + 0.4)],
            "#d6fffde6",
            0.39,
        )
    outline(
        p,
        [
            (-2.2, -23.6),
            (-3.2, -22, -2.2, -20.4, -1.55, -20.2),
            (-0.4, -21.6, -0.36, -23.4, -2.2, -23.6),
        ],
        "#c2fffbea",
    )
    outline(
        p,
        [
            (-6.9, -12),
            (-3.2, -14, 2, -13, 4.2, -12),
            (2, -9, -0.3, -5, -1.5, -0.4),
            (-3.4, -6, -5.7, -10, -6.9, -12),
        ],
        gradient(
            -6, -9, 3, -11, (0, "#81de9f36"), (0.57, "#6fffffda"), (1, "#9fda9d39")
        ),
    )
    line(p, [(-1.8, -13.1), (-1.1, -10, -2.4, -6.3, -1.5, -0.5)], "#eeffffed", 0.63)
    # Nested plates narrow towards the tail, under the hindwings.
    for i, width in enumerate((9, 8.5, 7.7, 6.55, 4.65, 2.55)):
        y = 2.7 + 3.54 * i
        x = -1.24
        outline(
            p,
            [
                (x - width, y),
                (x, y + 3.3, x + width, y),
                (x + width * 0.75, y + 2.6, x, y + 3.05),
                (x - width * 0.7, y + 2.4, x - width, y),
            ],
            gradient(
                x - width,
                y,
                x + width,
                y,
                (0, "#9bbe7827"),
                (0.53, "#3dd79929"),
                (1, "#91b46e20"),
            ),
        )
        line(
            p,
            [(x - width * 0.9, y + 0.3), (x, y + 3.6, x + width * 0.9, y + 0.3)],
            "#c4fffde6",
            0.42,
        )
    outline(
        p,
        [(-3.9, 3), (-1.3, 8, -2.4, 18, -1.2, 23.7), (0.4, 16, -0.6, 7, -0.7, 2)],
        "#64fffef1",
    )


def wing_detail(p, near, back):
    # Raised veins separate translucent cells. Clip them to the exact
    # membrane used by the base layer, including the shorter far wing.
    edge = wing_path(near, back)
    p.setClipPath(curve(edge))
    p.fillRect(
        QRectF(-6, -1, 30, 34),
        radial(
            1,
            3,
            20,
            (0, "#52c98829"),
            (0.24, "#20e7b243"),
            (0.64, "#32fffef4"),
            (1, "#08d99924"),
        ),
    )
    if back:
        tip = edge[1][-2:]
        outline(
            p,
            [(0, 0), (11, 6, 12, 16, tip[0], tip[1]), (2, 20, -7, 16, 0, 0)],
            gradient(
                0, 0, 5, 28, (0, "#95b9741d"), (0.61, "#53cc8a24"), (1, "#05fffbd5")
            ),
        )
        paths = [
            [(0, 0), (-2, 10, 1, 18, *tip)],
            [(0, 1), (4, 11, 8, 19, *tip)],
            [(0, 12), (1, 15, 4, 16), (5, 18, 6, 21)],
            [(4, 16), (6, 15, 7, 10)],
        ]
    else:
        paths = [
            [(0, 0), (8.2, 5.1, 14.4, 14.1, 18.9, 25.9)],
            [
                (0, 0),
                (3.1, 5, 3.9, 14.3, 12, 19.1),
                (13.7, 21.3, 15.4, 24.3, 19.7, 26.8),
            ],
            [(-1, 0), (-1, 7, 1.7, 13.3, 6.4, 19.2), (8.1, 21.5, 10, 22.4, 13.4, 24.8)],
            [(3.2, 7.3), (5.6, 10.4, 9.3, 10.1), (12.4, 10.1, 14.7, 11.3)],
            [(6.6, 15.0), (7.2, 12.1, 9.3, 10.1), (10.1, 7, 9.4, 5.1)],
            [(6.45, 19.2), (7.65, 17.4, 9.4, 17.35), (11.3, 17.2, 13.65, 16.3)],
            [(12, 19.1), (13.15, 17.9, 13.65, 16.3), (14.6, 15.9, 16.9, 15.8)],
            [(14.3, 22.4), (14.2, 23.5, 14.8, 25.1)],
        ]
        outline(
            p,
            [
                (0, 0),
                (8.2, 5.1, 14.4, 14.1, 18.9, 25.9),
                (16, 19, 16, 12, 11, 7),
                (8, 4, 5, 2, 0, 0),
            ],
            gradient(
                1, 2, 17, 23, (0, "#3cba7720"), (0.43, "#92cd8a29"), (1, "#29ffefa0")
            ),
        )
        outline(
            p,
            [(0, 0), (-0.4, 7, 3, 14, 6.4, 19.2), (-0.8, 14, -4, 9, 0, 0)],
            "#66d29a37",
        )
        outline(
            p,
            [
                (3.2, 7.3),
                (5.6, 10.4, 9.3, 10.1),
                (6.9, 12.6, 6.6, 15.0),
                (4.5, 12, 3.2, 7.3),
            ],
            "#aaffffe8",
        )
        outline(
            p,
            [
                (6.45, 19.2),
                (7.65, 17.4, 9.4, 17.35),
                (11.2, 19.2, 13.1, 24.8),
                (8, 21, 6.45, 19.2),
            ],
            "#6099bb55",
        )
        outline(
            p,
            [
                (13.65, 16.3),
                (14.6, 15.9, 16.9, 15.8),
                (18, 20, 19, 25),
                (16.3, 20, 13.65, 16.3),
            ],
            "#b1dcffe5",
        )
        line(
            p,
            [(0.5, 1.35), (7.3, 4.4, 12.1, 7.4, 14.8, 12.9), (17.3, 18.4, 19.2, 25.5)],
            "#befffde5",
            0.65,
        )
    for i, path in enumerate(paths):
        w = 0.52 if i < 3 else 0.32
        p.save()
        p.translate(-0.28, 0.25)
        line(p, path, "#54b37522", w * 1.76)
        p.restore()
        line(p, path, "#dbffffed", w)
    line(p, edge, "#f2fffce1", 0.91)
    if not back:
        for x, y, r in [
            (9.3, 10.1, 0.69),
            (13.65, 16.3, 0.57),
            (6.4, 19.2, 0.37),
            (12.3, 13.5, 0.26),
            (4.1, 11.7, 0.25),
            (5.3, 12.7, 0.26),
            (15.1, 20.8, 0.34),
        ]:
            outline(
                p,
                [
                    (x, y - r * 1.6),
                    (x + 0.35 * r, y - 0.3 * r, x + 1.4 * r, y),
                    (x + 0.3 * r, y + 0.4 * r, x, y + 1.7 * r),
                    (x - 0.4 * r, y + 0.23 * r, x - r * 1.3, y),
                    (x - 0.3 * r, y - 0.33 * r, x, y - r * 1.6),
                ],
                "#fffffff9",
            )


def sprite(draw):
    pix = QPixmap(384, 384)
    pix.fill(Qt.GlobalColor.transparent)
    q = QPainter(pix)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.translate(192, 192)
    q.scale(5.5, 5.5)
    draw(q)
    q.end()
    return pix


def detail_sprite(draw):
    # Prefilter the fine tracery once to limit flicker during slow rotations.
    return sprite(draw).scaledToWidth(252, Qt.TransformationMode.SmoothTransformation)


def aura():
    # A diffused ring with no hard border. Keep the outside pure black.
    pic = QPixmap(540, 540)
    pic.fill(Qt.GlobalColor.transparent)
    p = QPainter(pic)
    p.fillRect(
        pic.rect(),
        radial(
            270,
            270,
            270,
            (0, "#64ffea9b"),
            (0.18, "#46ffe388"),
            (0.32, "#36ffecac"),
            (0.43, "#42ffe795"),
            (0.49, "#60ffeba1"),
            (0.53, "#72fff3b1"),
            (0.57, "#60ffeba1"),
            (0.64, "#33ffe998"),
            (0.74, "#11ffdc74"),
            (0.9, "#03ffcf75"),
            (1, "#00ffd477"),
        ),
    )
    p.end()
    return pic


def trimmed(pix):
    # Bound each rotating texture by its actual ink, retaining a transparent
    # bilinear filter border and exactly the same hinge coordinates.
    from PIL import Image

    image = pix.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    width = image.width()
    bounds = Image.frombytes(
        "RGBA", (width, width), image.constBits().asstring(image.sizeInBytes())
    ).getbbox()
    x, y, r, b = bounds
    part = pix.copy(x - 2, y - 2, r - x + 4, b - y + 4)
    scale = 384 / (5.5 * width)
    return (
        QRectF(
            (x - 2 - width / 2) * scale,
            (y - 2 - width / 2) * scale,
            part.width() * scale,
            part.height() * scale,
        ),
        part,
        QRectF(part.rect()),
    )


class Cicada:
    def __init__(self):
        self.body = sprite(body)
        self.shell = detail_sprite(shell_detail)
        self.wings = {}
        self.membranes = {}
        for near in (True, False):
            for back in (True, False):
                self.wings[near, back] = sprite(lambda p, n=near, b=back: wing(p, n, b))
                self.membranes[near, back] = detail_sprite(
                    lambda p, n=near, b=back: wing_detail(p, n, b)
                )
        self.cut_body = trimmed(self.body)
        self.cut_shell = trimmed(self.shell)
        self.cut_wings = {k: trimmed(v) for k, v in self.wings.items()}
        self.cut_membranes = {k: trimmed(v) for k, v in self.membranes.items()}
        self.aura = aura()
        self.sheen = curve([(0, 0), (8.2, 5.1, 14.4, 14.1, 18.9, 25.9)])
        self.reflection = QPixmap(96, 96)
        self.reflection.fill(Qt.GlobalColor.transparent)
        p = QPainter(self.reflection)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        halo(p, 48, 48, 48, "#68ffbb", 116)
        halo(p, 48, 48, 26, "#b6ffda", 177)
        outline(
            p,
            [
                (48, 24),
                (49, 47, 63, 48),
                (49, 49, 48, 72),
                (47, 49, 33, 48),
                (47, 47, 48, 24),
            ],
            "#e5fffffa",
        )
        p.end()
        self.gleam = QPixmap(100, 100)
        self.gleam.fill(Qt.GlobalColor.transparent)
        p = QPainter(self.gleam)
        halo(p, 50, 50, 50, "#fff4c2", 28)
        halo(p, 50, 50, 29, "#fff7b2", 47)
        halo(p, 50, 50, 12, "#fffdd1", 100)
        p.end()

    def miniature(self, clock):
        # The toolbar insect is at most 24 logical pixels high. Supersample
        # each wing pose once, then reuse it across all four workspaces.
        if not hasattr(self, "small"):
            self.small = {}
        i = round(clock * 3.65 * 48) % 48
        if i not in self.small:
            frame = QPixmap(188, 188)
            frame.fill(Qt.GlobalColor.transparent)
            q = QPainter(frame)
            q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            q.translate(94, 94)
            q.scale(2, 2)
            self.paint(q, 0, 0.49, 2 * pi * i / 48, 4, 70, 0.6, 1, 0.1, with_aura=False)
            q.end()
            self.small[i] = frame.scaledToWidth(
                60, Qt.TransformationMode.SmoothTransformation
            )
        return self.small[i]

    def paint(
        self, p, clock, spread, beat, bank, yaw, light, alpha, detail, *, with_aura=True
    ):
        p.save()
        if with_aura:
            p.setOpacity(alpha * (0.62 + light * 0.32 + 0.052 * sin(clock * 1.85)))
            r = 111 + 1.6 * sin(clock * 1.85) + 4 * light
            p.drawPixmap(
                QRectF(-r, -r, 2 * r, 2 * r), self.aura, QRectF(self.aura.rect())
            )
            # Glints travel a few degrees along the changing rim. The centre
            # and local halo are carried by the same pose as the body.
            for i in range(3):
                phi = 0.63 + 2 * pi * i / 3 + 0.26 * sin(clock * 1.65 + i)
                a = (0.5 + 0.5 * cos(clock * 2.15 + i * 2.1)) ** 3
                p.setOpacity(alpha * (0.24 + 0.4 * light) * a)
                x, y = r * 0.52 * cos(phi), r * 0.52 * sin(phi)
                p.drawPixmap(
                    QRectF(x - 13, y - 13, 26, 26),
                    self.gleam,
                    QRectF(self.gleam.rect()),
                )
            # Opposed pairs rotate about their own hinge, with a slight lag
            # and a reduced stroke for the smaller hindwings.
        p.setOpacity(alpha)
        p.rotate(yaw)
        p.scale(cos(radians(bank * 0.72)), 1)
        p.drawPixmap(*self.cut_body)
        # Only the close-up needs the fine lines. Dissolve them continuously
        # as the cicada recedes, before they can shimmer at subpixel scale.
        if detail > 0:
            p.setOpacity(alpha * detail)
            p.drawPixmap(*self.cut_shell)
        for back in (True, False):
            for side in (-1, 1):
                p.save()
                p.translate(-9 if side < 0 else 6, -13.6)
                p.scale(side, 1)
                roll = side * sin(radians(bank))
                phase = beat - (0.48 if back else 0) + roll * 0.21
                # A bank shortens the inside stroke. The leading edge
                # opens first and the joint follows through on recovery.
                sweep = sin(phase) + 0.105 * sin(2 * phase - 0.42)
                angle = (32 if back else 51) * spread
                angle += (
                    (13 if back else 18.5) * sweep * (1 + 0.17 * roll) + roll * 9
                ) * spread
                p.rotate(-angle)
                elevation = (1 - cos(phase)) * 0.5
                p.shear(sin(phase + 0.3) * 0.10 * spread, 0)
                p.scale(
                    1 - 0.075 * roll * spread,
                    1 - ((0.39 if back else 0.47) * elevation + 0.18 * roll) * spread,
                )
                # The thin trailing membranes lag behind the leading edges.
                p.setOpacity(
                    alpha
                    * (
                        1
                        - spread
                        * (
                            elevation * (0.26 if back else 0.14)
                            + 0.09 * cos(phase) ** 2
                        )
                    )
                )
                p.drawPixmap(*self.cut_wings[side < 0, back])
                if detail > 0:
                    p.setOpacity(p.opacity() * detail)
                    p.drawPixmap(*self.cut_membranes[side < 0, back])
                if not back:
                    travel = 0.55 + 0.41 * sin(clock * 2.9 + side * 0.58 + roll * 0.4)
                    pt = self.sheen.pointAtPercent(travel)
                    glint = (
                        0.58 + 0.24 * light + 0.16 * cos(phase) * spread + 0.13 * roll
                    )
                    p.setOpacity(alpha * detail * glint * sin(travel * pi))
                    p.drawPixmap(
                        QRectF(pt.x() - 6, pt.y() - 6, 12, 12),
                        self.reflection,
                        QRectF(self.reflection.rect()),
                    )
                p.restore()
        p.restore()
