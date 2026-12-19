// The View menu steps the text's size through fixed shares of the canvas's,
// and stops at each end; a kept size outside them draws at the nearest end.

import Testing

@testable import Design

@Test func biggerAndSmallerStepThroughTheSizesAndStopAtTheEnds() {
    #expect(TextScale.bigger(than: 1) == 1.1)
    #expect(TextScale.smaller(than: 1) == 0.9)
    #expect(TextScale.bigger(than: 1.5) == 1.5)
    #expect(TextScale.smaller(than: 0.9) == 0.9)
    // A size between two steps goes to the next one.
    #expect(TextScale.bigger(than: 1.25) == 1.35)
}

@Test func aKeptSizeTheMenuNeverSetsDrawsAtTheNearestEnd() {
    #expect(TextScale.within(1.2) == 1.2)
    #expect(TextScale.within(40) == 1.5)
    #expect(TextScale.within(0) == 0.9)
    #expect(TextScale.within(-3) == 0.9)
    #expect(TextScale.within(.nan) == 1)
    #expect(TextScale.within(.infinity) == 1)
}
