// "Copy" on the blocks of code of a document's page: it copies the code as it
// is seen, stays on its block, and leaves the document as it was.

import LinkRecords
import SwiftUI
import Testing
import WebKit

@testable import Core
@testable import Screens

private let look = ArtifactLook(
    name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
    accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
    headingSize: 22, textSize: 12, spacing: .normal, corners: 6)

private func code(_ number: Int, _ text: String) -> ArtifactPart {
    ArtifactPart(
        id: "p-\(100_000_000_000 + number)", kind: "code", parent: nil, name: "", settings: [:],
        body: ["text": .string(text)])
}

/// What was copied, in order.
@MainActor private final class Copied {
    var texts: [String] = []
}

@Suite(.serialized) @MainActor struct CodeCopyScriptTests {
    @Test(.timeLimit(.minutes(1))) func eachBlockIsCopiedAsItIsSeen() async throws {
        let copied = Copied()
        let page = WalledPage(scripts: [
            CodeCopyScript.script { code in
                copied.texts.append(code)
                return true
            }
        ])
        let parts = [code(1, "let a = 1\nlet b = \"<b>\"\n"), code(2, "print\u{202E}(a)")]
        await page.show(DocumentPage.text(of: parts, look: look, version: 1))
        let view = try #require(page.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(try await comesTrue { page.state == .open })
        let words = "[...document.querySelectorAll('body > button')].map(b => b.textContent).join()"
        func ask(_ script: String) async throws -> String? {
            try await view.callAsyncJavaScript(
                script, arguments: [:], contentWorld: .page) as? String
        }
        #expect(try await comesTrue { try await ask("return \(words)") == "Copy,Copy" })
        let document = try await ask("return document.querySelector('main').innerHTML")

        try await press("body > button", in: view)
        #expect(try await comesTrue { copied.texts == ["let a = 1\nlet b = \"<b>\""] })
        #expect(try await ask("return \(words)") == "Copied,Copy")
        #expect(try await ask("return document.querySelector('main').innerHTML") == document)

        // A line typed in the code is a `br`. A press the page makes up is none.
        _ = try await ask(
            """
            document.querySelector('pre').remove()
            document.querySelector('code').append(document.createElement('br'), 'done()')
            document.querySelector('body > button').click()
            """)
        #expect(try await comesTrue { try await ask("return \(words)") == "Copy" })
        try await press("body > button", in: view)
        #expect(try await comesTrue { copied.texts.last == "print(a)\ndone()" })
        #expect(copied.texts.count == 2)
    }
}
