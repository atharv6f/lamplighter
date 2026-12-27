// The colors and the typefaces of a whiteboard, made from its artifact's look.

import LinkRecords

/// How a whiteboard looks. It ends up inside a page, so nothing but a color,
/// a plain typeface name or a number gets through.
public struct BoardStyle: Sendable {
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
    public init(_ look: ArtifactLook) {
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

    var css: String { "rgb(\(red),\(green),\(blue))" }
}
