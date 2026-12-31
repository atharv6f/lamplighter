// The rule that every colour and every text size is named once, in `Design`,
// read from the source. A screen draws with the canvas's own names, so a
// colour or a size the canvas does not have cannot creep in, and changing one
// changes it everywhere.

import Foundation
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
        "Text(words).textStyle(.body)": [],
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
    // A PDF is given the color of the document's own page.
    for file in swiftFiles(of: "Screens") where file != "Screens/Artifacts/PaperFile.swift" {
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

// The type, the corners and the spaces are closed lists too: a text style is
// made only in `Design/Type.swift`, a corner names a `Radius`, and a space
// names a `Space`. The style tally of the deep UI test counted 30 text mixes,
// 10 corner sizes and 26 paddings before these lists closed.

/// Every number a line writes as a padding, a stack's spacing or a corner,
/// apart from 0. A negative padding reaches outside a shape, a padding on a
/// line that draws a circle shapes a mark, and a named corner grown by a
/// number rounds a ring drawn outside it, so none of these counts.
func ownSpacesAndCorners(in line: Substring) -> [String] {
    let code = line.drop(while: \.isWhitespace)
    guard !code.hasPrefix("//"), !code.contains("Circle()") else { return [] }
    let text = String(code).replacing(/Radius\.\w+ \+ \d+/, with: "Radius")
    return matches(of: writtenSpace, in: text).flatMap { match in
        let argument = [1, 2].compactMap { group(group: $0, of: match, in: text) }.first ?? ""
        return matches(of: positiveNumber, in: argument).compactMap {
            group(group: 0, of: $0, in: argument)
        }
    }
}

/// A spacing, a corner, or a padding's arguments, with one level of
/// brackets inside them.
private let writtenSpace = try! NSRegularExpression(
    pattern: #"(?:spacing|Spacing|cornerRadius):\s*([^,)\n{]+)"#
        + #"|\.padding\(((?:[^()]|\([^()]*\))*)\)"#)

/// A number above 0 that is not part of a name, a member or a negative.
private let positiveNumber = try! NSRegularExpression(
    pattern: #"(?<![\w.-])[1-9][0-9]*(?:\.[0-9]+)?(?![\w.])"#)

private func matches(of pattern: NSRegularExpression, in text: String) -> [NSTextCheckingResult] {
    pattern.matches(in: text, range: NSRange(text.startIndex..., in: text))
}

private func group(group: Int, of match: NSTextCheckingResult, in text: String) -> String? {
    Range(match.range(at: group), in: text).map { String(text[$0]) }
}

@Test func theReaderFindsASpaceOrACornerWrittenAsANumber() {
    let lines: [Substring: [String]] = [
        "VStack(spacing: Space.blocks) {": [],
        "VStack(spacing: 0) {": [],
        "HStack(spacing: 10) {": ["10"],
        ".padding(.horizontal, 14)": ["14"],
        ".padding(.vertical, open ? 6 : Space.related)": ["6"],
        ".padding(EdgeInsets(top: 18, leading: Space.inCard, bottom: 0, trailing: 2))": [
            "18", "2",
        ],
        ".padding(.leading, CGFloat(level - 1) * Space.cards)": ["1"],
        "RoundedRectangle(cornerRadius: 12)": ["12"],
        "RoundedRectangle(cornerRadius: Radius.card)": [],
        "RoundedRectangle(cornerRadius: Radius.control + 2)": [],
        ".padding(.top, -14)": [],
        "Circle().fill(Palette.bg).padding(2)": [],
        "// .padding(12) is not used here": [],
    ]
    for (line, found) in lines {
        #expect(ownSpacesAndCorners(in: line) == found, "\(line)")
    }
}

@Test func noViewWritesASpaceOrACornerOfItsOwn() throws {
    for file in swiftFiles(of: "Screens") + swiftFiles(of: "Design")
    where file != "Design/Tokens.swift" {
        for (number, line) in try numberedLines(of: file) {
            let found = ownSpacesAndCorners(in: line)
            #expect(found.isEmpty, "\(file):\(number) writes \(found)")
        }
    }
}

@Test func aTextStyleIsMadeOnlyWithTheEightInTypeSwift() throws {
    for file in swiftFiles(of: "Screens") + swiftFiles(of: "Design")
    where file != "Design/Type.swift" {
        for (number, line) in try numberedLines(of: file) {
            let code = line.drop(while: \.isWhitespace)
            guard !code.hasPrefix("//") else { continue }
            #expect(!code.contains("TextStyle("), "\(file):\(number) makes a text style")
        }
    }
}

/// A list's own text styles are smaller and bolder than a setting's, and a
/// `RecordTextView` may set its text in mono. Either one in a settings page
/// makes its rows look unlike those of the page beside it.
@Test func everySettingsPageSetsItsRowsInTheSameText() throws {
    let otherText =
        /(role: |, )\.(itemTitle|itemDetail|said)\b|RecordTextView\(.*role: \.(settingName|settingValue|note)\b/
    let pages = swiftFiles(of: "Screens").filter {
        $0.hasPrefix("Screens/Settings/") && $0.contains(/(Page|Parts)\.swift$/)
    }
    #expect(pages.count > 12)
    for file in pages {
        for (number, line) in try numberedLines(of: file) {
            #expect(!line.contains(otherText), "\(file):\(number) sets a row in another text")
        }
    }
}

/// A file's lines with their numbers from 1, empty lines counted, so a
/// failure names the line an editor shows.
private func numberedLines(of file: String) throws -> [(Int, Substring)] {
    try source(of: file).split(separator: "\n", omittingEmptySubsequences: false)
        .enumerated().map { ($0.offset + 1, $0.element) }
}
