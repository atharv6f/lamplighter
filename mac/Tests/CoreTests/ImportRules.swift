// The import rule, read from the source: each target imports only the
// targets and frameworks the app's design allows it. The manifest already
// refuses an import of a target it did not name. This test also covers what
// the manifest cannot: the Apple frameworks, and a target reached only
// through another one.

import Foundation
import Testing

/// What each target may import. `Words` may import nothing: it holds the one
/// type for a text the app wrote, and needs only the standard library.
private let allowedImports: [String: Set<String>] = [
    "LinkRecords": ["Foundation"],
    "Ports": ["Foundation"],
    "Words": [],
    "Core": ["LinkRecords", "Ports", "Words", "Foundation", "Observation"],
    "TestKit": ["Core", "Ports", "LinkRecords", "Words", "Foundation"],
    "PortChecks": ["Ports", "Foundation", "Testing"],
    // Each adapter's own framework is added with that adapter.
    "MacAdapters": ["Ports", "Foundation"],
    "Design": ["Words", "SwiftUI", "AppKit", "Foundation"],
    "Screens": [
        "Core", "Design", "LinkRecords", "Words", "SwiftUI", "AppKit", "Observation", "Foundation",
    ],
]

/// Words that may stand before `import`, and between it and the module.
private let accessLevels: Set<Substring> = [
    "public", "package", "internal", "fileprivate", "private",
]
private let declarationKinds: Set<Substring> = [
    "struct", "class", "enum", "protocol", "typealias", "func", "var", "let",
]

/// The module a line imports, or nil when the line is not an import.
///
/// It reads every form Swift allows: attributes first (`@preconcurrency`,
/// `@testable`), then an access level, then `import`, then a kind of
/// declaration, then the module, perhaps with a declaration after a dot.
func importedModule(_ line: Substring) -> String? {
    var words = line.split(whereSeparator: \.isWhitespace)[...]
    while let first = words.first, first.hasPrefix("@") {
        words = words.dropFirst()
    }
    if let first = words.first, accessLevels.contains(first) {
        words = words.dropFirst()
    }
    guard words.first == "import" else { return nil }
    words = words.dropFirst()
    if let first = words.first, declarationKinds.contains(first) {
        words = words.dropFirst()
    }
    guard let path = words.first, let module = path.split(separator: ".").first else {
        return nil
    }
    return String(module)
}

/// The package's folder, found from this file's own place in it.
private let packageFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // CoreTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()

private let sourcesFolder = packageFolder.appendingPathComponent("Sources")

/// The names of the folders under `Sources`, one for each target.
private func targetFolders() throws -> [String] {
    try FileManager.default.contentsOfDirectory(atPath: sourcesFolder.path)
        .filter { !$0.hasPrefix(".") }
        .sorted()
}

/// Every Swift file of one target, as paths inside `Sources`.
private func swiftFiles(of target: String) -> [String] {
    let folder = sourcesFolder.appendingPathComponent(target)
    let found = FileManager.default.enumerator(atPath: folder.path)?.allObjects ?? []
    return found.compactMap { $0 as? String }
        .filter { $0.hasSuffix(".swift") }
        .map { "\(target)/\($0)" }
        .sorted()
}

@Test func theImportReaderReadsEveryFormSwiftAllows() {
    let lines: [Substring: String?] = [
        "import Foundation": "Foundation",
        "  import Foundation  ": "Foundation",
        "@preconcurrency import Network": "Network",
        "@testable import Core": "Core",
        "internal import Ports": "Ports",
        "public import struct Foundation.Date": "Foundation",
        "import Darwin.C": "Darwin",
        "// import AppKit": nil,
        "let important = 1": nil,
        "imports Foundation": nil,
    ]
    for (line, module) in lines {
        #expect(importedModule(line) == module, "\(line)")
    }
}

@Test func everyTargetHasARuleAndEveryRuleHasATarget() throws {
    #expect(try targetFolders() == allowedImports.keys.sorted())
}

@Test func eachFileImportsOnlyWhatItsTargetMay() throws {
    var wrong: [String] = []
    for target in try targetFolders() {
        let allowed = allowedImports[target] ?? []
        for file in swiftFiles(of: target) {
            let source = try String(
                contentsOf: sourcesFolder.appendingPathComponent(file), encoding: .utf8)
            let modules = source.split(whereSeparator: \.isNewline).compactMap(importedModule)
            wrong += modules.filter { !allowed.contains($0) }.map { "\(file) imports \($0)" }
        }
    }
    #expect(wrong == [])
}
