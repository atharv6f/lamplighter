// The app's own pages and settings that search finds by name, in the order
// the group "Go to" lists them: the places of the side menu, then the
// settings. Nothing is asked of the service for these. Each line is the
// canvas's own words for the page where it has them.

import LinkRecords
import Words

/// A page or a setting search can go to.
public struct SearchPage: Sendable, Equatable {
    /// Its name, as search matches it.
    public let name: AppWords
    /// What it is for.
    public let line: AppWords
    /// Where it is, at the right, as "Settings, Privacy". Nil for a place of
    /// the side menu.
    public let place: AppWords?
    /// The page it opens.
    public let route: Route
}

private let inSettings: AppWords = "Settings"
private let inPrivacy: AppWords = "Settings, Privacy"

/// Every page and setting search can go to.
let searchPages: [SearchPage] = [
    SearchPage(
        name: "Activity", line: "What ran, what is coming up, and what needs you",
        place: nil, route: .activity),
    SearchPage(
        name: "Jobs", line: "Work that runs by itself, and when each runs next",
        place: nil, route: .jobs),
    SearchPage(
        name: "Memory", line: "What Lamplighter knows about you and brings to every chat",
        place: nil, route: .memory),
    SearchPage(
        name: "Skills", line: "Short instructions Lamplighter follows for one kind of task",
        place: nil, route: .skills),
    SearchPage(
        name: "Connections",
        line: "The accounts Lamplighter can reach, and what it may do in each",
        place: nil, route: .connections),
    SearchPage(
        name: "Status", line: "Whether Lamplighter is running, and what it needs to work",
        place: nil, route: .status),
    SearchPage(
        name: "Notices", line: "What Lamplighter told you itself, outside any chat",
        place: nil, route: .notices),
    SearchPage(
        name: "General",
        line: "Keeping Lamplighter running, the menu bar, notifications and the time zone",
        place: inSettings, route: .settings(.general)),
    SearchPage(
        name: "Models", line: "The model on this Mac, a paid model, and which one does the work",
        place: inSettings, route: .settings(.models)),
    SearchPage(
        name: "Permissions", line: "The mode a new chat starts in, and your rules",
        place: inSettings, route: .settings(.permissions)),
    SearchPage(
        name: "Usage", line: "What was spent today, and the limits on a day and a run",
        place: inSettings, route: .settings(.usage)),
    SearchPage(
        name: "Privacy", line: "What leaves this Mac, your saved data and your secrets",
        place: inSettings, route: .settings(.privacy)),
    SearchPage(
        name: "Phone", line: "Pair or unpair your phone, and choose what is sent to it",
        place: inSettings, route: .settings(.phone)),
    SearchPage(
        name: "Developer", line: "Traces, the settings file and the trial copy",
        place: inSettings, route: .settings(.developer)),
    SearchPage(
        name: "Secrets", line: "Kept in your Mac's Keychain, and never shown again",
        place: inPrivacy, route: .settings(.secrets)),
    SearchPage(
        name: "Key for the paid model", line: "Check, replace or remove it",
        place: inPrivacy, route: .settings(.secrets)),
    SearchPage(
        name: "Token for the phone", line: "Check, replace or remove it",
        place: inPrivacy, route: .settings(.secrets)),
    SearchPage(
        name: "What left this Mac", line: "Every call, read and message that left, one by one",
        place: inPrivacy, route: .settings(.privacyLeft)),
    SearchPage(
        name: "How you are protected", line: "What always holds, and what catches most cases",
        place: inPrivacy, route: .settings(.protections)),
]
