// What Lamplighter may do in an account, in two parts: what it looks up and
// what it changes. Tools that do one thing for the owner share a row and a
// switch, as long as each is what the row's words say and all are switched
// the same way. Every other tool has a row of its own, drawn from its record.

import LinkRecords
import Words

/// What Lamplighter may do in an account.
public struct AccountTools: Sendable, Equatable {
    /// What only looks things up.
    public let lookUps: [ToolLine]
    /// What changes something.
    public let changes: [ToolLine]
    /// Under the changes: that each is asked about, when that holds for all.
    public let asks: AppWords?

    /// Every row, the look-ups first.
    public var lines: [ToolLine] { lookUps + changes }
}

/// One row: a thing Lamplighter may do, with the tools behind it.
public struct ToolLine: Sendable, Equatable, Identifiable {
    /// What it is called.
    public let title: PlainName
    /// What its title leaves out and the owner should know, such as that it
    /// can't be undone.
    public let detail: AppWords?
    /// The icon beside it, or nil for a tool this app has no words for.
    public let icon: ToolIcon?
    /// The tools behind it.
    public let tools: [ToolRow]
    /// Whether its tools are on.
    public let on: Bool

    /// The first tool's name names the row.
    public var id: String { tools[0].name }
    /// The names its switch sends.
    public var names: [String] { tools.map(\.name) }
}

/// One tool, by its name and the server's own words for it.
public struct ToolRow: Sendable, Equatable, Identifiable {
    /// The name the model sees, which a switch sends.
    public let name: String
    /// Its name as an owner page shows it.
    public let shown: PlainName
    /// The server's words. Outside text.
    public let words: MarkedText

    /// The tool's name names the row.
    public var id: String { name }
}

/// The tools of a server in their two parts. A tool the server no longer
/// offers has no row, since there is nothing left to switch.
func accountTools(_ tools: [ConnectorTool], of server: String) -> AccountTools {
    var left = tools.filter { $0.change != .gone }
    var lines: [(reads: Bool, line: ToolLine)] = []
    for group in accountEntry(server)?.groups ?? [] {
        guard let found = members(of: group, in: left, server: server) else { continue }
        let taken = Set(found.map(\.name))
        left.removeAll { taken.contains($0.name) }
        let line = ToolLine(
            title: .words(group.title), detail: group.detail, icon: group.icon,
            tools: found.map(toolRow), on: found[0].on)
        lines.append((isLookUp(found[0]), line))
    }
    for tool in left {
        let line = ToolLine(
            title: ToolNames.name(tool.name), detail: toolDetail(tool), icon: nil,
            tools: [toolRow(tool)], on: tool.on)
        lines.append((isLookUp(tool), line))
    }
    return AccountTools(
        lookUps: lines.filter(\.reads).map(\.line), changes: lines.filter { !$0.reads }.map(\.line),
        asks: asks(tools))
}

/// The tools of a group, when all are there, each is what the group's words
/// say, and all are switched the same way.
private func members(of group: ToolGroup, in tools: [ConnectorTool], server: String)
    -> [ConnectorTool]?
{
    var found: [ConnectorTool] = []
    for known in group.tools {
        guard let tool = tools.first(where: { $0.name == "\(server)__\(known.name)" }),
            known.isAsRecorded(tool), tool.on == found.first?.on ?? tool.on
        else { return nil }
        found.append(tool)
    }
    return found
}

/// A read somebody else can see, such as one that marks a message as read,
/// is not only a look.
private func isLookUp(_ tool: ConnectorTool) -> Bool {
    tool.actionClass == .read && !tool.seenByOthers
}

/// The service asks about every kind of change but one it can put back by
/// itself, so with one of those among them the line would not hold.
private func asks(_ tools: [ConnectorTool]) -> AppWords? {
    let changes = tools.filter { !isLookUp($0) }
    let asked: Set<ActionClass> = [.compensable, .irreversible, .externalMessage]
    guard !changes.isEmpty, changes.allSatisfy({ asked.contains($0.actionClass) }) else {
        return nil
    }
    return AccountWords.asksFirst
}

func toolRow(_ tool: ConnectorTool) -> ToolRow {
    ToolRow(name: tool.name, shown: ToolNames.name(tool.name), words: tool.description)
}

/// What the owner should know of a tool this app has no words for, by its
/// kind, which is Lamplighter's own mapping and never the server's word. A
/// tool that only reads, or whose act can be undone, has nothing to say.
func toolDetail(_ tool: ConnectorTool) -> AppWords? {
    if tool.change == .gone { return nil }
    let kind: AppWords?
    switch tool.actionClass {
    case .read, .reversibleWrite: kind = nil
    case .compensable: kind = tool.canUndo ? nil : "Can't be fully undone"
    case .irreversible: kind = "Can't be undone"
    case .externalMessage: return "Sends something to other people, and can't be undone"
    default: kind = "Unknown kind of tool"
    }
    guard tool.seenByOthers else { return kind }
    return kind.map { $0 + ", and others can see it" } ?? "Others can see it"
}
