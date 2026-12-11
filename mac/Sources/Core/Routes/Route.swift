// Every place the app can show, in one file. A route names a page with what
// it shows; a menu, a drawer or a field half filled is the page's own state,
// not a route of its own. Each of the screens is one route in one state, and
// the lines of the area that draws it say which.

import LinkRecords

/// A place the app can show, with what it shows.
public enum Route: Sendable, Hashable {
    // The home screen and the menu bar's panel.
    case home
    case menuBar
    case setUp(SetUpPage)
    // Chats.
    case search
    case chat(SessionId)
    case runStep(SessionId, RunId, ItemId)
    case runChanges(SessionId, RunId)
    case undoPlan(SessionId, RunId)
    case folder(FolderId)
    // Activity.
    case activity
    case activityMissed
    case questionHistory
    case audit
    // Jobs.
    case jobs
    case jobsDay
    case job(JobId)
    case jobEdit(JobId)
    case jobCheck(JobId)
    case jobRehearse(JobId)
    case jobForm
    // Memory and connections.
    case memory
    case memoryFact(MemoryId)
    case memoryTest
    case connections
    case connector(server: String)
    case sites
    case repos
    case copies
    case copyChanges(WorkspaceId)
    // Skills and improvement.
    case skills
    case skill(SkillName)
    case newSkill
    case candidate(SkillName)
    case improvement
    case configs
    case experiments
    // Status.
    case status
    case notices
    // Settings.
    case settings(SettingsPage)
    // Developer.
    case developer
    case recordSent(RunId)
    case recordCompare
    case rerun(RunId)
    case words
    case killTests
    case parts
    case machinery
    case safetyRecord
}

/// A page of the first set-up.
public enum SetUpPage: String, Sendable, Hashable, CaseIterable {
    case welcome, service, model, updates, firstRun, models
}

/// A page of the settings.
public enum SettingsPage: String, Sendable, Hashable, CaseIterable {
    case general, models, modelTest, permissions, ruleTry, usage, limits, privacy
    case privacyLeft, protections, signedConfirmation, secrets, phone, developer
}

/// A route without what it shows, as the lines and the gate name it.
public enum RouteName: String, Sendable, Hashable, CaseIterable {
    case home, menuBar, setUp
    case search, chat, runStep, runChanges, undoPlan, folder
    case activity, activityMissed, questionHistory, audit
    case jobs, jobsDay, job, jobEdit, jobCheck, jobRehearse, jobForm
    case memory, memoryFact, memoryTest, connections, connector, sites, repos, copies, copyChanges
    case skills, skill, newSkill, candidate, improvement, configs, experiments
    case status, notices
    case settings
    case developer, recordSent, recordCompare, rerun, words, killTests, parts, machinery
    case safetyRecord
}

extension Route {
    /// The route's name, without what it shows. The switch has no default,
    /// so a new route without a name does not build.
    public var name: RouteName {
        switch self {
        case .home: .home
        case .menuBar: .menuBar
        case .setUp: .setUp
        case .search: .search
        case .chat: .chat
        case .runStep: .runStep
        case .runChanges: .runChanges
        case .undoPlan: .undoPlan
        case .folder: .folder
        case .activity: .activity
        case .activityMissed: .activityMissed
        case .questionHistory: .questionHistory
        case .audit: .audit
        case .jobs: .jobs
        case .jobsDay: .jobsDay
        case .job: .job
        case .jobEdit: .jobEdit
        case .jobCheck: .jobCheck
        case .jobRehearse: .jobRehearse
        case .jobForm: .jobForm
        case .memory: .memory
        case .memoryFact: .memoryFact
        case .memoryTest: .memoryTest
        case .connections: .connections
        case .connector: .connector
        case .sites: .sites
        case .repos: .repos
        case .copies: .copies
        case .copyChanges: .copyChanges
        case .skills: .skills
        case .skill: .skill
        case .newSkill: .newSkill
        case .candidate: .candidate
        case .improvement: .improvement
        case .configs: .configs
        case .experiments: .experiments
        case .status: .status
        case .notices: .notices
        case .settings: .settings
        case .developer: .developer
        case .recordSent: .recordSent
        case .recordCompare: .recordCompare
        case .rerun: .rerun
        case .words: .words
        case .killTests: .killTests
        case .parts: .parts
        case .machinery: .machinery
        case .safetyRecord: .safetyRecord
        }
    }
}
