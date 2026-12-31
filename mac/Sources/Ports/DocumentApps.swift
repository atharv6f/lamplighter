// The port for the apps on this Mac that a copy of a document is worked on in,
// Word and Pages, and for the copies they have.

import Foundation

/// An app that opens a Word file.
public enum DocumentApp: String, Sendable, Equatable, CaseIterable {
    /// Word, which saves its changes into the file it opened.
    case word
    /// Pages, which makes a document of its own from the file and never changes
    /// the file. So it is asked for that document as a Word file.
    case pages
}

/// A copy of a document, as it was given to one of the apps.
public struct OpenedCopy: Sendable, Hashable {
    /// The copy's own id: plain letters, digits and hyphens.
    public let id: String
    /// The file's name.
    public let name: String

    /// Names a copy.
    public init(id: String, name: String) {
        self.id = id
        self.name = name
    }

    /// Whether the id and the name can only lead to a file in the copy's own folder.
    public var staysInItsFolder: Bool {
        id.wholeMatch(of: /[A-Za-z0-9-]{1,100}/) != nil
            && !name.contains("/") && !["", ".", ".."].contains(name)
    }
}

/// The bytes of a copy, and their SHA-256 in small hexadecimal letters.
public struct CopyBytes: Sendable, Equatable {
    /// The bytes.
    public let data: Data
    /// Their hash.
    public let sha256: String

    /// Gathers bytes and their hash.
    public init(data: Data, sha256: String) {
        self.data = data
        self.sha256 = sha256
    }
}

/// What came of asking for a copy as an app has it now.
public enum CopyAsked: Sendable, Equatable {
    /// The file.
    case file(CopyBytes)
    /// The app doesn't have the document open.
    case notOpen
    /// Two documents of this name are open, so it isn't known which is meant.
    case severalOpen
    /// The owner, or macOS, doesn't let the app be asked.
    case notAllowed
    /// The file isn't there, or the app did not answer.
    case failed
}

/// Opens copies of documents in the owner's apps, and reads them back.
///
/// What a caller can rely on:
/// - `installed` names the apps that are on this Mac.
/// - `put` keeps the bytes of a copy in a file that only the owner can open. It
///   says false when the disk did not take it. A copy that is there already is
///   never written over.
/// - `open` opens the copy's file in the app. It is `notOpened` when the file is
///   not there or macOS did not open it.
/// - `now` only reads. It never starts an app. For Word it gives the file as it was
///   last saved, and for Pages what is in its open document, saved or not.
/// - A copy that was not changed for 30 days is removed the next time one is put.
/// - An id or a name that would lead out of the copies' own folder is refused.
public protocol DocumentApps: Sendable {
    /// Gives the apps that are on this Mac.
    func installed() async -> [DocumentApp]
    /// Keeps the copy's file.
    func put(_ data: Data, as copy: OpenedCopy) async -> Bool
    /// Opens the copy's file.
    func open(_ copy: OpenedCopy, in app: DocumentApp) async -> Opening
    /// Gives the copy as the app has it now.
    func now(_ copy: OpenedCopy, in app: DocumentApp) async -> CopyAsked
}
