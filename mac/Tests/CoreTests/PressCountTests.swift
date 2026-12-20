// The trial app's count of presses: clicks and the keys that move or answer
// count, letters typed do not, and the file says each with its time.

import TestKit
import Testing

@Test func onlyThePressCountArgumentCountsPresses() {
    #expect(
        pressCountFile(["/made-up/Trial", "--press-count", "/made-up/p.txt"]) == "/made-up/p.txt")
    #expect(pressCountFile(["/made-up/Trial", "--press-count"]) == nil)
    #expect(pressCountFile(["/made-up/Trial", "--frame-times", "/made-up/f.txt"]) == nil)
}

@Test func keysThatMoveOrAnswerCountAndTypingDoesNot() {
    // Return, Escape, Tab and the down arrow.
    for code: UInt16 in [36, 53, 48, 125] {
        #expect(keyIsAPress(code: code, withCommandOrControl: false))
    }
    // The letter a, the space and the delete key are typing.
    for code: UInt16 in [0, 49, 51] {
        #expect(!keyIsAPress(code: code, withCommandOrControl: false))
    }
    // A shortcut such as Command-N counts.
    #expect(keyIsAPress(code: 45, withCommandOrControl: true))
}

@Test func eachPressIsWrittenWithItsTimeAndKind() {
    var count = PressCount()
    count.pressed(.click, at: 1_796_854_504.25)
    count.pressed(.key, at: 1_796_854_505.5)
    #expect(count.text == "1796854504.250 click\n1796854505.500 key\n")
}
