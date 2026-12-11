// Finding words on the trial app's window, whether a label carries them or,
// for text the app did not write, a text view's value.

import XCTest

extension XCUIApplication {
    /// The first element that shows the words: a label that starts with
    /// them, or a text's value that does. Only a text's value is read,
    /// since a switch's value is a number and cannot be searched.
    @MainActor func showing(_ words: String) -> XCUIElement {
        descendants(matching: .any).matching(
            NSPredicate(
                format: "label BEGINSWITH %@ OR ((elementType == %lu OR elementType == %lu)"
                    + " AND value BEGINSWITH %@)",
                words, XCUIElement.ElementType.textView.rawValue,
                XCUIElement.ElementType.staticText.rawValue, words)
        ).firstMatch
    }
}
