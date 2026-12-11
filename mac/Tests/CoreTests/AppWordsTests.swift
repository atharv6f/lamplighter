// The one type for a text the app wrote: what it can be made from, and that
// a `String` is not among them.

import Foundation
import Testing
import Words

@Test func wordsAreMadeFromALiteral() {
    let words: AppWords = "Reconnecting"
    #expect(words.text == "Reconnecting")
    #expect(AppWords("Catching up").text == "Catching up")
}

@Test func wordsAreMadeFromAWholeNumberWithZerosInFront() {
    #expect(AppWords(1204).text == "1204")
    #expect(AppWords(4, digits: 2).text == "04")
    #expect(AppWords(-7, digits: 3).text == "-007")
    #expect(AppWords(123, digits: 2).text == "123")
}

@Test func wordsAndNumbersArePutIntoALiteral() {
    let cents = AppWords(40, digits: 2)
    let price: AppWords = "$\(0).\(cents)"
    #expect(price.text == "$0.40")
}

@Test func wordsAreJoined() {
    #expect((AppWords("1") + "," + AppWords(204, digits: 3)).text == "1,204")
    #expect(
        AppWords.joined(["Cancel", "Start over"], separator: " or ").text == "Cancel or Start over")
}

@Test func aLiteralOfWordsIsAStaticStringAndNeverAString() {
    #expect(AppWords.StringLiteralType.self == StaticString.self)
}

/// The initializers and functions declared in the file of `AppWords` that code
/// outside it may call, as written.
private func callableDeclarations() throws -> [String] {
    let file = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .appendingPathComponent("Sources/Words/AppWords.swift")
    let source = try String(contentsOf: file, encoding: .utf8)
    return source.split(whereSeparator: \.isNewline)
        .map { $0.trimmingCharacters(in: .whitespaces) }
        .filter {
            $0.hasPrefix("public init(") || $0.contains("public static func")
                || $0.hasPrefix("public mutating func")
        }
}

@Test func noInitializerOrFunctionOfWordsTakesAString() throws {
    let declarations = try callableDeclarations()
    #expect(declarations.count == 10)
    let takingAString = declarations.filter {
        $0.replacingOccurrences(of: "StaticString", with: "").contains("String")
    }
    #expect(takingAString == [])
}
