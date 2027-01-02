// The accounts this app has words and an icon for: what each of their tools
// does, said the way a person would say it, and what Lamplighter cannot do
// there. The service says which accounts there are and which tools each has.
// This table only says it better, so a tool it does not know, or one whose
// record says something else, is drawn from its record.
// The card that asks for the owner's yes has the same titles from the service, in
// tool_titles.py, and a test there holds the two equal.

import LinkRecords
import Words

/// The icon and the tint an account is drawn with.
public enum AccountIcon: Sendable, Equatable, CaseIterable {
    case mail, calendar, page, messages, github
    /// An account this app has no icon for.
    case other
}

extension AccountIcon {
    /// The icon of an account, from its id.
    public init(ofAccount server: String) {
        self = accountEntry(serviceOfAccount(server))?.icon ?? .other
    }
}

/// The icon beside what a tool does.
public enum ToolIcon: Sendable, Equatable, CaseIterable {
    case look, write, star, add, send, code
}

/// What this app knows of one account beside its record.
struct AccountEntry: Sendable {
    /// The app, as the service names it.
    let service: String
    /// What it is called, where the service's own title for it isn't at hand.
    let name: AppWords
    let icon: AccountIcon
    /// Who the owner signs in with: Google, for Gmail.
    let company: AppWords
    /// A question to try once it is connected.
    let example: AppWords
    /// What cannot be done there whatever is switched on, when that is worth
    /// saying.
    let limit: AppWords?
    /// What still works once it is disconnected, when something does.
    let kept: AppWords?
    /// What the owner typed to sign in, which is kept with the sign-in. Nil
    /// where nothing is.
    let typedClient: TypedClient?
    let groups: [ToolGroup]
}

/// The client of a company's sign-in, as the owner got it from the company.
enum TypedClient: Sendable {
    case id, idAndSecret
}

/// Tools that do one thing for the owner, drawn as one row with one answer.
struct ToolGroup: Sendable {
    let title: AppWords
    /// What the title leaves out and the owner should know, if anything.
    let detail: AppWords?
    let icon: ToolIcon
    let tools: [KnownTool]
}

/// A tool as the words of its group take it to be. The words hold only
/// while the tool's record says the same.
struct KnownTool: Sendable {
    /// Its name in the connector's file, which follows the server's name in
    /// the name the model sees.
    let name: String
    let actionClass: ActionClass
    var seenByOthers = false
    var canUndo = false

    /// A tool that only reads.
    static func read(_ name: String) -> KnownTool {
        KnownTool(name: name, actionClass: .read)
    }

    func isAsRecorded(_ tool: ConnectorTool) -> Bool {
        tool.actionClass == actionClass && tool.seenByOthers == seenByOthers
            && tool.canUndo == canUndo
    }
}

/// What this app knows of an app, or nil for a server of the owner's own.
func accountEntry(_ service: String) -> AccountEntry? {
    accountTable.first { $0.service == service }
}

/// What disconnecting the account also removes: the client the owner typed for
/// it, which is kept with its sign-in. Nil when another account of the same
/// person at the same company holds it too, or there was none. Until the
/// accounts are read it is said, so nobody loses it unawares.
public func clientRemovedWith(account server: String, in accounts: ReadState<ConnectorListReturns>)
    -> AppWords?
{
    guard let entry = accountEntry(serviceOfAccount(server)), let client = entry.typedClient
    else { return nil }
    if case .loaded(let list) = accounts,
        let whose = list.connectors.first(where: { $0.server == server })?.address,
        list.connectors.contains(where: { other in
            other.server != server && other.signedInSince != nil && other.address == whose
                && accountEntry(other.service)?.company == entry.company
        })
    {
        return nil
    }
    return switch client {
    case .id:
        "This also removes your " + entry.company
            + " client ID. You'll need it to connect again."
    case .idAndSecret:
        "This also removes your " + entry.company
            + " client ID and secret. You'll need them to connect again."
    }
}

private let accountTable = [gmail, calendar, drive, notion, slack, github]

private let gmail = AccountEntry(
    service: "gmail", name: "Gmail", icon: .mail, company: "Google",
    example: "Which emails from this week still need a reply?",
    limit: "Can't delete email",
    kept: nil, typedClient: .idAndSecret,
    groups: [
        ToolGroup(
            title: "Read your email", detail: nil,
            icon: .look,
            tools: [
                .read("search_threads"), .read("get_thread"), .read("get_message"),
                .read("list_labels"), .read("list_drafts"), .read("get_draft"),
            ]),
        ToolGroup(
            title: "Write drafts", detail: nil,
            icon: .write,
            tools: [
                KnownTool(name: "create_draft", actionClass: .compensable, canUndo: true)
            ]),
        // Of its own, so that a job with drafts alone is still said to write them.
        ToolGroup(
            title: "Attach sheets to drafts", detail: "As Excel files",
            icon: .write,
            tools: [
                KnownTool(name: "draft_with_sheet", actionClass: .compensable, canUndo: true)
            ]),
        ToolGroup(
            title: "Send email", detail: "Sent as you, and can't be undone",
            icon: .send,
            tools: [
                KnownTool(name: "send_email", actionClass: .externalMessage, seenByOthers: true)
            ]),
        // Apart from "Send email", since no chat or job is given it. A job's card
        // says a group only when the job has every tool in it.
        ToolGroup(
            title: "Email a file you send from here", detail: "Only when you press for it",
            icon: .send,
            tools: [
                KnownTool(name: "send_file", actionClass: .externalMessage, seenByOthers: true)
            ]),
        ToolGroup(
            title: "Star messages", detail: nil,
            icon: .star, tools: [KnownTool(name: "star", actionClass: .compensable, canUndo: true)]),
    ])

private let calendar = AccountEntry(
    service: "calendar", name: "Google Calendar", icon: .calendar, company: "Google",
    example: "When am I free for an hour tomorrow?",
    limit: "Can't change or delete existing events",
    kept: nil, typedClient: .idAndSecret,
    groups: [
        ToolGroup(
            title: "See your calendars", detail: nil,
            icon: .look,
            tools: [
                .read("list_calendars"), .read("list_events"), .read("get_event"),
                .read("suggest_time"),
            ]),
        ToolGroup(
            title: "Add private events", detail: nil,
            icon: .add,
            tools: [KnownTool(name: "add_event", actionClass: .compensable, canUndo: true)]),
    ])

private let drive = AccountEntry(
    service: "drive", name: "Google Drive", icon: .page, company: "Google",
    example: "Open a document and press Send or save",
    limit: "Can't see the files you didn't send from here",
    kept: "The copies you made there stay.", typedClient: .idAndSecret,
    groups: [
        ToolGroup(
            title: "Put copies there", detail: "Only when you press for one",
            icon: .add,
            tools: [KnownTool(name: "save_copy", actionClass: .compensable, canUndo: true)])
    ])

private let notion = AccountEntry(
    service: "notion", name: "Notion", icon: .page, company: "Notion",
    example: "What did I write about our summer plans?",
    limit: "Can't edit or share existing pages",
    kept: nil, typedClient: nil,
    groups: [
        ToolGroup(
            title: "Read your pages", detail: nil,
            icon: .look, tools: [.read("search"), .read("fetch")]),
        ToolGroup(
            title: "Add private pages", detail: nil,
            icon: .add,
            tools: [KnownTool(name: "create_page", actionClass: .compensable, canUndo: true)]),
    ])

private let slack = AccountEntry(
    service: "slack", name: "Slack", icon: .messages, company: "Slack",
    example: "What did I miss in Slack today?",
    limit: nil,
    kept: nil, typedClient: .id,
    groups: [
        ToolGroup(
            title: "Read messages", detail: "Includes direct messages",
            icon: .look,
            tools: [
                .read("search"), .read("read_channel"), .read("read_thread"),
                .read("search_channels"),
            ]),
        ToolGroup(
            title: "Save drafts", detail: nil,
            icon: .write, tools: [KnownTool(name: "save_draft", actionClass: .irreversible)]),
        ToolGroup(
            title: "Send messages", detail: "Sent as you, and can't be undone",
            icon: .send,
            tools: [
                KnownTool(name: "send_message", actionClass: .externalMessage, seenByOthers: true)
            ]),
    ])

private let github = AccountEntry(
    service: "github", name: "GitHub", icon: .github, company: "GitHub",
    example: "Which pull requests are waiting for my review?",
    limit: "Only works in the repositories you picked for the token",
    kept: "The token works until you delete it at GitHub.", typedClient: nil,
    groups: [
        ToolGroup(
            title: "Read code and history", detail: nil,
            icon: .code,
            tools: [
                .read("get_file_contents"), .read("list_branches"), .read("list_commits"),
                .read("get_commit"),
            ]),
        ToolGroup(
            title: "Read issues and pull requests", detail: nil,
            icon: .look,
            tools: [
                .read("issue_read"), .read("list_issues"), .read("pull_request_read"),
                .read("list_pull_requests"), .read("search_pull_requests"), .read("get_me"),
            ]),
        ToolGroup(
            title: "Draft reviews", detail: "Undo deletes the whole review",
            icon: .write,
            tools: [
                KnownTool(name: "review_draft", actionClass: .compensable, canUndo: true),
                KnownTool(name: "review_comment", actionClass: .irreversible),
            ]),
        ToolGroup(
            title: "Submit reviews", detail: "Can't be undone",
            icon: .send,
            tools: [
                KnownTool(name: "review_submit", actionClass: .externalMessage, seenByOthers: true)
            ]),
        ToolGroup(
            title: "Push to a branch", detail: "Can't be undone",
            icon: .code,
            tools: [
                KnownTool(name: "create_branch", actionClass: .irreversible, seenByOthers: true),
                KnownTool(name: "push_files", actionClass: .irreversible, seenByOthers: true),
            ]),
        ToolGroup(
            title: "Open pull requests", detail: "Can't be undone",
            icon: .add,
            tools: [
                KnownTool(
                    name: "create_pull_request", actionClass: .externalMessage, seenByOthers: true)
            ]),
    ])
