// Scrolls a page until something on it can be clicked. In a small window a
// button can lie below the page's visible part, under the composer, and a
// click at its place then lands on the composer.

import XCTest

extension XCUIApplication {
    /// Scrolls the page the element is on until the element is in sight.
    @MainActor func scrollToSee(_ element: XCUIElement) {
        // The page is the scroll view across whose width the element sits;
        // the side menu's is beside it.
        let page = scrollViews.allElementsBoundByIndex.first {
            $0.frame.minX <= element.frame.midX && element.frame.midX <= $0.frame.maxX
        }
        guard let page else { return XCTFail("No page to scroll") }
        func isInSight() -> Bool {
            element.isHittable && element.frame.maxY <= page.frame.maxY
        }
        for _ in 0..<20 where !isInSight() {
            page.scroll(byDeltaX: 0, deltaY: -100)
        }
        XCTAssertTrue(isInSight(), "It could not be scrolled into sight")
    }
}
