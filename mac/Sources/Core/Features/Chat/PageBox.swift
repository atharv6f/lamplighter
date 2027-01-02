// The message box at the foot of the pages that have none of their own: what
// its empty field says, which pages go without one, and which of Lamplighter's
// own pages a box tells the service it is on.

import LinkRecords
import Words

/// The words in the empty box at the foot of the route's page. Nil for a page
/// that has a box of its own, and for one where a box would be a second thing
/// to fill in or to press: a form, and a page that asks for a yes.
public func pageBoxPrompt(_ route: Route) -> AppWords? {
    switch route {
    case .home, .chat, .chatAround, .chatDetails, .runStep, .runChanges, .runDetails, .undoPlan,
        .artifact, .artifactAlone, .artifacts, .jobs, .job, .jobHow, .memory, .memoryFact, .skills,
        .skill:
        nil
    case .settings(.deleted): PageBoxWords.anything
    case .menuBar, .setUp, .tour, .search: nil
    case .jobEdit, .jobCheck, .jobRehearse, .jobForm, .addSkill, .newSkill, .candidate,
        .addAccount, .copyChanges, .keepHere, .leaveSafeMode, .audit, .rerun, .words:
        nil
    case .settings(let page): isForm(page) ? nil : PageBoxWords.settings
    case .folder: PageBoxWords.folder
    case .connections, .connector: PageBoxWords.accounts
    case .sentAndChanged: PageBoxWords.sent
    case .sentOne: PageBoxWords.oneSent
    case .questionHistory, .memoryTest, .improvement, .configs, .experiments, .status, .notices,
        .recordSent, .recordCompare, .killTests, .parts, .machinery, .safetyRecord:
        PageBoxWords.anything
    }
}

/// One of Lamplighter's own pages, by the name the service knows it by. A
/// message typed in its box says so, and the model then knows what "this" is.
public enum BoxPage: String, Sendable, Equatable {
    case sentAndChanged = "sent_and_changed"
    case connections, deleted, settings, jobs, memory, skills

    /// The page of a route whose box the router draws. Nil for a page the
    /// service has no name for, whose box starts a chat like any other.
    public init?(_ route: Route) {
        switch route {
        case .sentAndChanged, .sentOne: self = .sentAndChanged
        case .connections, .connector: self = .connections
        case .settings(.deleted): self = .deleted
        case .settings: self = .settings
        default: return nil
        }
    }
}

/// The settings pages that are one thing to fill in or to go through.
private func isForm(_ page: SettingsPage) -> Bool {
    switch page {
    case .instructions, .secretAdd, .signedConfirmation: true
    default: false
    }
}

/// What the empty boxes say.
private enum PageBoxWords {
    static let anything: AppWords = "Ask Lamplighter"
    static let settings: AppWords = "Ask, or change a setting"
    static let folder: AppWords = "Ask in this folder"
    static let accounts: AppWords = "Ask, or connect something"
    static let sent: AppWords = "Ask about anything it did"
    static let oneSent: AppWords = "Ask about this"
}
