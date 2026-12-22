// The accounts this app has words and an icon for: what each of their tools
// does, said the way a person would say it, and what Lamplighter cannot do
// there. The service says which accounts there are and which tools each has.
// This table only says it better, so a tool it does not know, or one whose
// record says something else, is drawn from its record.

import LinkRecords
import Words

/// The icon and the tint an account is drawn with.
public enum AccountIcon: Sendable, Equatable, CaseIterable {
    case mail, calendar, page, messages, code
    /// An account this app has no icon for.
    case other
}

/// The icon beside what a tool does.
public enum ToolIcon: Sendable, Equatable, CaseIterable {
    case look, write, star, add, send, code
}

/// What this app knows of one account beside its record.
struct AccountEntry: Sendable {
    let server: String
    let icon: AccountIcon
    /// Who the owner signs in with: Google, for Gmail.
    let company: AppWords
    /// A question to try once it is connected.
    let example: AppWords
    /// What cannot be done there whatever is switched on, when that is worth
    /// saying.
    let limit: AppWords?
    /// What disconnecting leaves in the account.
    let kept: AppWords
    let groups: [ToolGroup]
}

/// Tools that do one thing for the owner, drawn as one row with one switch.
struct ToolGroup: Sendable {
    let title: AppWords
    let detail: AppWords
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

/// What this app knows of the account of a server, or nil for one of the
/// owner's own.
func accountEntry(_ server: String) -> AccountEntry? {
    accountTable.first { $0.server == server }
}

private let accountTable = [gmail, calendar, notion, slack, github]

private let gmail = AccountEntry(
    server: "gmail", icon: .mail, company: "Google",
    example: "Which emails from this week still need a reply?",
    limit: "Can't send or delete email",
    kept: "Your email and drafts stay in Gmail.",
    groups: [
        ToolGroup(
            title: "Read your email",
            detail: "Search, messages, threads, labels and drafts",
            icon: .look,
            tools: [
                .read("search_threads"), .read("get_thread"), .read("get_message"),
                .read("list_labels"), .read("list_drafts"), .read("get_draft"),
            ]),
        ToolGroup(
            title: "Write drafts", detail: "Saved in Gmail for you to send",
            icon: .write, tools: [KnownTool(name: "create_draft", actionClass: .irreversible)]),
        ToolGroup(
            title: "Star messages", detail: "Undo removes the star",
            icon: .star, tools: [KnownTool(name: "star", actionClass: .compensable, canUndo: true)]),
    ])

private let calendar = AccountEntry(
    server: "calendar", icon: .calendar, company: "Google",
    example: "When am I free for an hour tomorrow?",
    limit: "Can't change or delete existing events",
    kept: "Your events stay in Google Calendar.",
    groups: [
        ToolGroup(
            title: "See your calendars", detail: "Events and free times",
            icon: .look,
            tools: [
                .read("list_calendars"), .read("list_events"), .read("get_event"),
                .read("suggest_time"),
            ]),
        ToolGroup(
            title: "Add private events",
            detail: "Without guests. You can only delete them in Google Calendar.",
            icon: .add, tools: [KnownTool(name: "add_event", actionClass: .irreversible)]),
    ])

private let notion = AccountEntry(
    server: "notion", icon: .page, company: "Notion",
    example: "What did I write about our summer plans?",
    limit: "Can't edit or share existing pages",
    kept: "Your pages stay in Notion.",
    groups: [
        ToolGroup(
            title: "Read your pages", detail: "Search, pages and databases",
            icon: .look, tools: [.read("search"), .read("fetch")]),
        ToolGroup(
            title: "Add private pages", detail: "Undo moves the page to the trash",
            icon: .add,
            tools: [KnownTool(name: "create_page", actionClass: .compensable, canUndo: true)]),
    ])

private let slack = AccountEntry(
    server: "slack", icon: .messages, company: "Slack",
    example: "What did I miss in Slack today?",
    limit: nil,
    kept: "Your messages and drafts stay in Slack.",
    groups: [
        ToolGroup(
            title: "Read messages",
            detail: "Everything you can see in Slack, including direct messages",
            icon: .look,
            tools: [
                .read("search"), .read("read_channel"), .read("read_thread"),
                .read("search_channels"),
            ]),
        ToolGroup(
            title: "Save drafts", detail: "Saved in Slack for you to send",
            icon: .write, tools: [KnownTool(name: "save_draft", actionClass: .irreversible)]),
        ToolGroup(
            title: "Send messages", detail: "Sent as you, and can't be undone",
            icon: .send,
            tools: [
                KnownTool(name: "send_message", actionClass: .externalMessage, seenByOthers: true)
            ]),
    ])

private let github = AccountEntry(
    server: "github", icon: .code, company: "GitHub",
    example: "Which pull requests are waiting for my review?",
    limit: "Only works in the repositories you picked for the token",
    kept: "You can also delete the token at GitHub.",
    groups: [
        ToolGroup(
            title: "Read code and history", detail: "Files, branches and commits",
            icon: .code,
            tools: [
                .read("get_file_contents"), .read("list_branches"), .read("list_commits"),
                .read("get_commit"),
            ]),
        ToolGroup(
            title: "Read issues and pull requests", detail: "With comments and changes",
            icon: .look,
            tools: [
                .read("issue_read"), .read("list_issues"), .read("pull_request_read"),
                .read("list_pull_requests"), .read("search_pull_requests"), .read("get_me"),
            ]),
        ToolGroup(
            title: "Draft reviews",
            detail: "Only you can see a draft. Undo deletes all of it.",
            icon: .write,
            tools: [
                KnownTool(name: "review_draft", actionClass: .compensable, canUndo: true),
                KnownTool(name: "review_comment", actionClass: .irreversible),
            ]),
        ToolGroup(
            title: "Submit reviews", detail: "Visible to anyone who can see the pull request",
            icon: .send,
            tools: [
                KnownTool(name: "review_submit", actionClass: .externalMessage, seenByOthers: true)
            ]),
        ToolGroup(
            title: "Push to a branch", detail: "Creates a branch and adds commits others can see",
            icon: .code,
            tools: [
                KnownTool(name: "create_branch", actionClass: .irreversible, seenByOthers: true),
                KnownTool(name: "push_files", actionClass: .irreversible, seenByOthers: true),
            ]),
        ToolGroup(
            title: "Open pull requests", detail: "Others can see it and may be notified",
            icon: .add,
            tools: [
                KnownTool(
                    name: "create_pull_request", actionClass: .externalMessage, seenByOthers: true)
            ]),
    ])
