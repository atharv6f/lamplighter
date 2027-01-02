// The app's own pages and settings that search finds by name, in the order
// the group "Go to" lists them: the places of the side menu, then the
// settings. Nothing is asked of the service for these.

import LinkRecords
import Words

/// A page or a setting search can go to.
public struct SearchPage: Sendable, Equatable {
    /// Its name, as search matches it.
    public let name: AppWords
    /// Where it is, at the right, as "Settings, Privacy". Nil for a place of
    /// the side menu.
    public let place: AppWords?
    /// The page it opens.
    public let route: Route
}

private let inSettings: AppWords = "Settings"
private let inGeneral: AppWords = "Settings, General"
private let inModels: AppWords = "Settings, Models"
private let inPrivacy: AppWords = "Settings, Privacy"

/// Every page and setting search can go to.
let searchPages: [SearchPage] = [
    SearchPage(name: "Jobs", place: nil, route: .jobs),
    SearchPage(name: "Artifacts", place: nil, route: .artifacts),
    SearchPage(name: "Memory", place: nil, route: .memory),
    SearchPage(name: "Skills", place: nil, route: .skills),
    SearchPage(name: "Connections", place: nil, route: .connections),
    SearchPage(name: "Status", place: nil, route: .status),
    SearchPage(name: "Notices", place: nil, route: .notices),
    SearchPage(name: "General", place: inSettings, route: .settings(.general)),
    SearchPage(name: "Models", place: inSettings, route: .settings(.models)),
    SearchPage(name: "Permissions", place: inSettings, route: .settings(.permissions)),
    SearchPage(name: "Notifications", place: inSettings, route: .settings(.notifications)),
    SearchPage(name: "Usage", place: inSettings, route: .settings(.usage)),
    SearchPage(name: "Privacy", place: inSettings, route: .settings(.privacy)),
    SearchPage(name: "Developer", place: inSettings, route: .settings(.developer)),
    SearchPage(name: SetShortcuts.title, place: inGeneral, route: .settings(.shortcuts)),
    SearchPage(
        name: SetInstructionsWords.title, place: inGeneral, route: .settings(.instructions)),
    SearchPage(name: DeletedWords.row, place: inGeneral, route: .settings(.deleted)),
    SearchPage(
        name: SetPrivacyWords.savedKeys, place: inPrivacy, route: .settings(.secrets)),
    SearchPage(name: AllModelsWords.title, place: inModels, route: .settings(.allModels)),
    SearchPage(name: "API keys", place: inSettings, route: .settings(.models)),
    SearchPage(name: PrivacyLeftWords.title, place: inPrivacy, route: .settings(.privacyLeft)),
    SearchPage(
        name: ProtectionsWords.title, place: inPrivacy, route: .settings(.protections)),
]
