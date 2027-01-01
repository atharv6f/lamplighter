// The street, the cat and the man who lights the lamps, as shapes in a measure
// of their own: 1,200 across, with the ground at 276. Every step of the set-up
// shows a part of this one street.

/// A colour of the street, by what it paints.
public enum StreetColour: Sendable, CaseIterable {
    case farHouse, house, window, litWindow, ground, kerb, ironwork, pane, cat, flame
    case coat, coatFront, sleeve, scarf, face, eye, hat, pole, backLeg, frontLeg
}

/// How a shape is put on: filled, or drawn as a line of a width with round
/// ends.
public enum StreetPaint: Sendable, Equatable {
    /// Filled.
    case fill
    /// A line this wide.
    case line(Double)
}

/// One shape of the street.
public struct StreetShape: Sendable, Equatable {
    /// Its steps.
    public let steps: [SketchStep]
    /// Its colour.
    public let colour: StreetColour
    /// How it is put on.
    public let paint: StreetPaint

    init(_ text: String, _ colour: StreetColour, _ paint: StreetPaint = .fill) {
        // The texts are the app's own, below, and a test reads each one.
        steps = sketchSteps(text) ?? []
        self.colour = colour
        self.paint = paint
    }
}

/// The shapes of the street.
public enum StreetArt {
    /// How far to the right the street is drawn. Its ground goes on.
    public static let width = 1200.0
    /// Where the ground begins.
    public static let groundTop = 276.0
    /// How tall the kerb is, at the top of the ground.
    public static let kerbHeight = 5.0

    /// The houses far behind, which are drawn at half their strength.
    public static let farHouses = farHouseTexts.map { StreetShape($0, .farHouse) }
    /// The houses of the street.
    public static let houses = houseTexts.map { StreetShape($0, .house) }
    /// The upper left corner of every window, house by house from the left, in
    /// rows from the top.
    public static let windows = windowRows.flatMap { row in
        (0..<row.down).flatMap { down in
            (0..<row.across).map { across in
                SketchPoint(row.x + Double(across) * 28, row.y + Double(down) * 38)
            }
        }
    }
    /// A window's width and height.
    public static let windowSize = SketchPoint(14, 20)

    /// The cat, sitting at the point it is put, but for its tail and its eyes.
    public static let cat = [
        StreetShape("M0 0c-3-13 4-20 12-20 8 0 14 8 13 20z", .cat),
        StreetShape("M-.5 -25l1-9 6 5zM6 -29l6-5 1 9z", .cat),
    ]
    /// Its head: the middle and how far it reaches.
    public static let catHead = (middle: SketchPoint(6, -22), reach: 7.5)
    /// Its eyes.
    public static let catEyes = [SketchPoint(3.6, -23), SketchPoint(8.6, -23)]
    /// Where its tail leaves it, which the tail turns about.
    public static let tailRoot = SketchPoint(24, -3)
    /// Its tail.
    public static let catTail = StreetShape("M24 -3c10 2 14-5 12-12", .cat, .line(3.4))

    /// A lamp's post, standing on the point it is put.
    public static let post = StreetShape(
        "M-3 0V-118H3V0zM-9 0h18l-3 -10h-12zM-6 -84h12v4h-12z", .ironwork)
    /// The glass of its lantern.
    public static let pane = StreetShape("M-11 -148h22l-5 28h-12z", .pane)
    /// The frame round the glass.
    public static let lantern = StreetShape(
        "M-14 -148h28l-9 -11h-10zM-3 -159h6v-6h-6zM-7 -120h14v4h-14zM-1 -148h2v28h-2z", .ironwork)
    /// How far over the ground the flame is.
    public static let flameHeight = 134.0

    /// The man's legs, which swing from the hip.
    public static let legs = [
        StreetShape("M-3 -28L-4 0H4", .backLeg, .line(6.5)),
        StreetShape("M3 -28L4 0H12", .frontLeg, .line(6.5)),
    ]
    /// Where his legs swing from.
    public static let hip = SketchPoint(0, -26)
    /// His coat and his scarf.
    public static let body = [
        StreetShape("M-10 -22L-7 -58Q0 -64 8 -58L12 -22Q0 -17 -10 -22z", .coat),
        StreetShape("M4 -61L12 -22Q8 -20 4 -19.5z", .coatFront),
        StreetShape(
            "M-8 -60Q1 -54 9 -60L9 -55Q1 -49 -8 -55zM-8 -57L-19 -47L-15 -43L-5 -53z", .scarf),
    ]
    /// His head: the middle and how far it reaches.
    public static let head = (middle: SketchPoint(1, -68), reach: 8.5)
    /// His eye.
    public static let eye = (middle: SketchPoint(5, -69), reach: 1.2)
    /// His hat.
    public static let hat = StreetShape(
        "M-9 -71Q-8 -82 2 -81Q10 -80 10 -72L17 -70Q12 -68 -9 -71z", .hat)
    /// The pole he lights the lamps with, and the flame at its end.
    public static let pole = [
        StreetShape("M9 -40V-128", .pole, .line(3)),
        StreetShape("M9 -141c5 6 5 12 0 13c-5 -1 -5 -7 0 -13z", .flame),
    ]
    /// The arm that holds it.
    public static let arm = StreetShape("M1 -53L10 -42", .sleeve, .line(6))
    /// His hand, which the pole turns about.
    public static let hand = (middle: SketchPoint(10, -41), reach: 3.4)
}

private let farHouseTexts = [
    "M-10 278v-90l30 -20l30 20v90z M68 278v-143l48.5 -20l48.5 20v143z M146 278v-116l42 -20l42 20v116z",
    "M224 278v-169l35.5 -20l35.5 20v169z M302 278v-142l54 -20l54 20v142z M380 278v-115l47.5 -20l47.5 20v115z",
    "M458 278v-168l41 -20l41 20v168z M536 278v-141l34.5 -20l34.5 20v141z M614 278v-114l53 -20l53 20v114z",
    "M692 278v-167l46.5 -20l46.5 20v167z M770 278v-140l40 -20l40 20v140z M848 278v-113l33.5 -20l33.5 20v113z",
    "M926 278v-166l52 -20l52 20v166z M1004 278v-139l45.5 -20l45.5 20v139z M1082 278v-112l39 -20l39 20v112z",
    "M1160 278v-165l32.5 -20l32.5 20v165z",
]

private let houseTexts = [
    "M0 278V138l12 -20h96l12 20V278z M118 278V88l45 -34l45 34V278z",
    "M206 278V138h130V278z M286.6 138v-22h13v22z",
    "M334 278V83l12 -20h76l12 20V278z M432 278V118l70 -34l70 34V278z",
    "M570 278V63h96V278z M629.52 63v-22h13v22z",
    "M664 278V138l12 -20h110l12 20V278z M796 278V83l52 -34l52 34V278z",
    "M898 278V113h130V278z M978.6 113v-22h13v22z",
    "M1026 278V78l12 -20h66l12 20V278z M1114 278V128l48 -34l48 34V278z",
]

/// The windows of each house: where its first one is, and how many it has
/// across and down.
private let windowRows: [(x: Double, y: Double, across: Int, down: Int)] = [
    (13, 150, 3, 2),
    (131, 110, 2, 3),
    (219, 160, 4, 2),
    (347, 95, 3, 3),
    (445, 140, 4, 2),
    (583, 85, 2, 4),
    (677, 150, 4, 2),
    (809, 105, 3, 3),
    (911, 135, 4, 2),
    (1039, 90, 2, 3),
    (1127, 150, 2, 2),
]
