// The message box at the foot of the pages that have none of their own: what
// its empty field says, and which pages go without one.

import LinkRecords
import Words

/// The words in the empty box at the foot of the route's page. Nil for a page
/// that has a box of its own, and for one where a box would be a second thing
/// to fill in or to press: a form, and a page that asks for a yes.
public func pageBoxPrompt(_ route: Route) -> AppWords? {
    switch route {
    case .home, .chat, .chatAround, .chatDetails, .runStep, .runChanges, .runDetails, .undoPlan,
        .artifact, .artifactAlone, .artifacts, .jobs, .job, .memory, .memoryFact, .skills, .skill:
        nil
    case .menuBar, .setUp, .tour, .search: nil
    case .jobEdit, .jobCheck, .jobRehearse, .jobForm, .addSkill, .newSkill, .candidate,
        .addAccount, .copyChanges, .keepHere, .leaveSafeMode, .audit, .rerun, .words:
        nil
    case .settings(let page): isForm(page) ? nil : PageBoxWords.settings
    case .folder: PageBoxWords.folder
    case .connections, .connector: PageBoxWords.accounts
    case .questionHistory, .memoryTest, .improvement, .configs, .experiments, .status, .notices,
        .recordSent, .recordCompare, .killTests, .parts, .machinery,
        .safetyRecord, .sentAndChanged, .sentOne:
        PageBoxWords.anything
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
    static let accounts: AppWords = "Ask about your accounts"
}
