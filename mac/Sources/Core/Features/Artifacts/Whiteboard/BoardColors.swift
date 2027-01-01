// The colors and the typefaces of a whiteboard, made from its artifact's look.

import LinkRecords

/// How a whiteboard looks. It ends up inside a page, so nothing but a color,
/// a plain typeface name or a number gets through.
struct BoardStyle: Sendable {
    let page: BoardColor
    let text: BoardColor
    let quiet: BoardColor
    let accent: BoardColor
    let headingFont: String
    let textFont: String
    let headingSize: Double
    let textSize: Double
    let corners: Double

    /// A color is `#` and six hex digits. One that isn't is left at the
    /// app's own.
    init(_ look: ArtifactLook) {
        page = BoardColor(look.pageColor) ?? BoardColor(red: 255, green: 255, blue: 255)
        text = BoardColor(look.textColor) ?? BoardColor(red: 43, green: 45, blue: 46)
        quiet = BoardColor(look.quietColor) ?? BoardColor(red: 107, green: 110, blue: 112)
        accent = BoardColor(look.accentColor) ?? BoardColor(red: 63, green: 102, blue: 114)
        headingFont = Self.plain(look.headingFont)
        textFont = Self.plain(look.textFont)
        headingSize = Double(min(max(look.headingSize, 14), 60))
        // A board is read from a little further away than a letter.
        textSize = Double(min(max(look.textSize, 13), 24))
        corners = Double(min(max(look.corners, 0), 24))
    }

    // The colors of the pieces, which a file made of the drawing has too.

    /// The ground of a group.
    var panel: BoardColor { page.mixed(with: text, 0.05) }
    /// The line round a box.
    var line: BoardColor { page.mixed(with: text, 0.24) }
    /// White boxes on a light page, and boxes a little lighter than a dark one.
    var box: BoardColor {
        isLight
            ? BoardColor(red: 255, green: 255, blue: 255) : page.mixed(with: text, 0.09)
    }
    var question: BoardColor { page.mixed(with: accent, 0.14) }
    var questionLine: BoardColor { page.mixed(with: accent, 0.5) }
    var note: BoardColor { page.mixed(with: accent, 0.1) }
    /// A line drawn with the pen.
    var pen: BoardColor {
        isLight
            ? BoardColor(red: 164, green: 85, blue: 61)
            : BoardColor(red: 226, green: 158, blue: 136)
    }

    private var isLight: Bool { page.red + page.green + page.blue > 382 }

    /// The ground of a box in a color you gave it. On a dark page the text is
    /// light, so the color is only a tint there.
    func ground(_ color: Board.Color) -> BoardColor {
        let pale: BoardColor
        let strong: BoardColor
        switch color {
        case .white: return box
        case .blue:
            pale = BoardColor(red: 221, green: 232, blue: 235)
            strong = BoardColor(red: 74, green: 134, blue: 160)
        case .sand:
            pale = BoardColor(red: 245, green: 233, blue: 200)
            strong = BoardColor(red: 196, green: 156, blue: 60)
        case .green:
            pale = BoardColor(red: 223, green: 233, blue: 221)
            strong = BoardColor(red: 92, green: 144, blue: 84)
        case .rose:
            pale = BoardColor(red: 241, green: 221, blue: 214)
            strong = BoardColor(red: 190, green: 98, blue: 74)
        }
        return isLight ? pale : box.mixed(with: strong, 0.3)
    }

    private static func plain(_ font: String) -> String {
        font.filter { ($0.isASCII && ($0.isLetter || $0.isNumber)) || $0 == " " }
    }
}

struct BoardColor: Equatable, Sendable {
    let red: Int
    let green: Int
    let blue: Int

    init(red: Int, green: Int, blue: Int) {
        self.red = red
        self.green = green
        self.blue = blue
    }

    init?(_ text: String) {
        let digits = text.dropFirst()
        guard text.first == "#", digits.count == 6, digits.allSatisfy(\.isHexDigit),
            let value = Int(digits, radix: 16)
        else { return nil }
        self.init(red: value >> 16, green: value >> 8 & 255, blue: value & 255)
    }

    /// This color with a share of another in it.
    func mixed(with other: BoardColor, _ share: Double) -> BoardColor {
        func mix(_ one: Int, _ two: Int) -> Int {
            Int((Double(one) + Double(two - one) * share).rounded())
        }
        return BoardColor(
            red: mix(red, other.red), green: mix(green, other.green), blue: mix(blue, other.blue))
    }

    /// Six hex digits, as a file of the service names a color.
    var hex: String {
        [red, green, blue].map { part in
            let digits = String(part, radix: 16)
            return digits.count < 2 ? "0" + digits : digits
        }.joined()
    }

    var css: String { "rgb(\(red),\(green),\(blue))" }
}
