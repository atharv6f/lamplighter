// Where the list of a pick opens: under it, and over it at the end of a page.

import CoreGraphics
import Testing

@testable import Design

private let page = CGSize(width: 800, height: 600)
private let list = CGSize(width: 200, height: 120)

@Test func aListOpensUnderItsPick() {
    let pick = CGRect(x: 40, y: 100, width: 90, height: 24)
    #expect(placeOfList(list, beside: pick, on: page) == CGPoint(x: 40, y: 130))
}

@Test func aListOpensOverAPickAtTheEndOfThePage() {
    let pick = CGRect(x: 40, y: 500, width: 90, height: 24)
    #expect(placeOfList(list, beside: pick, on: page) == CGPoint(x: 40, y: 374))
    // With room on neither side it stays under, where it starts at least.
    let low = CGSize(width: 800, height: 150)
    let middle = CGRect(x: 40, y: 60, width: 90, height: 24)
    #expect(placeOfList(list, beside: middle, on: low) == CGPoint(x: 40, y: 90))
}

@Test func aListStaysOnThePageAtItsRightEdge() {
    let pick = CGRect(x: 700, y: 100, width: 90, height: 24)
    #expect(placeOfList(list, beside: pick, on: page) == CGPoint(x: 600, y: 130))
}
