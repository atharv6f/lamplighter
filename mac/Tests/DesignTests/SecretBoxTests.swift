// The secret's box: what is typed is held as bytes, the step takes it once,
// and the box is empty after the step takes it or the screen clears it. The
// four moments that empty it on the Mac (the step, leaving the page, closing
// the window, locking the Mac) are checked by the Mac-only tests of the
// screen that places the field.

import Testing

@testable import Design

@Test @MainActor func whatIsTypedIsHeldAsItsBytes() {
    let box = SecretBox()
    #expect(box.isEmpty)
    box.text = "made-up-key-é"
    #expect(!box.isEmpty)
    #expect(box.text == "made-up-key-é")
}

@Test @MainActor func theStepTakesTheSecretOnce() {
    let box = SecretBox()
    box.text = "made-up-key"
    #expect(box.take() == Array("made-up-key".utf8))
    #expect(box.isEmpty)
    #expect(box.take().isEmpty)
}

@Test @MainActor func aSecretLentIsStillInTheBox() {
    let box = SecretBox()
    box.text = "made-up-key"
    #expect(box.lend() == Array("made-up-key".utf8))
    #expect(box.text == "made-up-key")
}

@Test @MainActor func clearingEmptiesTheBox() {
    let box = SecretBox()
    box.text = "made-up-key"
    box.clear()
    #expect(box.isEmpty)
    #expect(box.text.isEmpty)
}

@Test @MainActor func theBoxSaysHowTheSecretStartsAndNoMore() {
    let box = SecretBox()
    #expect(!box.starts(with: "made"))
    box.text = "made-up-key"
    #expect(box.starts(with: "made-up"))
    #expect(!box.starts(with: "up"))
    #expect(!box.starts(with: "made-up-key-and-more"))
}
