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
    /// A stop of the tour that follows the set-up.
    case tour(TourStop)
    // Chats.
    case search
    case chat(SessionId)
    /// A stretch of a chat read around one of its items, as a search hit
    /// opens it, with the word the search found in that item, which the
    /// page marks and brings into view.
    case chatAround(SessionId, ItemId, word: String? = nil)
    /// A whole chat's details, beside it.
    case chatDetails(SessionId)
    case runStep(SessionId, RunId, ItemId)
    case runChanges(SessionId, RunId)
    case runDetails(SessionId, RunId)
    case undoPlan(SessionId, RunId)
    /// An artifact, beside the chat it was opened from.
    case artifact(SessionId, ArtifactId)
    /// An artifact whose chat is deleted, on a page of its own.
    case artifactAlone(ArtifactId)
    case folder(FolderId)
    case leaveSafeMode
    // What is past.
    case questionHistory
    case audit
    // Jobs.
    case jobs
    /// A job, at the result of one of its times, or else at the newest one it
    /// has when the page draws.
    case job(JobId, result: OccurrenceKey? = nil)
    case jobEdit(JobId)
    case jobCheck(JobId)
    case jobRehearse(JobId)
    /// The form for a new job, or for the draft named, to review it again. A
    /// draft still being made goes by the id of the long work that makes it.
    /// A draft a chat proposes is a question, not kept as a draft, so its
    /// name opens the form filled in from it.
    case jobForm(draft: String?)
    // Memory and connections.
    case memory
    case memoryFact(MemoryId)
    case memoryTest
    case connections
    case connector(server: String)
    /// Adding an account: of this app, as the service names it, or of one to
    /// pick.
    case addAccount(service: String?)
    case copyChanges(WorkspaceId)
    /// What was sent and changed, and one thing of it.
    case sentAndChanged
    case sentOne(EffectId)
    // Skills and improvement.
    case skills
    case skill(SkillName)
    /// The ways to add a skill, and one from a link or a file as it is read.
    case addSkill
    case newSkill
    case candidate(ConfigId)
    case improvement
    case configs
    case experiments
    // Status.
    case status
    case notices
    case keepHere
    // Settings.
    case settings(SettingsPage)
    // Developer.
    case developer
    /// The developer's place, brought to its trial copy's row, as the
    /// settings' trial copy row opens it. Its page is the developer's.
    case developerTrial
    case recordSent(RunId)
    /// Two runs side by side; with none named, the page lets the owner pick.
    case recordCompare(first: RunId?, second: RunId?)
    /// A run asked again from one of its steps, by its number from 1.
    case rerun(RunId, step: Int)
    case words
    case killTests
    case parts
    case machinery
    case safetyRecord
}

/// A step of the first-time set-up, in the order they come.
public enum SetUpPage: String, Sendable, Hashable, CaseIterable {
    case welcome
    /// Looks for a model that is on this Mac already.
    case checkMac
    /// Asks for a model.
    case chooseModel
    /// Offers apps to connect.
    case connectApps
    /// The first try of Touch ID.
    case tryTouch
    case ready
}

/// A stop of the tour after the set-up, in the order they come.
public enum TourStop: String, Sendable, Hashable, CaseIterable {
    case chat, jobs, memory, skills

    /// Where the tour begins.
    public static let first = TourStop.chat

    /// The stop after this one, or nil at the last.
    public var next: TourStop? {
        Self.allCases.drop { $0 != self }.dropFirst().first
    }
}

/// A page of the settings.
public enum SettingsPage: Sendable, Hashable, CaseIterable {
    case general, deleted, models, modelTest, permissions
    /// The page that tries a rule before it is added: with the rule, or with
    /// none when it was opened some other way.
    case ruleTry(SettingsRuleTried?)
    /// What was used, and the limits on it.
    case usage, usageLimits
    /// What the protections do not stop.
    case limits, privacy
    case privacyLeft, protections, signedConfirmation, secrets
    /// The form that saves a secret: for the one named, whose saved value it
    /// replaces, or with none picked yet.
    case secretAdd(name: String?)
    case developer

    /// Every page, the secret's form with none picked and the rule's trial
    /// with no rule.
    public static let allCases: [SettingsPage] = [
        .general, .deleted, .models, .modelTest, .permissions, .ruleTry(nil), .usage,
        .usageLimits, .limits,
        .privacy,
        .privacyLeft, .protections, .signedConfirmation, .secrets, .secretAdd(name: nil),
        .developer,
    ]
}

/// A route without what it shows, as the lines and the gate name it.
public enum RouteName: String, Sendable, Hashable, CaseIterable {
    case home, menuBar, setUp, tour
    case search, chat, chatAround, chatDetails, runStep, runChanges, runDetails, undoPlan, artifact,
        artifactAlone
    case folder, leaveSafeMode
    case questionHistory, audit
    case jobs, job, jobEdit, jobCheck, jobRehearse, jobForm
    case memory, memoryFact, memoryTest, connections, connector, addAccount, copyChanges
    case sentAndChanged, sentOne
    case skills, skill, addSkill, newSkill, candidate, improvement, configs, experiments
    case status, notices, keepHere
    // Each settings page has a name of its own, so one page can have its own
    // line, with its own needs, in the area that draws it.
    case settingsGeneral, settingsDeleted, settingsModels, settingsModelTest, settingsPermissions
    case settingsRuleTry, settingsUsage, settingsUsageLimits, settingsLimits, settingsPrivacy,
        settingsPrivacyLeft
    case settingsProtections, settingsSignedConfirmation, settingsSecrets, settingsSecretAdd
    case settingsDeveloper
    case developer, recordSent, recordCompare, rerun, words, killTests, parts, machinery
    case safetyRecord
}

extension SettingsPage {
    /// The page's route name. The switch has no default, so a new page
    /// without a name does not build.
    public var routeName: RouteName {
        switch self {
        case .general: .settingsGeneral
        case .deleted: .settingsDeleted
        case .models: .settingsModels
        case .modelTest: .settingsModelTest
        case .permissions: .settingsPermissions
        case .ruleTry: .settingsRuleTry
        case .usage: .settingsUsage
        case .usageLimits: .settingsUsageLimits
        case .limits: .settingsLimits
        case .privacy: .settingsPrivacy
        case .privacyLeft: .settingsPrivacyLeft
        case .protections: .settingsProtections
        case .signedConfirmation: .settingsSignedConfirmation
        case .secrets: .settingsSecrets
        case .secretAdd: .settingsSecretAdd
        case .developer: .settingsDeveloper
        }
    }
}

extension Route {
    /// The route's name, without what it shows. The switch has no default,
    /// so a new route without a name does not build.
    public var name: RouteName {
        switch self {
        case .home: .home
        case .menuBar: .menuBar
        case .setUp: .setUp
        case .tour: .tour
        case .search: .search
        case .chat: .chat
        case .chatAround: .chatAround
        case .chatDetails: .chatDetails
        case .runStep: .runStep
        case .runChanges: .runChanges
        case .runDetails: .runDetails
        case .undoPlan: .undoPlan
        case .artifact: .artifact
        case .artifactAlone: .artifactAlone
        case .folder: .folder
        case .leaveSafeMode: .leaveSafeMode
        case .questionHistory: .questionHistory
        case .audit: .audit
        case .jobs: .jobs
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
        case .addAccount: .addAccount
        case .copyChanges: .copyChanges
        case .sentAndChanged: .sentAndChanged
        case .sentOne: .sentOne
        case .skills: .skills
        case .skill: .skill
        case .addSkill: .addSkill
        case .newSkill: .newSkill
        case .candidate: .candidate
        case .improvement: .improvement
        case .configs: .configs
        case .experiments: .experiments
        case .status: .status
        case .notices: .notices
        case .keepHere: .keepHere
        case .settings(let page): page.routeName
        case .developer, .developerTrial: .developer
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
