// A search hit in a long reply: the stretch opens with the word found in
// view. The stretch's fixture, made into a folder of its own, has its found
// reply swapped for one of forty made-up paragraphs, long enough to be
// parsed off the main actor, with the word in the thirtieth.

import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

final class ChatFoundUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 60
    /// The reply the search found, in the stretch's fixture.
    private let reply = "itm_made_up_o3"
    /// The paragraph that holds the word.
    private let found = "Carrick Holm sent the made-up invoice for the thirtieth paragraph."

    /// The paragraph that holds the word is drawn as a text of its own and
    /// is in view, though the reply starts far above it.
    @MainActor func testAWordFoundDeepInALongReplyIsInView() throws {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("chat-found-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", try longReplyFound(in: folder).path, "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let paragraph = app.showing(found)
        XCTAssertTrue(
            paragraph.waitForExistence(timeout: drawn),
            "The paragraph with the word is not a text of its own")
        let inView = expectation(
            for: NSPredicate(format: "hittable == true"), evaluatedWith: paragraph)
        wait(for: [inView], timeout: drawn)
    }

    /// The stretch's fixture, its found item the long reply and its route
    /// carrying the word, written into the folder.
    private func longReplyFound(in folder: URL) throws -> URL {
        let data = try XCTUnwrap(
            FileManager.default.contents(
                atPath: fixtures.appendingPathComponent("screens/Chat.around.json").path))
        var fixture = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        fixture["route"] = [
            "chatAround": ["session": "ses_made_up_1", "item": reply, "word": "carrick"]
        ]
        var reads = try XCTUnwrap(fixture["reads"] as? [[String: Any]])
        var stretch = reads[0]
        var params = try XCTUnwrap(stretch["params"] as? [String: Any])
        params["around"] = reply
        stretch["params"] = params
        var answer = try XCTUnwrap(stretch["answer"] as? [String: Any])
        var result = try XCTUnwrap(answer["result"] as? [String: Any])
        let items = try XCTUnwrap(result["items"] as? [[String: Any]])
        result["items"] = items.map { item in
            guard item["id"] as? String == reply else { return item }
            return item.merging([
                "text": ["text": longReply, "source": "model", "unseen": [], "cut": false]
            ]) { $1 }
        }
        answer["result"] = result
        stretch["answer"] = answer
        reads[0] = stretch
        fixture["reads"] = reads
        fixture.removeValue(forKey: "acts")
        let file = folder.appendingPathComponent("Chat.found.json")
        try JSONSerialization.data(withJSONObject: fixture).write(to: file)
        return file
    }

    /// Forty paragraphs, over the 4,096 characters a reply is parsed at once
    /// up to, the word only in the thirtieth.
    private var longReply: String {
        (1...40).map { number in
            number == 30
                ? found
                : "Made-up paragraph number \(number), about this year's invoices, written"
                    + " long enough to wrap across the width of the reply."
        }.joined(separator: "\n\n")
    }
}
