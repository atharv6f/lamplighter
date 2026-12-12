// A route as a fixture writes it: the route's name alone, such as "jobs", or
// the name with what it shows, such as {"chat": {"session": "ses_1"}}.

import Core
import LinkRecords

/// A route read from a fixture.
public struct FixtureRoute: Decodable, Sendable, Equatable {
    /// The route.
    public let route: Route

    /// Reads the route's name, and what it shows from the fields that name
    /// it: `session`, `run`, `item`, `folder`, `job`, `memory`, `server`,
    /// `workspace`, `skill` and `page`.
    public init(from decoder: any Decoder) throws {
        if let name = try? decoder.singleValueContainer().decode(String.self) {
            route = try Self.route(named: name, with: [:], decoder: decoder)
            return
        }
        let object = try decoder.singleValueContainer().decode([String: [String: String]].self)
        guard object.count == 1, let (name, fields) = object.first else {
            throw DecodingError.dataCorrupted(
                .init(codingPath: decoder.codingPath, debugDescription: "One route, by its name"))
        }
        route = try Self.route(named: name, with: fields, decoder: decoder)
    }

    private static func route(
        named name: String, with fields: [String: String], decoder: any Decoder
    )
        throws -> Route
    {
        let field = Fields(fields: fields, decoder: decoder)
        guard let routeName = RouteName(rawValue: name) else {
            throw field.problem("No route is named \(name)")
        }
        switch routeName {
        case .home: return .home
        case .menuBar: return .menuBar
        case .setUp: return .setUp(try field.page(SetUpPage.self))
        case .search: return .search
        case .chat: return .chat(SessionId(rawValue: try field["session"]))
        case .runStep:
            return .runStep(
                SessionId(rawValue: try field["session"]), RunId(rawValue: try field["run"]),
                ItemId(rawValue: try field["item"]))
        case .runChanges:
            return .runChanges(
                SessionId(rawValue: try field["session"]), RunId(rawValue: try field["run"]))
        case .undoPlan:
            return .undoPlan(
                SessionId(rawValue: try field["session"]), RunId(rawValue: try field["run"]))
        case .folder: return .folder(FolderId(rawValue: try field["folder"]))
        case .activity: return .activity
        case .activityMissed: return .activityMissed
        case .questionHistory: return .questionHistory
        case .audit: return .audit
        case .jobs: return .jobs
        case .jobsDay: return .jobsDay
        case .job: return .job(JobId(rawValue: try field["job"]))
        case .jobEdit: return .jobEdit(JobId(rawValue: try field["job"]))
        case .jobCheck: return .jobCheck(JobId(rawValue: try field["job"]))
        case .jobRehearse: return .jobRehearse(JobId(rawValue: try field["job"]))
        case .jobForm: return .jobForm
        case .memory: return .memory
        case .memoryFact: return .memoryFact(MemoryId(rawValue: try field["memory"]))
        case .memoryTest: return .memoryTest
        case .connections: return .connections
        case .connector: return .connector(server: try field["server"])
        case .sites: return .sites
        case .repos: return .repos
        case .copies: return .copies
        case .copyChanges: return .copyChanges(WorkspaceId(rawValue: try field["workspace"]))
        case .skills: return .skills
        case .skill: return .skill(SkillName(rawValue: try field["skill"]))
        case .newSkill: return .newSkill
        case .candidate: return .candidate(ConfigId(rawValue: try field["candidate"]))
        case .improvement: return .improvement
        case .configs: return .configs
        case .experiments: return .experiments
        case .status: return .status
        case .notices: return .notices
        case .settings: return .settings(try field.page(SettingsPage.self))
        case .developer: return .developer
        case .recordSent: return .recordSent(RunId(rawValue: try field["run"]))
        case .recordCompare: return .recordCompare
        case .rerun: return .rerun(RunId(rawValue: try field["run"]))
        case .words: return .words
        case .killTests: return .killTests
        case .parts: return .parts
        case .machinery: return .machinery
        case .safetyRecord: return .safetyRecord
        }
    }
}

/// What a route shows, by the names of its fields.
private struct Fields {
    let fields: [String: String]
    let decoder: any Decoder

    subscript(name: String) -> String {
        get throws {
            guard let value = fields[name] else { throw problem("The route needs \(name)") }
            return value
        }
    }

    func page<Page: RawRepresentable<String>>(_: Page.Type) throws -> Page {
        guard let page = Page(rawValue: try self["page"]) else {
            throw problem("No page is named \(fields["page"] ?? "")")
        }
        return page
    }

    func problem(_ words: String) -> DecodingError {
        .dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: words))
    }
}
