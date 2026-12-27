// A chat that opens on a question that waits shows the question's answers,
// since the question closes by itself when its time runs out. On the least
// window what the pushing chat asks for is taller than the room over the
// message box, so its box scrolls, and the answers stay in view under it, with
// "Read all of it before you say yes" just above them. The trial app steps to that chat's fixture, the window is set to its
// least size from the Window Size menu, and the fixture is drawn again at
// that size.
//
// What is in view is read from a picture of the window, not from the
// accessibility tree: on a scrolled chat the tree gave the card's buttons a
// place inside the chat while the picture showed them below its foot, and
// called them hittable there. The design's size is not tried, since it is
// taller than the screen of the Macs that run these tests.

import Vision
import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

final class QuestionInViewUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30
    /// The card's yes, and the words just above its answers.
    private let yes = "Push, with Touch ID"
    private let readAll = "Read all of it before you say yes"

    @MainActor func testTheAnswersOfAQuestionThatWaitsAreInView() throws {
        let app = try launchedOnTheAskingChat()

        choose("1000 × 640: the least size", in: app)
        app.typeKey("r", modifierFlags: .command)
        XCTAssertTrue(app.buttons[yes].waitForExistence(timeout: drawn))

        let seen = wordsInView(of: app, untilTheyHold: [yes, readAll])
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "question_in_view_least_size"
        picture.lifetime = .keepAlways
        add(picture)
        XCTAssertTrue(holds(seen, yes), "The answers are not in view: \(seen)")
        XCTAssertTrue(holds(seen, readAll), "The words above the answers are not in view: \(seen)")
    }

    /// The trial app on a folder that holds only the pushing chat's fixture,
    /// so Reload draws it again.
    @MainActor private func launchedOnTheAskingChat() throws -> XCUIApplication {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("question-in-view-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try FileManager.default.copyItem(
            at: fixtures.appendingPathComponent("screens/ChatCode.json"),
            to: folder.appendingPathComponent("ChatCode.json"))
        let app = XCUIApplication()
        // macOS keeps no window state from an earlier run of the test.
        app.launchArguments = ["--fixtures", folder.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()
        XCTAssertTrue(app.buttons[yes].waitForExistence(timeout: drawn))
        return app
    }

    /// The lines of text read from pictures of the window, taken again for
    /// up to five seconds until they hold every one of `wanted`, since the
    /// page may still be scrolling when the first is taken.
    @MainActor private func wordsInView(
        of app: XCUIApplication, untilTheyHold wanted: [String]
    ) -> [String] {
        let until = Date().addingTimeInterval(5)
        var seen: [String] = []
        repeat {
            seen = lines(in: app.windows.firstMatch.screenshot().image)
            if wanted.allSatisfy({ holds(seen, $0) }) { return seen }
            Thread.sleep(forTimeInterval: 0.5)
        } while Date() < until
        return seen
    }

    /// The lines of text Vision reads in the picture.
    private func lines(in image: NSImage) -> [String] {
        guard let picture = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
            return []
        }
        let reading = VNRecognizeTextRequest()
        reading.recognitionLevel = .accurate
        // The app's own words are read as drawn, not as a dictionary's.
        reading.usesLanguageCorrection = false
        try? VNImageRequestHandler(cgImage: picture).perform([reading])
        return (reading.results ?? []).compactMap { $0.topCandidates(1).first?.string }
    }

    /// Whether a line read holds the words, letters and spaces alone, since
    /// a reading can lose a comma.
    private func holds(_ seen: [String], _ words: String) -> Bool {
        let plain = { (text: String) in
            text.lowercased().filter { $0.isLetter || $0 == " " }
        }
        return seen.contains { plain($0).contains(plain(words)) }
    }

    /// Picks an item from the menu bar's Window Size menu.
    @MainActor private func choose(_ item: String, in app: XCUIApplication) {
        app.menuBars.menuBarItems["Window Size"].click()
        app.menuBars.menuItems[item].click()
    }
}
