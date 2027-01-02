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
            "--fixture", try twoModels().path, "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let box = app.textViews["Message"]
        XCTAssertTrue(box.waitForExistence(timeout: drawn))
        box.click()
        let name = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Qwen4 35B'"))
            .firstMatch
        XCTAssertTrue(name.waitForExistence(timeout: drawn))
        for _ in 0..<12 where !hasTheKeyboard(name) { app.typeKey(.tab, modifierFlags: []) }
        XCTAssertTrue(hasTheKeyboard(name), "Tab did not reach the model's name")
        app.typeKey(.space, modifierFlags: [])
        let paid = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Claude Opus 5.6'"))
            .firstMatch
        XCTAssertTrue(paid.waitForExistence(timeout: drawn), "Space did not open the menu")

        // The models come first, the chat's own or the paid one on top.
        let own = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Qwen4 35B'"))
        let isFirst = own.allElementsBoundByIndex.allSatisfy { paid.frame.minY < $0.frame.minY }
        for _ in 0..<(isFirst ? 1 : 2) { app.typeKey(.downArrow, modifierFlags: []) }
        app.typeKey(.return, modifierFlags: [])
        XCTAssertTrue(
            app.buttons["Use Claude Opus 5.6"].waitForExistence(timeout: drawn),
            "Return did not pick the highlighted model")
        XCTAssertEqual(box.value as? String, "")
    }

    @MainActor private func hasTheKeyboard(_ element: XCUIElement) -> Bool {
        element.value(forKey: "hasKeyboardFocus") as? Bool ?? false
    }

    /// A chat on this Mac's own model where only two models can be picked, so
    /// the menu has no search field to take the keys.
    private func twoModels() throws -> URL {
        let saved = try Data(contentsOf: screens.appendingPathComponent("ChatOnThisMac.json"))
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
