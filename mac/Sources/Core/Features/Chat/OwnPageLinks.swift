// The rows and buttons under an answer about Lamplighter's own pages: each
// opens the page it names, or the one thing on it. The service writes them from
// what is saved. A step that looked at the jobs or the saved facts names no
// page, so the app adds the button for theirs.

import LinkRecords
import Words

/// What an answer of a run opens of Lamplighter's own.
public struct OwnPagesRow: Sendable, Equatable {
    /// The run whose steps gave them.
    public let run: RunId
    /// Those with one thing more to say, as rows of a card.
    public let rows: [OwnPageLink]
    /// Those that are only a page or a thing, as buttons side by side.
    public let buttons: [OwnPageLink]
}

/// One row or button.
public struct OwnPageLink: Sendable, Equatable {
    /// What it says first.
    public let title: OwnPageTitle
    /// One thing more, under it.
    public let note: MarkedText?
    /// What a press does. Nil for a thing that is on no page of this app.
    public let press: OwnPagePress?
}

/// What a row or a button says first.
public enum OwnPageTitle: Sendable, Equatable {
    /// A name the service sent.
    case sent(MarkedText)
    /// The app's own words.
    case words(AppWords)
}

/// What a press on a row or a button does.
public enum OwnPagePress: Sendable, Equatable {
    /// Opens the page.
    case open(Route)
    /// Asks whether to delete the chat, as the chat's own menu does.
    case askToDelete(SessionId)
    /// Sends these words as the owner's message.
    case say(String)
}

/// The most rows, and the most buttons, under one answer. The page itself has
/// the rest.
private let mostOwnRows = 5
private let mostOwnButtons = 3

/// What the finished steps of a run open, or nil when none names a page. The
/// newest look at a thing is the one that is shown. `isLast` says whether the
/// owner's next message would answer this run. Only then is there a button that
/// sends one, since later its words would be about something else.
func ownPagesRow(_ run: RunId, steps: [StepItem], isLast: Bool) -> OwnPagesRow? {
    let links = steps.filter { $0.state == .done }.flatMap(links(of:))
        .filter { isLast || !$0.says }
    let rows = links.filter { $0.note != nil }.newestOfEach().prefix(mostOwnRows)
    // A button that does nothing is not drawn, so it takes no place of another.
    let buttons = links.filter { $0.note == nil && $0.press != nil }.newestOfEach()
        .prefix(mostOwnButtons)
    guard !rows.isEmpty || !buttons.isEmpty else { return nil }
    return OwnPagesRow(run: run, rows: Array(rows), buttons: Array(buttons))
}

private func links(of step: StepItem) -> [OwnPageLink] {
    if let pages = step.pages, !pages.isEmpty { return pages.map(OwnPageLink.init) }
    return switch step.label {
    case "looked_at_jobs":
        [OwnPageLink(title: .words(OwnPageWords.openJobs), note: nil, press: .open(.jobs))]
    case "recalled_facts":
        [OwnPageLink(title: .words(OwnPageWords.openMemory), note: nil, press: .open(.memory))]
    default: []
    }
}

extension OwnPageLink {
    init(_ link: PageLink) {
        title = .sent(link.title)
        note = link.note
        if link.act == .delete, link.page == .chat, let id = link.id {
            press = .askToDelete(SessionId(rawValue: id))
        } else if link.act == .say {
            // The button shows all of what is sent, or nothing is.
            press = link.title.cut ? nil : .say(link.title.text)
        } else if link.act == nil {
            press = ownPageRoute(link.page, id: link.id).map(OwnPagePress.open)
        } else {
            // An act this app does not know is not passed off as only opening.
            press = nil
        }
    }

    /// Whether a press sends a message.
    fileprivate var says: Bool {
        if case .say? = press { true } else { false }
    }

    /// Whether the other opens or shows the same thing.
    fileprivate func isSameThing(as other: OwnPageLink) -> Bool {
        press == nil && other.press == nil ? title == other.title : press == other.press
    }
}

extension [OwnPageLink] {
    /// The links with only the newest of those for one thing, in the order of
    /// the newest ones.
    fileprivate func newestOfEach() -> [OwnPageLink] {
        enumerated().filter { index, link in
            !self[(index + 1)...].contains { $0.isSameThing(as: link) }
        }
        .map(\.element)
    }
}

/// The page of the app that shows one of Lamplighter's own pages, or the one
/// thing on it. Nil for a page this app has none for.
public func ownPageRoute(_ page: OwnPage, id: String?) -> Route? {
    guard let id else { return wholePage(page) }
    return switch page {
    case .connections: .connector(server: id)
    case .chat: .chat(SessionId(rawValue: id))
    case .job: .job(JobId(rawValue: id))
    case .skill: .skill(SkillName(rawValue: id))
    case .fact: .memoryFact(MemoryId(rawValue: id))
    case .artifact: .artifactAlone(ArtifactId(rawValue: id))
    case .folder: .folder(FolderId(rawValue: id))
    default: wholePage(page)
    }
}

private func wholePage(_ page: OwnPage) -> Route? {
    switch page {
    case .sentAndChanged: .sentAndChanged
    case .connections: .connections
    case .deleted: .settings(.deleted)
    case .general: .settings(.general)
    case .models: .settings(.models)
    case .permissions: .settings(.permissions)
    case .privacy: .settings(.privacy)
    case .notifications: .settings(.notifications)
    // What it can change there is the limits, which have a page of their own.
    case .usage: .settings(.usageLimits)
    // Needs you is a group of the side menu, in view beside every page.
    default: nil
    }
}

/// The words of the buttons the app adds, and of the press on a change.
public enum OwnPageWords {
    static let openJobs: AppWords = "Open Jobs"
    static let openMemory: AppWords = "Open Memory"
    /// Beside a change to one of Lamplighter's pages.
    public static let open: AppWords = "Open"
    /// The button that asks whether to delete a chat, before the chat's name.
    public static let delete: AppWords = "Delete"
}

extension ChatState {
    /// The owner's newest message and what came after it, for the answer over a
    /// page's box. The chat itself has the rest.
    public var newestExchange: ArraySlice<ChatRow> {
        let start = rows.lastIndex { if case .message = $0 { true } else { false } }
        return rows[(start ?? 0)...]
    }
}
