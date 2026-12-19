// Even figures: every digit set at one width, so a column of figures stands
// digit under digit, at any text size.

import AppKit
import Testing

@testable import Design

@MainActor private func width(_ digits: String, even: Bool) -> CGFloat {
    let text = NSMutableAttributedString(
        string: digits, attributes: TextStyle.body.appKitAttributes(colour: Palette.ink))
    if even { text.useEvenFigures() }
    return text.atTextScale(1.35).size().width
}

@MainActor @Test func everyDigitTakesOneWidth() {
    #expect(width("1111", even: true) == width("8888", even: true))
    // The words' own digits differ, or this check would prove nothing.
    #expect(width("1111", even: false) != width("8888", even: false))
}
