// The rule that every colour and every text size is named once, in `Design`,
// read from the source. A screen draws with the canvas's own names, so a
// colour or a size the canvas does not have cannot creep in, and changing one
// changes it everywhere.

import Testing

/// The ways to write a colour or a text size of one's own.
private let ownColourOrSize = [
    "Color(", "NSColor", "#colorLiteral", "Font.system(", ".system(size:", "Font.custom(",
    ".custom(", "NSFont",
]

/// Each way to write a colour or a text size that a line of code uses. A
/// line that is only a comment uses none.
func ownColoursAndSizes(in line: Substring) -> [String] {
    let code = line.drop(while: \.isWhitespace)
    guard !code.hasPrefix("//") else { return [] }
    return ownColourOrSize.filter { code.contains($0) }
}

@Test func theReaderFindsAColourOrASizeWrittenInACall() {
    let lines: [Substring: [String]] = [
        "Text(words).foregroundStyle(Palette.ink)": [],
        "Text(words).textStyle(.ui(.size14, line: .line22))": [],
        "    .background(Color(red: 1, green: 0, blue: 0))": ["Color("],
        "let tone = NSColor.systemRed": ["NSColor"],
        ".font(.system(size: 13))": [".system(size:"],
        ".font(Font.system(size: 13))": ["Font.system(", ".system(size:"],
        ".font(.custom(\"Figtree\", size: 14))": [".custom("],
        "// Color(red: 1, green: 0, blue: 0) is not used here": [],
    ]
    for (line, found) in lines {
        #expect(ownColoursAndSizes(in: line) == found, "\(line)")
    }
}

@Test func noScreenWritesAColourOrATextSize() throws {
    for file in swiftFiles(of: "Screens") {
        for (number, line) in try source(of: file).split(separator: "\n").enumerated() {
            let found = ownColoursAndSizes(in: line)
            #expect(found.isEmpty, "\(file):\(number + 1) writes \(found)")
        }
    }
}

@Test func designWritesAColourOnlyInItsTokens() throws {
    for file in swiftFiles(of: "Design") where file != "Design/Tokens.swift" {
        for (number, line) in try source(of: file).split(separator: "\n").enumerated() {
            let colour = ownColoursAndSizes(in: line).filter { ["Color(", "NSColor"].contains($0) }
            #expect(colour.isEmpty, "\(file):\(number + 1) writes \(colour)")
        }
    }
}
