// The app's icons: each names an SF Symbol this Mac draws, and no two icons
// share one, so two acts never look alike.

import AppKit
import Testing

@testable import Design

@Test func everyIconNamesASymbolThisMacDraws() {
    for icon in Icon.allCases {
        #expect(
            NSImage(systemSymbolName: icon.symbol, accessibilityDescription: nil) != nil,
            "\(icon) names \(icon.symbol)")
    }
}

@Test func noTwoIconsShareASymbol() {
    let symbols = Icon.allCases.map(\.symbol)
    #expect(Set(symbols).count == symbols.count)
}
