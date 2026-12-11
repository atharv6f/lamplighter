// The framer: lines in pieces, several at once, and one too long.

import Core
import Testing

private func bytes(_ text: String) -> [UInt8] { Array(text.utf8) }

@Test func aLineInPiecesComesOutWhole() {
    var framer = LineFramer(lineLimit: 100)
    #expect(framer.take(bytes("{\"id\":")) == .lines([]))
    #expect(framer.take(bytes("1}")) == .lines([]))
    #expect(framer.take(bytes("\n")) == .lines([bytes("{\"id\":1}")]))
}

@Test func severalLinesAtOnceComeOutInOrder() {
    var framer = LineFramer(lineLimit: 100)
    #expect(framer.take(bytes("one\ntwo\nthr")) == .lines([bytes("one"), bytes("two")]))
    #expect(framer.take(bytes("ee\n\n")) == .lines([bytes("three"), []]))
}

@Test func aLineAtTheLimitPassesAndOneByteMoreDoesNot() {
    var framer = LineFramer(lineLimit: 4)
    #expect(framer.take(bytes("four\n")) == .lines([bytes("four")]))
    #expect(framer.take(bytes("fives\n")) == .tooLong)
}

@Test func aLineTooLongIsRefusedBeforeItsLineFeedComes() {
    var framer = LineFramer(lineLimit: 4)
    #expect(framer.take(bytes("abcd")) == .lines([]))
    #expect(framer.take(bytes("e")) == .tooLong)
}

@Test func theLimitBeforeHelloIsAMegabyte() {
    var framer = LineFramer()
    #expect(framer.lineLimit == 1_048_576)
    let line = [UInt8](repeating: 120, count: 1_048_576)
    #expect(framer.take(line + [10]) == .lines([line]))
    framer.lineLimit = 8
    #expect(framer.take(bytes("123456789\n")) == .tooLong)
}
