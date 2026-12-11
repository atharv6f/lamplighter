// The package's own Swift source, for the tests that read it to check a rule
// the compiler cannot.

import Foundation

/// The package's folder, found from this file's own place in it.
let packageFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // CoreTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()

/// The folder that holds one folder for each target.
let sourcesFolder = packageFolder.appendingPathComponent("Sources")

/// The names of the folders under `Sources`, one for each target.
func targetFolders() throws -> [String] {
    try FileManager.default.contentsOfDirectory(atPath: sourcesFolder.path)
        .filter { !$0.hasPrefix(".") }
        .sorted()
}

/// Every Swift file of one target, as paths inside `Sources`.
func swiftFiles(of target: String) -> [String] {
    let folder = sourcesFolder.appendingPathComponent(target)
    let found = FileManager.default.enumerator(atPath: folder.path)?.allObjects ?? []
    return found.compactMap { $0 as? String }
        .filter { $0.hasSuffix(".swift") }
        .map { "\(target)/\($0)" }
        .sorted()
}

/// The text of a file, by its path inside `Sources`.
func source(of file: String) throws -> String {
    try String(contentsOf: sourcesFolder.appendingPathComponent(file), encoding: .utf8)
}
