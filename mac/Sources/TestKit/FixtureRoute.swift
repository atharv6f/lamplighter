// A route as a fixture writes it: the route's name alone, such as "jobs", or
// the name with what it shows, such as {"chat": {"session": "ses_1"}}. A
// field a route may go without, such as a job form's draft, is left out.

import Core
import Foundation
import LinkRecords

/// A route read from a fixture.
public struct FixtureRoute: Decodable, Sendable, Equatable {
    /// The route.
    public let route: Route

    /// Reads the route's name, and what it shows from the fields that name
    /// it: `session`, `run`, `item`, `artifact`, `folder`, `job`, `draft`, `memory`,
    /// `server`, `service`, `workspace`, `name`, `skill`, `candidate`, `first`,
    /// `second`,
    /// `step` (its number, written as a string of digits) and `page`. The page
    /// that tries a rule takes the rule as an object, under `rule`.
    public init(from decoder: any Decoder) throws {
        if let name = try? decoder.singleValueContainer().decode(String.self) {
            route = try Self.route(named: name, with: [:], decoder: decoder)
            return
        }
        let object = try decoder.singleValueContainer().decode([String: [String: Json]].self)
        guard object.count == 1, let (name, fields) = object.first else {
            throw DecodingError.dataCorrupted(
                .init(codingPath: decoder.codingPath, debugDescription: "One route, by its name"))
        }
        route = try Self.route(named: name, with: fields, decoder: decoder)
    }

    private static func route(
        named name: String, with values: [String: Json], decoder: any Decoder
    )
        throws -> Route
    {
        let field = Fields(
            fields: values.compactMapValues {
                if case .string(let text) = $0 { text } else { nil }
            },
            values: values, decoder: decoder)
        // Every settings page is written under one name, with its page.
        if name == "settings" { return .settings(try field.settingsPage()) }
        guard let routeName = RouteName(rawValue: name) else {
            throw field.problem("No route is named \(name)")
        }
        switch routeName {
        case .home: return .home
        case .menuBar: return .menuBar
        case .setUp: return .setUp(try field.page(SetUpPage.self))
        case .tour: return .tour(try field.page(TourStop.self))
        case .search: return .search
        case .chat: return .chat(SessionId(rawValue: try field["session"]))
        case .chatAround:
            return .chatAround(
                SessionId(rawValue: try field["session"]), ItemId(rawValue: try field["item"]),
                word: field.fields["word"])
        case .chatDetails: return .chatDetails(SessionId(rawValue: try field["session"]))
        case .runStep:
            return .runStep(
                SessionId(rawValue: try field["session"]), RunId(rawValue: try field["run"]),
                ItemId(rawValue: try field["item"]))
        case .runChanges:
            return .runChanges(
                SessionId(rawValue: try field["session"]), RunId(rawValue: try field["run"]))
        case .runDetails:
            return .runDetails(
                SessionId(rawValue: try field["session"]), RunId(rawValue: try field["run"]))
        case .undoPlan:
            return .undoPlan(
                SessionId(rawValue: try field["session"]), RunId(rawValue: try field["run"]))
        case .artifact:
            return .artifact(
                SessionId(rawValue: try field["session"]),
                ArtifactId(rawValue: try field["artifact"]))
        case .artifactAlone:
            return .artifactAlone(ArtifactId(rawValue: try field["artifact"]))
        case .folder: return .folder(FolderId(rawValue: try field["folder"]))
        case .leaveSafeMode: return .leaveSafeMode
        case .questionHistory: return .questionHistory
        case .audit: return .audit
        case .jobs: return .jobs
        case .job: return .job(JobId(rawValue: try field["job"]))
        case .jobEdit: return .jobEdit(JobId(rawValue: try field["job"]))
        case .jobCheck: return .jobCheck(JobId(rawValue: try field["job"]))
        case .jobRehearse: return .jobRehearse(JobId(rawValue: try field["job"]))
        case .jobForm: return .jobForm(draft: field.fields["draft"])
        case .memory: return .memory
        case .memoryFact: return .memoryFact(MemoryId(rawValue: try field["memory"]))
        case .memoryTest: return .memoryTest
        case .connections: return .connections
        case .connector: return .connector(server: try field["server"])
        case .addAccount: return .addAccount(service: field.fields["service"])
        case .copyChanges: return .copyChanges(WorkspaceId(rawValue: try field["workspace"]))
        case .sentAndChanged: return .sentAndChanged
        case .sentOne: return .sentOne(EffectId(rawValue: try field.effect()))
        case .skills: return .skills
        case .skill: return .skill(SkillName(rawValue: try field["skill"]))
        case .addSkill: return .addSkill
        case .newSkill: return .newSkill
        case .candidate: return .candidate(ConfigId(rawValue: try field["candidate"]))
        case .improvement: return .improvement
        case .configs: return .configs
        case .experiments: return .experiments
        case .status: return .status
        case .notices: return .notices
        case .keepHere: return .keepHere
        case .settingsGeneral, .settingsDeleted, .settingsModels, .settingsModelTest,
            .settingsPermissions,
            .settingsRuleTry, .settingsUsage, .settingsUsageLimits, .settingsLimits,
            .settingsPrivacy,
            .settingsPrivacyLeft, .settingsProtections, .settingsSignedConfirmation,
            .settingsSecrets, .settingsSecretAdd, .settingsDeveloper:
            throw field.problem(#"A settings page is written {"settings": {"page": ...}}"#)
        case .developer: return .developer
        case .recordSent: return .recordSent(RunId(rawValue: try field["run"]))
        case .recordCompare:
            return .recordCompare(
                first: field.fields["first"].map(RunId.init(rawValue:)),
                second: field.fields["second"].map(RunId.init(rawValue:)))
        case .rerun: return .rerun(RunId(rawValue: try field["run"]), step: try field.step())
        case .words: return .words
        case .killTests: return .killTests
        case .parts: return .parts
        case .machinery: return .machinery
        case .safetyRecord: return .safetyRecord
        }
    }
}

/// What a route shows, by the names of its fields: those written as text,
/// and every field as it was written.
private struct Fields {
    let fields: [String: String]
    let values: [String: Json]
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

    /// A settings page by its name; the secret's form takes the secret's
    /// `name` too, or none.
    func settingsPage() throws -> SettingsPage {
        let name = try self["page"]
        guard let page = SettingsPage.allCases.first(where: { pageName($0) == name }) else {
            throw problem("No page is named \(name)")
        }
        switch page {
        case .secretAdd: return .secretAdd(name: fields["name"])
        case .ruleTry: return .ruleTry(try values["rule"].map(tried))
        default: return page
        }
    }

    /// The rule the page tries, written as the link writes a rule.
    private func tried(_ written: Json) throws -> SettingsRuleTried {
        let data = try JSONEncoder().encode(written)
        guard let rule = try? JSONDecoder().decode(Rule.self, from: data),
            let tried = SettingsRuleTried(offered: rule)
        else { throw problem("The rule is not a rule the page can try") }
        return tried
    }

    /// A step's number, from 1.
    func step() throws -> Int {
        guard let step = Int(try self["step"]), step >= 1 else {
            throw problem("A step is a number from 1, not \(fields["step"] ?? "")")
        }
        return step
    }

    /// A change's row in the ledger.
    func effect() throws -> Int {
        guard let effect = Int(try self["effect"]) else {
            throw problem("A change is named by its number, not \(fields["effect"] ?? "")")
        }
        return effect
    }

    func problem(_ words: String) -> DecodingError {
        .dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: words))
    }
}

/// A settings page's name in a fixture. The switch has no default, so a new
/// page without a name does not build.
private func pageName(_ page: SettingsPage) -> String {
    switch page {
    case .general: "general"
    case .models: "models"
    case .deleted: "deleted"
    case .modelTest: "modelTest"
    case .permissions: "permissions"
    case .ruleTry: "ruleTry"
    case .usage: "usage"
    case .usageLimits: "usageLimits"
    case .limits: "limits"
    case .privacy: "privacy"
    case .privacyLeft: "privacyLeft"
    case .protections: "protections"
    case .signedConfirmation: "signedConfirmation"
    case .secrets: "secrets"
    case .secretAdd: "secretAdd"
    case .developer: "developer"
    }
}
