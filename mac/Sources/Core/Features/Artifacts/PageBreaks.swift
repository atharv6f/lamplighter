// What goes wrong in a page: heard from the page itself, told to the service.

import Foundation
import LinkRecords
import Observation

/// One thing that went wrong in a page. What an error said is not in it: the
/// page may have put words of a row there.
public struct PageBreak: Codable, Sendable, Equatable {
    /// How it went wrong: `stopped`, `refused` or `blocked`, and for a page
    /// tried out of sight also `empty`, `wide`, `no_value`,
    /// `rows_not_asked` or `saved_by_itself`.
    public let kind: String
    /// The line of the page's text it comes from.
    public let line: Int?
    /// The name of the browser's error.
    public let error: String?

    /// Makes the value.
    public init(kind: String, line: Int? = nil, error: String? = nil) {
        self.kind = kind
        self.line = line
        self.error = error
    }
}

/// What went wrong in one version of a page while it was open.
@MainActor @Observable public final class PageBreaks {
    /// The most that is kept. A page in a loop breaks over and over.
    static let most = 5

    /// The first things that went wrong, each once.
    public private(set) var found: [PageBreak] = []

    /// Nothing has gone wrong yet.
    public init() {}

    /// Takes in what the page's script tells, and says whether it was that
    /// something went wrong. What it asks for is somebody else's to answer.
    public func hear(_ text: String) -> Bool {
        guard let told = try? JSONDecoder().decode(PageBreak.self, from: Data(text.utf8))
        else { return false }
        if PageBreakKind.known.contains(PageBreakKind(rawValue: told.kind)),
            !found.contains(told), found.count < Self.most
        {
            found.append(told)
        }
        return true
    }

    /// Tells the service, so that the chat finds it when it reads the page.
    public func tell(
        of page: ArtifactId, tab: PartId? = nil, version: Int, through acts: ActRunner
    ) async {
        for each in found {
            await acts.control(for: Calls.pageBroke).press(
                PageBrokeParams(
                    page: page, tab: tab, version: version,
                    kind: PageBreakKind(rawValue: each.kind), line: each.line,
                    error: each.error ?? ""))
        }
    }
}
