// The page of versions: every stored set-up of Lamplighter, the one in use
// and since when, going back to the one before it, the owner's draft and
// putting it in use, and what differs between any two.

import Foundation
import LinkRecords
import Words

/// What the page of versions draws.
public struct ConfigsState: Sendable, Equatable {
    /// The page's parts, or why they are not shown yet.
    public let page: SkillsRead<ConfigsShown>
}

/// The page's parts once its read is in.
public struct ConfigsShown: Sendable, Equatable {
    /// The stored versions, newest use first.
    public let rows: [ConfigsRow]
    /// The owner's draft, when it differs from the version in use.
    public let draft: ConfigsDraft?
    /// The two versions compared, and what differs between them.
    public let compare: ConfigsCompare?
}

/// One stored version.
public struct ConfigsRow: Sendable, Equatable {
    /// Its id, which its contents give.
    public let id: ConfigId
    /// Its id as the row names it: its first twelve characters, which tell
    /// versions apart as a short commit hash does, where the whole is 64.
    public var shortId: String { String(id.rawValue.prefix(12)) }
    /// Where it stands, and since when.
    public let detail: AppWords
    /// What stands at its right.
    public let control: ConfigsRowControl
}

/// What stands at the right of a version's row.
public enum ConfigsRowControl: Sendable, Equatable {
    /// "In use".
    case inUse
    /// "Look", which opens the suggested change it is.
    case look
    /// "Go back, with Touch ID", which puts it in use again.
    case goBack
    /// Nothing.
    case none
}

/// The owner's draft.
public struct ConfigsDraft: Sendable, Equatable {
    /// Why it cannot be put in use, when it cannot.
    public let problem: MarkedText?
    /// The draft's hash as the page shows it, which "Put into use" carries.
    public let hash: Hash?
}

/// Two versions side by side, by what `config.diff` takes: an id, or
/// `draft` for the owner's draft.
public struct ConfigsCompare: Sendable, Equatable {
    /// The first.
    public let from: String
    /// The second.
    public let to: String
    /// What each can be: every version, and the draft when it differs.
    public let choices: [String]
    /// What differs, or why it is not shown yet.
    public let parts: SkillsRead<[ConfigsPart]>
}

/// One part that differs between two versions.
public struct ConfigsPart: Sendable, Equatable {
    /// What kind of thing it is.
    public let surface: ShownValue
    /// Which: a skill's name, a tool's plain name, a settings file's path.
    public let target: PlainName
    /// Its lines that differ: taken out of the first, put in by the second.
    public let lines: [SkillsLine]
    /// Whether the second allows something the first did not.
    public let loosens: Bool
}

/// The page from its reads. `improvement` names the version going back puts
/// in use, as the service works it out. `pair` is the two versions the owner
/// picked, or nil for that version and the one in use.
public func configsState(
    _ list: ReadState<ConfigListReturns>, improvement: ReadState<ImprovementGetReturns>,
    pair: (from: String, to: String)?,
    diff: (String, String) -> ReadState<ConfigDiffReturns>, zone: DrawingZone
) -> ConfigsState {
    ConfigsState(
        page: skillsRead(list, improvement) { answer, loop in
            let back = loop.goBackTo
            let compared = pair ?? configsFirstPair(answer.configs, goBack: back)
            return ConfigsShown(
                rows: answer.configs.map { configsRow($0, goBack: back, zone: zone) },
                draft: answer.draftDiffers
                    ? ConfigsDraft(problem: answer.draftProblem, hash: answer.draftHash) : nil,
                compare: compared.map { from, to in
                    ConfigsCompare(
                        from: from, to: to,
                        choices: answer.configs.map(\.id.rawValue)
                            + (answer.draftDiffers ? [configsDraftName] : []),
                        parts: skillsRead(diff(from, to)) { $0.parts.map(configsPart) })
                })
        })
}

/// What `config.diff` calls the owner's draft.
public let configsDraftName = "draft"

/// The pair compared at first: the version going back would put in use, and
/// the one in use. Nil with nothing to compare.
private func configsFirstPair(_ configs: [StoredConfig], goBack: ConfigId?)
    -> (String, String)?
{
    guard let inUse = configs.first(where: \.inUse)?.id,
        let other = goBack ?? configs.first(where: { !$0.inUse })?.id
    else { return nil }
    return (other.rawValue, inUse.rawValue)
}

/// One version's row.
private func configsRow(_ config: StoredConfig, goBack: ConfigId?, zone: DrawingZone)
    -> ConfigsRow
{
    // With the time, so versions put in use on one evening differ.
    let date = config.since.map {
        dayAndWholeMonth($0.date, in: zone) + " at " + clockTime($0.date, in: zone)
    }
    let detail: AppWords
    let control: ConfigsRowControl
    if config.inUse {
        let by: AppWords =
            switch config.putInUseBy?.by {
            case "wait": "Put in use by the wait."
            case "rule": "Put in use by a rule."
            default: config.candidate ? "Promoted by you." : "Put in use by you."
            }
        detail = (date.map { "In use since " + $0 + ". " } ?? "In use. ") + by
        control = .inUse
    } else if config.outOfUse {
        detail = "Out of use for good: it was withdrawn, or Lamplighter went back from it."
        control = .none
    } else if config.candidate && config.since == nil {
        detail = "A suggested change, being tried."
        control = .look
    } else {
        detail = date.map { "Last put in use on " + $0 + "." } ?? "Never put in use."
        control = config.id == goBack ? .goBack : .none
    }
    let measured: AppWords = config.notMeasured ? " Not measured." : ""
    return ConfigsRow(id: config.id, detail: detail + measured, control: control)
}

/// One part that differs, with only its lines that differ.
private func configsPart(_ part: ConfigPart) -> ConfigsPart {
    let lines: [SkillsLine] =
        switch (part.before, part.after) {
        case (let before?, let after?):
            skillsChangedLines(from: before, to: after).filter { $0.mark != .same }
        case (nil, let after?): skillsAddedLines(after)
        case (let before?, nil):
            skillsLines(of: before).map { SkillsLine(mark: .removed, text: $0) }
        case (nil, nil): []
        }
    return ConfigsPart(
        surface: SkillsWords.surface.shown(part.surface),
        target: skillsPartTarget(part.target, surface: part.surface),
        lines: lines, loosens: part.loosens)
}
