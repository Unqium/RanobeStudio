"""Light receivers in the coordinate system of the 1440 × 1920 portrait."""

from math import cos, sin, hypot
from random import Random

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QRadialGradient,
)


def outline(start, *segments):
    path = QPainterPath()
    path.moveTo(*start)
    for segment in segments:
        if len(segment) == 2:
            path.lineTo(*segment)
        else:
            path.cubicTo(*segment)
    path.closeSubpath()
    return path


def falloff(x, y, radius, rgb, brightness):
    g = QRadialGradient(x, y, radius)
    for at, f in ((0, 1), (0.29, 0.79), (0.62, 0.27), (0.86, 0.045), (1, 0)):
        g.setColorAt(at, QColor(*rgb, round(min(255, brightness) * f)))
    return g


class Reflections:
    def __init__(self):
        # The palm is already sunlit. Keep the much cooler specular component
        # on the raised fingers, leaving the creases and the cuff in shadow.
        # A low-resolution light buffer diffuses the edge of each receiver
        # without blurring the painting, the insect or the animated hair.
        self.bounds = QRectF(700, 300, 450, 460)
        self.light = QPixmap(135, 138)
        self.hand = outline(
            (922, 616),
            (943, 604, 968, 586, 981, 588),
            (996, 592),
            (1013, 571),
            (1017, 575, 1021, 582, 1010, 595),
            (1023, 592, 1067, 553, 1068, 563),
            (1068, 566),
            (1083, 555, 1086, 568, 1067, 579),
            (1089, 568, 1060, 589, 1057, 593),
            (1069, 587, 1058, 600, 1039, 613),
            (1030, 615),
            (997, 604),
            (990, 607),
            (980, 601),
            (966, 609),
            (949, 620),
        )
        self.fingers = outline(
            (1011, 596),
            (1030, 586, 1066, 556, 1067, 563),
            (1064, 568, 1047, 577, 1039, 585),
            (1078, 563),
            (1072, 574, 1048, 587, 1031, 601),
            (1056, 581),
            (1030, 594),
            (1017, 600),
        )
        self.silk = outline(
            (942, 623),
            (963, 617),
            (982, 601),
            (1000, 605),
            (1039, 615),
            (1074, 640),
            (1081, 642),
            (1056, 675),
            (1040, 712),
            (955, 682),
        )
        self.trim = outline(
            (983, 602),
            (1039, 615),
            (1078, 643),
            (1059, 649),
            (1041, 625),
            (1034, 638),
            (1035, 619),
            (1006, 611),
        )
        self.cheek = outline(
            (733, 370),
            (765, 357),
            (784, 362),
            (790, 384),
            (778, 387),
            (777, 393),
            (772, 394),
            (771, 401),
            (762, 404),
            (760, 418),
            (752, 417),
            (737, 405, 731, 388, 733, 370),
        )
        self.profile = outline((782, 361), (790, 384), (779, 386), (786, 383))
        self.lock = outline(
            (724, 358),
            (728, 430, 765, 443, 805, 442),
            (842, 464),
            (846, 489),
            (779, 462, 713, 438, 724, 358),
        )
        self.hair = outline(
            (774, 450),
            (803, 473, 847, 468, 846, 501),
            (853, 516),
            (859, 520),
            (859, 531),
            (875, 534),
            (865, 540),
            (875, 566),
            (890, 572, 917, 595, 932, 614),
            (912, 609),
            (917, 637),
            (935, 665, 915, 700, 901, 742),
            (907, 647, 868, 583, 826, 544),
            (812, 492, 789, 490, 774, 450),
        )
        self.shine = outline(
            (820, 546), (887, 579, 918, 645, 904, 709), (906, 649, 872, 583, 820, 546)
        )
        self.tip = outline(
            (787, 425), (832, 405, 812, 375, 795, 340), (812, 371, 842, 408, 787, 425)
        )
        self.strand = outline(
            (839, 494), (861, 501, 911, 478, 917, 444), (911, 486, 861, 504, 839, 498)
        )

    def paint(self, p, source, t, attention, power, angles):
        sx, sy = source.x(), source.y()

        # Independent falloff lengths for the illuminated planes. Project
        # the small bright core along each contour as the emitter moves.
        def energy(x, y, r):
            d = hypot(sx - x, sy - y) / r
            return 2 / (1 + d**3)

        flux = power * (
            0.86 + 0.105 * cos(1.47 * t) + 0.06 * sin(2.12 * t) + 0.51 * attention
        )
        palm = flux * energy(1027, 595, 112)
        sleeve = flux * energy(1020, 641, 155)
        face = flux * energy(784, 392, 244)
        edge = flux * energy(866, 514, 168)
        gold = (255, 169, 61)
        mint = (177, 255, 207)
        dest = p
        self.light.fill(Qt.GlobalColor.transparent)
        p = QPainter(self.light)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(0.3, 0.3)
        p.translate(-self.bounds.topLeft())
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
        if palm > 0.008:
            x = 1025 + 0.55 * (sx - 1036) - 0.54 * (sy - 487)
            p.fillPath(self.silk, falloff(x, 598, 116, gold, 87 * sleeve))
            p.fillPath(self.trim, falloff(x, 606, 82, (255, 205, 100), 88 * sleeve))
            p.fillPath(self.hand, falloff(x, 583, 93, (255, 247, 182), 172 * palm))
            p.fillPath(self.fingers, falloff(x + 16, 582, 53, mint, 111 * palm))
            p.fillRect(
                QRectF(x - 70, 504, 140, 140),
                falloff(x, 574, 70, (255, 219, 105), 62 * palm),
            )
        if edge > 0.008:
            y = sy + 0.12 * (sx - 1036)
            p.fillPath(self.lock, falloff(793, y - 47, 111, gold, 91 * face))
            p.fillPath(self.hair, falloff(875, y + 37, 149, (255, 192, 89), 71 * edge))
            p.fillPath(
                self.shine, falloff(893, y + 123, 86, (255, 243, 170), 103 * edge)
            )
            p.fillPath(
                self.cheek, falloff(784, 388 + 0.33 * (y - 487), 51, gold, 70 * face)
            )
            p.fillPath(self.profile, falloff(788, 381, 24, (255, 211, 113), 111 * face))
            for path, ax, ay, angle, x, yy, r in (
                (self.tip, 796, 324, angles[0], 812, 404, 54),
                (self.strand, 839, 495, angles[1], 889, 481, 66),
            ):
                p.save()
                p.translate(ax, ay)
                p.rotate(angle)
                p.translate(-ax, -ay)
                p.fillPath(
                    path,
                    falloff(x, yy + 0.49 * (y - 487), r, (246, 252, 174), 156 * edge),
                )
                p.restore()
        p.end()
        dest.save()
        dest.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
        dest.drawPixmap(self.bounds, self.light, QRectF(self.light.rect()))
        dest.restore()


def vapor(seed, color):
    # Several frequencies of wispy, translucent pigment. Build once, only
    # translate the premultiplied texture while the launcher is visible.
    rng = Random(seed)
    pix = QPixmap(720, 240)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.scale(2, 2)
    for i in range(124):
        x = rng.uniform(-1, 1)
        k = 1 - x * x
        y = 60 + 11 * sin(5 * x + seed) + rng.uniform(-21, 21) * k
        r = rng.uniform(14, 86) * (0.35 + 0.65 * k)
        p.save()
        p.translate(180 + 130 * x, y)
        p.rotate(-10 + 8 * sin(x * 6))
        p.scale(1, rng.uniform(0.09, 0.32))
        p.fillRect(QRectF(-r, -r, 2 * r, 2 * r), falloff(0, 0, r, color, 9 * k))
        p.restore()
    p.end()
    return pix


class Moon:
    regions = ((199, 39, 1241, 282), (172, 282, 574, 556), (877, 282, 1284, 520))

    def __init__(self):
        self.dark = vapor(7, (65, 1, 1))
        self.red = vapor(11, (255, 75, 15))
        self.rim = QRadialGradient(720, 609, 570)
        for f, a in (
            (0, 0),
            (0.78, 0),
            (0.857, 14),
            (0.897, 54),
            (0.905, 65),
            (0.93, 26),
            (1, 0),
        ):
            self.rim.setColorAt(f, QColor(255, 47, 5, a))
        self.arc = QPixmap(1140, 430)
        self.arc.fill(Qt.GlobalColor.transparent)
        p = QPainter(self.arc)
        p.translate(-150, -39)
        p.fillRect(150, 39, 1140, 430, self.rim)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        fade = QLinearGradient(0, 280, 0, 469)
        fade.setColorAt(0, QColor(0, 0, 0))
        fade.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(150, 39, 1140, 430, fade)
        p.end()

    def paint(self, p, t):
        p.save()
        opacity = p.opacity()
        p.setOpacity(opacity * (0.53 + 0.31 * sin(0.47 * t) + 0.09 * sin(0.81 * t)))
        p.drawPixmap(150, 39, self.arc)
        for pix, x, y, w, h, phase in (
            (self.dark, 389, 412, 302, 119, 0),
            (self.red, 383, 449, 277, 113, 1.9),
            (self.dark, 640, 213, 401, 103, 4.1),
            (self.red, 812, 224, 345, 96, 3.8),
            (self.dark, 1065, 314, 313, 125, 1.1),
            (self.red, 1074, 343, 328, 93, 3.1),
        ):
            a = t * (0.134 + 0.015 * phase) + phase
            p.setOpacity(opacity * (0.6 + 0.17 * cos(a * 1.72)))
            p.drawPixmap(
                QRectF(x - w / 2 + 32 * sin(a), y - h / 2 + 6 * cos(a * 1.21), w, h),
                pix,
                QRectF(pix.rect()),
            )
        p.restore()
