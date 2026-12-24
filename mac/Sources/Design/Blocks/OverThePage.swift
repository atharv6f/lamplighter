// A card drawn over the page on purpose, such as a menu, a drawer or the
// list of skills over the composer. It covers the page's own words, so the
// nightly sweep does not count its words and the page's words under it as
// two texts drawn over each other. The sweep finds such a card by the name
// given here.

import SwiftUI

extension View {
    /// Marks this card as one that lies over the page.
    public func liesOverThePage() -> some View {
        accessibilityIdentifier("over-the-page")
    }
}
