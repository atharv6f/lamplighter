// Copies of documents for apps that aren't there.

import Foundation
import Ports

/// A fake `DocumentApps`: a list of the copies there are, by their ids.
public actor OpenedList: DocumentApps {
    /// The apps it says are on the Mac.
    public let apps: [DocumentApp]
    /// The copies there are.
    public private(set) var copies: [OpenedCopy: Data] = [:]
    /// Each copy that was opened, in turn.
    public private(set) var opened: [OpenedCopy] = []
    private var answers: [String: CopyAsked] = [:]

    /// Makes an empty list.
    public init(apps: [DocumentApp] = DocumentApp.allCases) {
        self.apps = apps
    }

    /// Says what the app has of the copy with this id from now on.
    public func say(_ answer: CopyAsked, of id: String) {
        answers[id] = answer
    }

    /// Gives the apps.
    public func installed() -> [DocumentApp] { apps }

    /// Puts the copy on the list, once.
    public func put(_ data: Data, as copy: OpenedCopy) -> Bool {
        guard copy.staysInItsFolder, copies[copy] == nil else { return false }
        copies[copy] = data
        return true
    }

    /// Notes that the copy was opened.
    public func open(_ copy: OpenedCopy, in app: DocumentApp) -> Opening {
        guard copies[copy] != nil else { return .notOpened }
        opened.append(copy)
        return .opened
    }

    /// Gives what a test said.
    public func now(_ copy: OpenedCopy, in app: DocumentApp) -> CopyAsked {
        answers[copy.id] ?? .notOpen
    }
}
