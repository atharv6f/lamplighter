// The trial app's fixture stepper: every fixture of a folder, in name order,
// and the one the trial app shows now. With it one start of the trial app
// can show every screen in turn from its own menu, so a person, or computer
// use, looks at them all with no Terminal between them.

import Foundation

/// The fixtures of one folder, and the one shown now.
public struct FixtureStepper: Sendable, Equatable {
    /// Every fixture's path, in name order.
    public let files: [String]
    /// Where the one shown now is in `files`.
    public private(set) var index: Int

    /// Starts on the first fixture. A folder with no fixture gives nothing
    /// to step through.
    public init?(files: [String]) {
        guard !files.isEmpty else { return nil }
        self.files = files
        index = 0
    }

    /// The path of the fixture shown now.
    public var current: String { files[index] }

    /// The fixture's name, as its file is named without `.json`.
    public var name: String { fixtureName(path: current) }

    /// Moves to the next fixture, and from the last back to the first, so
    /// stepping on never stops.
    public mutating func next() {
        index = (index + 1) % files.count
    }

    /// Moves to the fixture before, and from the first to the last.
    public mutating func previous() {
        index = (index + files.count - 1) % files.count
    }

    /// Moves to the fixture at this place in `files`. A place outside the
    /// list changes nothing, since only the list's own menu names places.
    public mutating func show(_ place: Int) {
        guard files.indices.contains(place) else { return }
        index = place
    }
}

/// A fixture's name: its file's name without `.json`.
public func fixtureName(path: String) -> String {
    URL(fileURLWithPath: path).deletingPathExtension().lastPathComponent
}

/// The fixtures in a folder and in the folders inside it, by path, in name
/// order of their paths. Only `.json` files count. A folder that cannot be
/// read has none.
public func fixtureFiles(inFolder folder: String) -> [String] {
    let root = URL(fileURLWithPath: folder, isDirectory: true)
    guard
        let walker = FileManager.default.enumerator(
            at: root, includingPropertiesForKeys: nil, options: [.skipsHiddenFiles])
    else { return [] }
    var files: [String] = []
    for case let file as URL in walker where file.pathExtension == "json" {
        files.append(file.path)
    }
    return files.sorted()
}
