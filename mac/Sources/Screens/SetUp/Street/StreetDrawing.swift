// The street drawn once: the sky, the houses, the lamps, the cat and the man,
// at one moment. The step's window is 1,000 points wide and 680 tall. In a
// larger one the same part of the street stands at the foot, in the middle, and
// more of the street and the sky shows round it.

import Core
import Design
import SwiftUI

/// The size every step of the set-up was drawn at.
enum StreetWindow {
    static let size = CGSize(width: 1000, height: 680)
}

/// One drawing of the street.
struct StreetDrawing {
    let scene: StreetScene
    let motion: StreetMotion

    /// Draws what stands behind the cat's tail: the sky, the houses and the rest
    /// of the cat.
    func drawBehind(in context: GraphicsContext, size: CGSize) {
        drawSky(in: context, size: size)
        let street = placed(context, size: size)
        for shape in StreetArt.farHouses + StreetArt.houses { street.draw(shape) }
        drawWindows(in: street)
        drawCat(in: street)
    }

    /// Draws what stands before the tail, so that a lamp's light falls over it
    /// as over the cat: the ground, the lamps and the man.
    func drawInFront(in context: GraphicsContext, size: CGSize) {
        let street = placed(context, size: size)
        drawGround(in: street, width: size.width / scene.nearness)
        for lamp in scene.lamps { draw(lamp, in: street) }
        drawMan(in: street)
    }

    /// Draws the cat's tail, leaning this many degrees.
    func drawTail(leaning degrees: Double, in context: GraphicsContext, size: CGSize) {
        var cat = placed(context, size: size)
        cat.translateBy(x: scene.cat.x, y: scene.cat.y)
        // The tail turns about the point where it leaves the cat.
        cat.turn(by: degrees, about: StreetArt.tailRoot)
        cat.draw(StreetArt.catTail)
    }

    /// The street's own measure, put into the window.
    private func placed(_ context: GraphicsContext, size: CGSize) -> GraphicsContext {
        var street = context
        street.translateBy(
            x: (size.width - StreetWindow.size.width) / 2,
            y: size.height - StreetWindow.size.height)
        street.scaleBy(x: scene.nearness, y: scene.nearness)
        street.translateBy(x: -scene.corner.x, y: -scene.corner.y)
        return street
    }

    private func drawSky(in context: GraphicsContext, size: CGSize) {
        context.fill(
            Path(CGRect(origin: .zero, size: size)),
            with: .linearGradient(
                StreetPalette.sky, startPoint: .zero, endPoint: CGPoint(x: 0, y: size.height)))
        for star in streetStars {
            context.fill(
                circle(x: star.across * size.width, y: star.down, reach: star.reach),
                with: .color(StreetPalette.star))
        }
    }

    private func drawWindows(in street: GraphicsContext) {
        for (number, corner) in StreetArt.windows.enumerated()
        where !scene.darkWindows.contains(number) {
            let window = Path(
                roundedRect: CGRect(
                    x: corner.x, y: corner.y, width: StreetArt.windowSize.x,
                    height: StreetArt.windowSize.y),
                cornerSize: CGSize(width: 2, height: 2))
            street.fill(window, with: .color(StreetPalette.window))
            if scene.litWindows.contains(number) {
                street.fill(window, with: .color(StreetPalette.light.opacity(motion.windows)))
            }
        }
    }

    private func drawCat(in street: GraphicsContext) {
        var cat = street
        cat.translateBy(x: scene.cat.x, y: scene.cat.y)
        for shape in StreetArt.cat { cat.draw(shape) }
        let head = StreetArt.catHead
        cat.fill(
            circle(x: head.middle.x, y: head.middle.y, reach: head.reach),
            with: .color(StreetPalette.cat))
        for eye in StreetArt.catEyes {
            cat.fill(circle(x: eye.x, y: eye.y, reach: 1.2), with: .color(StreetPalette.light))
        }
    }

    /// The ground goes on past the last house, however wide the window is.
    private func drawGround(in street: GraphicsContext, width: Double) {
        let left = min(0, scene.corner.x - width)
        let across = StreetArt.width + 2 * width
        street.fill(
            Path(CGRect(x: left, y: StreetArt.groundTop, width: across, height: 60)),
            with: .color(StreetPalette.ground))
        street.fill(
            Path(
                CGRect(
                    x: left, y: StreetArt.groundTop, width: across, height: StreetArt.kerbHeight)),
            with: .color(StreetPalette.kerb))
    }

    private func draw(_ lamp: StreetLamp, in street: GraphicsContext) {
        var place = street
        place.translateBy(x: lamp.x, y: StreetArt.groundTop + 4)
        place.scaleBy(x: lamp.size, y: lamp.size)
        if lamp.isLit {
            var pool = place
            pool.opacity = motion.warmth
            pool.fill(
                Path(ellipseIn: CGRect(x: -92, y: -1, width: 184, height: 30)),
                with: .color(StreetPalette.pool))
        }
        place.draw(StreetArt.post)
        place.draw(StreetArt.pane)
        if lamp.isLit {
            place.draw(StreetArt.pane, in: StreetPalette.light.opacity(motion.warmth))
        }
        place.draw(StreetArt.lantern)
        guard lamp.isLit else { return }
        var glow = place
        glow.opacity = motion.glow
        let flame = CGPoint(x: 0, y: -StreetArt.flameHeight)
        glow.fill(
            circle(x: flame.x, y: flame.y, reach: 96),
            with: .radialGradient(
                StreetPalette.glow, center: flame, startRadius: 0, endRadius: 96))
    }

    private func drawMan(in street: GraphicsContext) {
        var place = street
        place.translateBy(x: scene.man - motion.manAway, y: StreetArt.groundTop + 8)
        Self.drawMan(standingIn: place, motion)
    }

    /// Draws the man with his feet where this place's measure begins.
    static func drawMan(standingIn man: GraphicsContext, _ motion: StreetMotion) {
        for (leg, side) in zip(StreetArt.legs, [1.0, -1.0]) {
            var swung = man
            swung.turn(by: side * motion.legSwing, about: StreetArt.hip)
            swung.draw(leg)
        }
        for shape in StreetArt.body { man.draw(shape) }
        let (head, eye, hand) = (StreetArt.head, StreetArt.eye, StreetArt.hand)
        man.fill(
            circle(x: head.middle.x, y: head.middle.y, reach: head.reach),
            with: .color(StreetPalette.face))
        man.fill(
            circle(x: eye.middle.x, y: eye.middle.y, reach: eye.reach),
            with: .color(StreetPalette.ink))
        man.draw(StreetArt.hat)
        var pole = man
        pole.turn(by: motion.poleLean, about: StreetArt.hand.middle)
        for shape in StreetArt.pole { pole.draw(shape) }
        man.draw(StreetArt.arm)
        man.fill(
            circle(x: hand.middle.x, y: hand.middle.y, reach: hand.reach),
            with: .color(StreetPalette.face))
    }
}

/// The man alone, beside what he says on the tour, where there is no street.
struct LamplighterView: View {
    var body: some View {
        Canvas { context, size in
            var place = context
            // Twice his size on the street. The street's measure puts its
            // ground, and his feet, at the foot of this view.
            place.scaleBy(x: 2, y: 2)
            place.translateBy(x: size.width / 4, y: size.height / 2)
            StreetDrawing.drawMan(standingIn: place, .still)
        }
        .frame(width: 90, height: 300)
        .accessibilityHidden(true)
    }
}

/// The stars: how far across the window, how far down from its top, and how
/// large. None stands over the middle, where the words are.
private let streetStars: [(across: Double, down: Double, reach: Double)] = (0..<60).compactMap {
    let across = (Double($0) * 61.8).truncatingRemainder(dividingBy: 100)
    guard abs(across - 50) > 30 else { return nil }
    let down = (Double($0) * 37.7).truncatingRemainder(dividingBy: 92) * 2.6 + 12
    return (across / 100, down, $0.isMultiple(of: 5) ? 1.6 : 0.9)
}

private func circle(x: Double, y: Double, reach: Double) -> Path {
    Path(ellipseIn: CGRect(x: x - reach, y: y - reach, width: 2 * reach, height: 2 * reach))
}

extension GraphicsContext {
    /// Turns what is drawn next about a point.
    fileprivate mutating func turn(by degrees: Double, about point: SketchPoint) {
        translateBy(x: point.x, y: point.y)
        rotate(by: .degrees(degrees))
        translateBy(x: -point.x, y: -point.y)
    }

    /// Draws a shape in its own colour, or in the one given.
    fileprivate func draw(_ shape: StreetShape, in colour: Color? = nil) {
        let shading = Shading.color(colour ?? shape.colour.drawn)
        let path = Path(shape.steps)
        switch shape.paint {
        case .fill: fill(path, with: shading)
        case .line(let width):
            stroke(
                path, with: shading,
                style: StrokeStyle(lineWidth: width, lineCap: .round, lineJoin: .round))
        }
    }
}

extension Path {
    /// The line a drawing's steps make.
    init(_ steps: [SketchStep]) {
        self.init()
        for step in steps {
            switch step {
            case .move(let point): move(to: CGPoint(point))
            case .line(let point): addLine(to: CGPoint(point))
            case .bend(let point, let toward):
                addQuadCurve(to: CGPoint(point), control: CGPoint(toward))
            case .curve(let point, let from, let into):
                addCurve(to: CGPoint(point), control1: CGPoint(from), control2: CGPoint(into))
            case .close: closeSubpath()
            }
        }
    }
}

extension CGPoint {
    init(_ point: SketchPoint) {
        self.init(x: point.x, y: point.y)
    }
}

extension StreetColour {
    /// The colour itself.
    fileprivate var drawn: Color {
        switch self {
        case .farHouse: StreetPalette.farHouse
        case .house: StreetPalette.house
        case .window: StreetPalette.window
        case .litWindow, .flame: StreetPalette.light
        case .ground: StreetPalette.ground
        case .kerb: StreetPalette.kerb
        case .ironwork, .backLeg: StreetPalette.ironwork
        case .pane: StreetPalette.pane
        case .cat: StreetPalette.cat
        case .coat: StreetPalette.coat
        case .coatFront: StreetPalette.coatFront
        case .sleeve: StreetPalette.sleeve
        case .scarf: StreetPalette.scarf
        case .face: StreetPalette.face
        case .eye: StreetPalette.ink
        case .hat: StreetPalette.hat
        case .pole: StreetPalette.pole
        case .frontLeg: StreetPalette.frontLeg
        }
    }
}
