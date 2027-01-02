// A menu the app draws in its window answers the keys a Mac menu answers:
// on a chat's own menu, Down highlights "Rename", another Down goes on to the
// next entry and Up comes back, Return presses "Rename", and the chat's name
// field opens.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class MenuKeysUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testDownAndReturnPressAnEntryOfAChatsMenu() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = [
            // The chat's menu is open: "Rename", "Move to folder", "Export
            // this chat", "Delete this chat".
            "--fixture", screens.appendingPathComponent("ChatMenu.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        XCTAssertTrue(app.buttons["Rename"].waitForExistence(timeout: drawn))

        // Down highlights the first entry, and Up there stays on it. Down
        // goes on to the second, and Up comes back.
        app.typeKey(.downArrow, modifierFlags: [])
        app.typeKey(.upArrow, modifierFlags: [])
        app.typeKey(.downArrow, modifierFlags: [])
        app.typeKey(.upArrow, modifierFlags: [])
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "menu_rename_highlighted"
        picture.lifetime = .keepAlways
        add(picture)
        app.typeKey(.return, modifierFlags: [])

        XCTAssertTrue(
            app.textFields["Name of this chat"].waitForExistence(timeout: drawn),
            "Return pressed the highlighted Rename")
        XCTAssertFalse(app.buttons["Rename"].exists, "The menu closed")
    }

    /// The menu beside the send button lies over the message box, where the
    /// keyboard was. A paid model for a chat on this Mac is asked about first,
    /// so the card says that Return picked it.
    @MainActor func testTabSpaceDownAndReturnPickAModel() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", try twoModels("ChatOnThisMac").path, "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let box = app.textViews["Message"]
        XCTAssertTrue(box.waitForExistence(timeout: drawn))
        box.click()
        let paid = named("Claude Opus 5.6", in: app)
        openByKeys(named("Qwen4 35B", in: app), andSee: paid, in: app)

        goDown(to: paid.firstMatch, past: named("Qwen4 35B", in: app), in: app)
        app.typeKey(.return, modifierFlags: [])
        XCTAssertTrue(
            app.buttons["Use Claude Opus 5.6"].waitForExistence(timeout: drawn),
            "Return did not pick the highlighted model")
        XCTAssertEqual(box.value as? String, "")
    }

    /// The same under New chat, where the message box is in the middle of the
    /// page: the menu opens under it, and in the least window over it.
    @MainActor func testTheKeysPickAModelForANewChat() throws {
        continueAfterFailure = false
        for size in ["1440 × 900", "1000 × 640"] {
            let app = XCUIApplication()
            app.launchArguments = [
                "--fixture", try twoModels("Main").path, "-ApplePersistenceIgnoreState", "YES",
            ]
            app.launch()
            let box = app.textViews["Message"]
            XCTAssertTrue(box.waitForExistence(timeout: drawn))
            app.menuBars.menuBarItems["Window Size"].click()
            app.menuBars.menuItems
                .matching(NSPredicate(format: "title BEGINSWITH %@", size)).firstMatch.click()
            box.click()
            let other = named("Qwen4 35B", in: app)
            openByKeys(named("Claude Opus 5.6", in: app), andSee: other, in: app)
            goDown(to: other.firstMatch, past: named("Claude Opus 5.6", in: app), in: app)
            app.typeKey(.return, modifierFlags: [])
            // Its row in the menu, and now the button under it too.
            XCTAssertTrue(
                other.element(boundBy: 1).waitForExistence(timeout: drawn),
                "Return did not pick the highlighted model at \(size)")
            app.terminate()
        }
    }

    @MainActor private func named(_ model: String, in app: XCUIApplication) -> XCUIElementQuery {
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", model))
    }

    /// Goes to the model's name beside the send button with Tab and presses
    /// Space there, which opens the menu with the other model in it.
    @MainActor private func openByKeys(
        _ name: XCUIElementQuery, andSee other: XCUIElementQuery, in app: XCUIApplication
    ) {
        let button = name.firstMatch
        XCTAssertTrue(button.waitForExistence(timeout: drawn))
        for _ in 0..<12 where !hasTheKeyboard(button) { app.typeKey(.tab, modifierFlags: []) }
        XCTAssertTrue(hasTheKeyboard(button), "Tab did not reach the model's name")
        app.typeKey(.space, modifierFlags: [])
        XCTAssertTrue(other.firstMatch.waitForExistence(timeout: drawn), "The menu is not open")
    }

    /// Moves the highlight to a model. The two come first in the menu, either
    /// of them on top.
    @MainActor private func goDown(
        to model: XCUIElement, past other: XCUIElementQuery, in app: XCUIApplication
    ) {
        // The button that opened the menu names the other model too. In the
        // least window it is as close as the row, but not in line with it.
        let row = other.allElementsBoundByIndex
            .first { abs($0.frame.minX - model.frame.minX) < 1 }
        let isFirst = row.map { model.frame.minY < $0.frame.minY } ?? true
        for _ in 0..<(isFirst ? 1 : 2) { app.typeKey(.downArrow, modifierFlags: []) }
    }

    @MainActor private func hasTheKeyboard(_ element: XCUIElement) -> Bool {
        element.value(forKey: "hasKeyboardFocus") as? Bool ?? false
    }

    /// The screen where only two models can be picked, so the menu has no search field to take the keys.
    private func twoModels(_ screen: String) throws -> URL {
        let saved = try Data(contentsOf: screens.appendingPathComponent("\(screen).json"))
        var fixture = try XCTUnwrap(JSONSerialization.jsonObject(with: saved) as? [String: Any])
        let reads = try XCTUnwrap(fixture["reads"] as? [[String: Any]])
        fixture["reads"] = reads.map { read in
            let list = ["model.providers": "providers", "model.on_apps": "apps"]
            guard let key = (read["method"] as? String).flatMap({ list[$0] }),
                var answer = read["answer"] as? [String: Any],
                var result = answer["result"] as? [String: Any],
                let offering = result[key] as? [[String: Any]]
            else { return read }
            result[key] = offering.map { offer in
                let models = offer["models"] as? [[String: Any]] ?? []
                return offer.merging(["models": models.filter { $0["model"] != nil }]) { $1 }
            }
            answer["result"] = result
            return read.merging(["answer": answer]) { $1 }
        }
        let file = FileManager.default.temporaryDirectory
            .appendingPathComponent("two-models-\(UUID().uuidString).json")
        try JSONSerialization.data(withJSONObject: fixture).write(to: file)
        addTeardownBlock { try? FileManager.default.removeItem(at: file) }
        return file
    }
}
