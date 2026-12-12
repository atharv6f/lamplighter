// The bar's part: a started bar shows a sliver, and nothing a screen hands
// in draws past either end, not even a part that is not a number.

import SwiftUI
import Testing

@testable import Design

@MainActor private func shown(_ part: Double) -> Double {
    ProgressBar<EmptyView>.shownPart(part)
}

@MainActor @Test func aPartInsideTheBarIsDrawnAsItIs() {
    #expect(shown(0.4) == 0.4)
    #expect(shown(1) == 1)
}

@MainActor @Test func aBarThatHasHardlyStartedShowsASliver() {
    #expect(shown(0) == 0.02)
    #expect(shown(0.001) == 0.02)
    #expect(shown(-3) == 0.02)
}

@MainActor @Test func aPartPastTheEndStopsAtTheEnd() {
    #expect(shown(1.7) == 1)
}

@MainActor @Test func aPartThatIsNotANumberShowsASliver() {
    #expect(shown(.infinity) == 0.02)
    #expect(shown(.nan) == 0.02)
}
