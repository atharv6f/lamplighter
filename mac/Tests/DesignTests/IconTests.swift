// The icons the script writes from the canvas: each has lines on the canvas's
// 16-point square, and only the two icons the canvas fills have filled parts.

import SwiftUI
import Testing

@testable import Design

@Test func everyIconHasLinesInsideItsSquare() {
    let square = CGRect(x: 0, y: 0, width: 16, height: 16)
    for icon in Icon.allCases {
        let bounds = icon.lines.boundingRect
        #expect(!bounds.isEmpty, "\(icon)")
        #expect(square.contains(bounds), "\(icon) reaches \(bounds)")
    }
}

@Test func onlyTheSlidersAndTheDotsHaveFilledParts() {
    let filled = Icon.allCases.filter { !$0.fills.isEmpty }
    #expect(filled == [.sliders, .dots])
}
