// Where a menu drawn over a page stands: under its control, over it, or as far
// up as its foot needs, so no part of it lies outside the window.

import CoreGraphics
import Testing

@testable import Design

private let page = CGRect(x: 0, y: 0, width: 1_160, height: 900)

@MainActor @Test func aMenuOpensUnderItsControlWhileThereIsRoom() {
    #expect(menuTop(under: 100, tall: 400, in: page) == 140)
}

@MainActor @Test func aMenuWithRoomOnlyOverItsControlOpensThere() {
    #expect(menuTop(under: 700, tall: 400, in: page) == 296)
}

@MainActor @Test func aMenuWithRoomOnNeitherSideKeepsItsFootInTheWindow() {
    let top = menuTop(under: 450, tall: 520, in: page)
    #expect(top + 520 <= page.maxY && top >= page.minY)
    // Taller than the window, it shows its top.
    #expect(menuTop(under: 450, tall: 1_000, in: page) == page.minY)
}

@MainActor @Test func aMenuAsTallAsItIsToldOpensUnderItsControl() {
    let tall = heightForMenu(under: 450, in: page)
    #expect(menuTop(under: 450, tall: tall, in: page) == 490)
}
