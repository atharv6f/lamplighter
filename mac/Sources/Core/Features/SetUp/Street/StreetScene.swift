// The part of the street each step of the set-up shows: how near it is, which
// lamps stand there and are lit, and where the man and the cat are.

/// A lamp of the street.
public struct StreetLamp: Sendable, Equatable {
    /// Where it stands.
    public let x: Double
    /// Its size, as a share of the others'.
    public var size = 1.0
    /// Whether it is lit, or catches light in this scene.
    public var isLit = false
}

/// What a step shows of the street. The window of a step is 1,000 points wide
/// and 680 tall, and a larger window shows more of the street round it.
public struct StreetScene: Sendable, Equatable {
    /// How many points of the window one step of the street's measure takes.
    public let nearness: Double
    /// The point of the street at the window's upper left corner.
    public let corner: SketchPoint
    /// The lamps.
    public let lamps: [StreetLamp]
    /// Where the man stands.
    public let man: Double
    /// Whether he walks in. Otherwise he is there from the start.
    public let walksIn: Bool
    /// The point the cat sits on.
    public var cat = SketchPoint(486, 108)
    /// The windows left out, where a sign hangs, by their places in
    /// `StreetArt.windows`.
    public var darkWindows: Set<Int> = []
    /// The windows with a light in them.
    public var litWindows: Set<Int> = []

    /// Where a point of the street is in the step's window.
    public func place(_ point: SketchPoint) -> SketchPoint {
        SketchPoint((point.x - corner.x) * nearness, (point.y - corner.y) * nearness)
    }
}

/// Where the five lamps stand when nothing else is said.
private let lampPlaces: [Double] = [150, 375, 600, 825, 1050]
/// Where the street ends at the foot of the window.
private let foot = 320.0

private func fiveLamps(lit: Int? = nil) -> [StreetLamp] {
    lampPlaces.enumerated().map { StreetLamp(x: $1, isLit: $0 == lit) }
}

/// The part of the street that is `nearness` times its size, down to the foot
/// of the window.
private func cornerOverTheFoot(left: Double, nearness: Double) -> SketchPoint {
    SketchPoint(left, foot - 680 / nearness)
}

extension StreetScene {
    /// The welcome: the man walks in and lights the first lamp.
    public static let welcome = StreetScene(
        nearness: 2.5, corner: SketchPoint(250, 34), lamps: fiveLamps(lit: 1), man: 341,
        walksIn: true)

    /// The three houses where a model may be. Once one was found its house is
    /// lit, and so is the lamp.
    public static func check(litHouse: Int?, looked: Bool) -> StreetScene {
        StreetScene(
            nearness: 1.55, corner: cornerOverTheFoot(left: 40, nearness: 1.55),
            // The second lamp would stand in front of a sign.
            lamps: fiveLamps(lit: litHouse == nil ? nil : 0).filter { $0.x != lampPlaces[1] },
            man: 116, walksIn: !looked,
            darkWindows: Set(signedHouses.flatMap { Array($0.under) }),
            litWindows: litHouse.map { Set(signedHouses[$0].windows) } ?? [])
    }

    /// Where the sign of each of the three houses hangs, by its middle.
    public static let houseSigns = signedHouses.map(\.sign)

    /// A near look at one lamp that nobody has lit yet.
    public static let chooseLarge = StreetScene(
        nearness: 2.5, corner: SketchPoint(475, 34), lamps: fiveLamps(), man: 566, walksIn: true)

    /// The same place, with a very small lamp for a small Mac.
    public static let chooseSmall = StreetScene(
        nearness: 2.5, corner: SketchPoint(475, 34),
        lamps: fiveLamps().filter { $0.x != lampPlaces[2] }
            + [StreetLamp(x: 601, size: 0.42, isLit: true)],
        man: 566, walksIn: false)

    /// Five lamps, one for each app. The man waits at the left, and stands by
    /// the second lamp once an app is connected.
    public static func apps(lit: Set<Int>) -> StreetScene {
        StreetScene(
            nearness: 1.6, corner: cornerOverTheFoot(left: 100, nearness: 1.6),
            lamps: appPosts.enumerated().map {
                StreetLamp(x: 100 + $1 / 1.6, isLit: lit.contains($0))
            },
            man: 100 + (lit.isEmpty ? 48 : 236) / 1.6, walksIn: lit.isEmpty)
    }

    /// Where the five lamps stand in the step's window.
    public static let appPosts: [Double] = [150, 340, 530, 720, 910]

    /// The end: the same five lamps, all lit.
    public static let allLit = apps(lit: Set(appPosts.indices))

    /// The try of Touch ID, with the lamp lit once it worked.
    public static func touch(worked: Bool) -> StreetScene {
        StreetScene(
            nearness: 2.5, corner: SketchPoint(700, 34), lamps: fiveLamps(lit: worked ? 3 : nil),
            man: 791, walksIn: !worked, cat: SketchPoint(738, 118))
    }
}

/// The houses an app's sign hangs on: where the sign is, the windows it takes
/// the place of, and those lit when the app has the model.
private let signedHouses: [(sign: SketchPoint, under: Range<Int>, windows: Range<Int>)] = [
    (SketchPoint(271, 150), 12..<16, 16..<20),
    (SketchPoint(384, 84), 20..<23, 23..<26),
    (SketchPoint(502, 128), 29..<33, 33..<37),
]
