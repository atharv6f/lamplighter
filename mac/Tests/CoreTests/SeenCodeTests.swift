// Code copied from a document holds only what its reader sees.

import Testing

@testable import Core

@Suite struct SeenCodeTests {
    @Test func linesAndSpacesStay() {
        let code = "if a {\n\tb()\r\n    c(\"é\")\n}"
        #expect(SeenWords.code(code) == code)
    }

    @Test func whatNobodySeesGoes() {
        #expect(SeenWords.code("rm\u{200B} \u{202E}a\u{2066}b\u{E0041}\u{1B}") == "rm ab")
    }

    @Test func anEmojiStaysWhole() {
        let code = "say(\"👩‍💻 ❤️\")"
        #expect(SeenWords.code(code) == code)
    }
}
