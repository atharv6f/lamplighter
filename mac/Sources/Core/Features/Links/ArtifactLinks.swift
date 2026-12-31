// What an artifact is linked with, as the menu at its head lists it: the chat
// it was made in, the sheet a page keeps its rows in, the job that keeps it up
// to date, and what uses it.

import Foundation
import LinkRecords
import Words

/// One entry of the menu at an artifact's head.
public struct ArtifactLinkEntry: Sendable, Equatable {
    /// Its name.
    public let title: RecordText
    /// What it is: "Chat, today" or "Sheet, 214 rows".
    public let detail: AppWords
    /// What an artifact is. Nil for a chat and a job.
    public let type: ArtifactType?
    /// Its page.
    public let page: Route
}

/// Entries that are linked in one way, under their heading.
public struct ArtifactLinkGroup: Sendable, Equatable {
    /// What stands over them.
    public let heading: AppWords
    /// The entries.
    public let entries: [ArtifactLinkEntry]
}

/// The groups of the menu, without the empty ones. Another artifact opens
/// beside the same chat.
public func artifactLinkGroups(
    _ links: ArtifactLinksReturns?, beside session: SessionId, now: Date, in zone: DrawingZone
) -> [ArtifactLinkGroup] {
    let headings: [(ArtifactLinkKind, AppWords)] = [
        (.madeIn, LinksWords.madeIn), (.rowsIn, LinksWords.rowsIn),
        (.keptBy, LinksWords.keptBy), (.usedIn, LinksWords.usedIn),
    ]
    return headings.compactMap { how, heading in
        let entries = (links?.links ?? []).filter { $0.how == how }.compactMap { link in
            linkedPage(link.thingKind, link.id, in: session).map {
                ArtifactLinkEntry(
                    title: RecordText(link.title),
                    detail: LinksWords.detail(of: link, now: now, in: zone),
                    type: link.artifactType, page: $0)
            }
        }
        return entries.isEmpty ? nil : ArtifactLinkGroup(heading: heading, entries: entries)
    }
}

/// What to say before a sheet is deleted: which pages keep their rows in it.
/// Nil when none does.
public func pagesStopWithout(sheet links: ReadState<ArtifactLinksReturns>) -> JobsLine? {
    // An unread list looks like one with no pages, and saying nothing then
    // would let the owner break a page without knowing.
    switch links {
    case .notAsked, .loading:
        return JobsLine(LinksWords.checkingPages)
    case .failed:
        return JobsLine(LinksWords.pagesNotRead)
    case .loaded(let found):
        let pages = found.links.filter { $0.how == .usedIn && $0.artifactType == .page }
        guard !pages.isEmpty else { return nil }
        let names = namesInALine(pages.map { RecordText($0.title) })
        return pages.count == 1
            ? JobsLine(LinksWords.thePage) + names + LinksWords.itKeepsRowsHere
            : JobsLine(LinksWords.thePages) + names + LinksWords.theyKeepRowsHere
    }
}
