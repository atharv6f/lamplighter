// Finding words on the trial app's window, whether a label carries them or,
// for text the app did not write, a text view's value, and bringing what is
// further down a page above the message box at its foot.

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

    /// Scrolls the page the element is on until the element stands above the
    /// page's message box. Under the box it is there to be found, but a click
    /// on it lands in the box.
    @MainActor func bringAboveTheMessageBox(_ element: XCUIElement) {
        let box = textViews["Message"]
        XCTAssertTrue(box.waitForExistence(timeout: 30))
        // The room between the box's edge and its line of text, and the band
        // over it in which the page fades out.
        let foot: CGFloat = 60
        let page = scrollViews.allElementsBoundByIndex.first {
            $0.frame.minX <= element.frame.midX && element.frame.midX <= $0.frame.maxX
        }
        for _ in 0..<20 where element.frame.maxY > box.frame.minY - foot {
            page?.scroll(byDeltaX: 0, deltaY: -100)
        }
        XCTAssertLessThanOrEqual(
            element.frame.maxY, box.frame.minY - foot, "It could not be brought above the box")
    }
}
