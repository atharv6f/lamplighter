// What a press in a chat opens is there to use: the menu of "Try again" and
// the menu of a question's card are in front of what they cover, the words
// typed after "Edit" go into the message being changed, and the controls
// under the newest message are whole while a card stands under them.

import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

final class ChatPressesUITests: XCTestCase {
    /// How long a test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testTheMenuOfTryAgainIsInFrontOfTheMessageBox() throws {
        // The fixture's picture has the menu open already.
        let app = try launch("Chat.tryingAgain") { $0.removeValue(forKey: "local") }
        let again = app.buttons["Try again"]
        XCTAssertTrue(again.waitForExistence(timeout: drawn))
        again.click()
        for entry in ["Think longer", "Shorter", "Explain it"] {
            XCTAssertTrue(app.buttons[entry].waitForExistence(timeout: drawn))
            XCTAssertTrue(app.buttons[entry].isHittable, "\(entry) is behind something")
        }
    }

    @MainActor func testTheMenuOfAQuestionInAChatOpens() throws {
        let app = try launch("ChatAsk") { _ in }
        let more = app.buttons.matching(NSPredicate(format: "label == 'More'")).firstMatch
        XCTAssertTrue(more.waitForExistence(timeout: drawn))
        more.click()
        let entry = app.buttons["Show reason"]
        XCTAssertTrue(entry.waitForExistence(timeout: drawn))
        entry.click()
        XCTAssertTrue(app.showing("Asked by your rule").waitForExistence(timeout: drawn))
    }

    @MainActor func testWordsTypedAfterEditGoIntoTheMessage() throws {
        let app = try launch("Chat.tryingAgain") { $0.removeValue(forKey: "local") }
        let composer = app.textViews["Message"]
        XCTAssertTrue(composer.waitForExistence(timeout: drawn))
        composer.click()
        app.showing("Plan the team lunch").hover()
        let edit = app.buttons["Edit"]
        XCTAssertTrue(edit.waitForExistence(timeout: drawn))
        edit.click()
        let message = app.textViews["Your message"]
        XCTAssertTrue(message.waitForExistence(timeout: drawn))
        app.typeText("Made-up words")
        let typed = expectation(
            for: NSPredicate(format: "value CONTAINS 'Made-up words'"), evaluatedWith: message)
        wait(for: [typed], timeout: drawn)
        XCTAssertEqual(composer.value as? String, "")
    }

    @MainActor func testTheControlsUnderAMessageAreWholeOverAQuestion() throws {
        let app = try launch("ChatAsk", change: Self.asksRightUnderALongMessage)
        XCTAssertTrue(app.buttons["Allow"].waitForExistence(timeout: drawn))
        let copy = app.buttons["Copy"]
        XCTAssertTrue(copy.waitForExistence(timeout: drawn))
        let talk = try XCTUnwrap(
            app.scrollViews.allElementsBoundByIndex.first {
                $0.frame.contains(CGPoint(x: copy.frame.midX, y: copy.frame.minY + 1))
            }, "The controls are not in view")
        XCTAssertLessThanOrEqual(copy.frame.maxY, talk.frame.maxY + 0.5, "Their foot is cut off")
    }

    /// Makes the message longer than the window, so the page stands at its
    /// end, and leaves out what the model said before it asked.
    private static func asksRightUnderALongMessage(_ fixture: inout [String: Any]) throws {
        var records = try XCTUnwrap(fixture["records"] as? [String: Any])
        var timelines = try XCTUnwrap(records["timelines"] as? [String: [[String: Any]]])
        var items = try XCTUnwrap(timelines["ses_made_up_2"])
        var words = try XCTUnwrap(items[0]["text"] as? [String: Any])
        words["text"] = (1...60).map { "Made-up line \($0)" }.joined(separator: "\n")
        items[0]["text"] = words
        items[1].removeValue(forKey: "said")
        timelines["ses_made_up_2"] = items
        records["timelines"] = timelines
        fixture["records"] = records
    }

    /// Starts the trial app on a fixture, changed for the test and written to
    /// a folder of its own.
    @MainActor private func launch(
        _ name: String, change: (inout [String: Any]) throws -> Void
    ) throws -> XCUIApplication {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("chat-presses-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        addTeardownBlock { try? FileManager.default.removeItem(at: folder) }
        let saved = try Data(
            contentsOf: fixtures.appendingPathComponent("screens/\(name).json"))
        var fixture = try XCTUnwrap(
            JSONSerialization.jsonObject(with: saved) as? [String: Any])
        try change(&fixture)
        let file = folder.appendingPathComponent("\(name).json")
        try JSONSerialization.data(withJSONObject: fixture).write(to: file)
        let app = XCUIApplication()
        app.launchArguments = ["--fixture", file.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()
        return app
    }
}
